import { useState, useEffect, useMemo } from 'react';
import { useNavigate } from 'react-router-dom';
import { motion } from 'framer-motion';
import { 
  Calendar, 
  Clock, 
  Link2, 
  Video, 
  ArrowRight, 
  Globe, 
  CheckCircle2, 
  Zap,
  Calendar as CalendarIcon
} from 'lucide-react';
import { api } from '@/lib/api';
import { Card } from '@/components/ui/Card';
import { Input } from '@/components/ui/Input';
import { Select } from '@/components/ui/Select';
import { Button } from '@/components/ui/Button';
import { ErrorBanner, SuccessBanner } from '@/components/ui/ErrorMessage';
import type { LanguageOption } from '@/types';

type MeetingType = 'now' | 'schedule';

// Get user's timezone
const getUserTimezone = () => Intl.DateTimeFormat().resolvedOptions().timeZone;

// Common timezones for quick access
const COMMON_TIMEZONES = [
  'Asia/Dhaka',
  'Asia/Kolkata',
  'Asia/Singapore',
  'Europe/London',
  'America/New_York',
  'America/Los_Angeles',
  'UTC'
];

export default function CreateMeeting() {
  const navigate = useNavigate();
  
  // Form state
  const [title, setTitle] = useState('');
  const [meetUrl, setMeetUrl] = useState('');
  const [meetingType, setMeetingType] = useState<MeetingType>('now');
  const [date, setDate] = useState<string>('');
  const [time, setTime] = useState<string>('');
  const [timezone, setTimezone] = useState<string>(getUserTimezone());
  const [duration, setDuration] = useState('60');
  const [spokenLanguage, setSpokenLanguage] = useState<'bn' | 'en'>('bn');
  const [transcriptSource, setTranscriptSource] = useState<'captions_first' | 'whisper_first' | 'captions_only'>('captions_first');
  const [reportLanguage, setReportLanguage] = useState<string>('auto');
  const [languageOptions, setLanguageOptions] = useState<LanguageOption[]>([
    { code: 'auto', label: 'Auto-detect / Same as meeting' },
    { code: 'bn', label: 'Bangla' },
    { code: 'en', label: 'English' },
  ]);
  
  // UI state
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);
  const [now, setNow] = useState(new Date());

  // Update "now" every second for countdown
  useEffect(() => {
    const interval = setInterval(() => setNow(new Date()), 1000);
    return () => clearInterval(interval);
  }, []);

  // Load the full report-language list from the backend (single source of
  // truth: app/infrastructure/utils/language.py) instead of hardcoding a
  // bn/en-only dropdown here.
  useEffect(() => {
    api.languages()
      .then((res) => {
        if (res.languages?.length) setLanguageOptions(res.languages);
      })
      .catch(() => {
        // Keep the built-in auto/bn/en fallback if the request fails.
      });
  }, []);

  // Initialize date/time to tomorrow 10:00 AM when in schedule mode
  useEffect(() => {
    if (meetingType === 'schedule' && !date) {
      const tomorrow = new Date();
      tomorrow.setDate(tomorrow.getDate() + 1);
      tomorrow.setHours(10, 0, 0, 0);
      
      // Format date as YYYY-MM-DD
      const dateStr = tomorrow.toISOString().split('T')[0];
      // Format time as HH:MM
      const timeStr = tomorrow.toTimeString().slice(0, 5);
      
      setDate(dateStr);
      setTime(timeStr);
    }
  }, [meetingType]);



  // Validation helpers
  const validateMeetUrl = (url: string) => {
    // Clean the URL EXTREMELY thoroughly first before validating.
    // NOTE: only whitespace/quotes are stripped here — query strings must be
    // preserved because Teams meeting links carry a passcode (e.g. "?p=ABC").
    let cleanedUrl = url;
    cleanedUrl = cleanedUrl.replaceAll('`', '');
    cleanedUrl = cleanedUrl.replaceAll("'", '');
    cleanedUrl = cleanedUrl.replaceAll('"', '');
    cleanedUrl = cleanedUrl.replaceAll(' ', '');
    cleanedUrl = cleanedUrl.replaceAll('\t', '');
    cleanedUrl = cleanedUrl.replaceAll('\n', '');
    cleanedUrl = cleanedUrl.replaceAll('\r', '');
    return (
      cleanedUrl.includes('meet.google.com') ||
      cleanedUrl.includes('teams.microsoft.com') ||
      cleanedUrl.includes('teams.live.com')
    );
  };

  const validateDuration = (d: string) => {
    const num = parseInt(d, 10);
    return num >= 15 && num <= 480;
  };

  // Calculate scheduled date/time
  const scheduledDateTime = useMemo(() => {
    if (meetingType !== 'schedule' || !date || !time) return null;
    
    // Create a date in the selected timezone
    // Approach: Use Intl.DateTimeFormat to create a date string with timezone info, then parse
    try {
      // Create a date object representing the desired time in the target timezone
      // We do this by formatting a date in the target timezone and using that to calculate
      const createDateInTimezone = (
        year: number,
        month: number, // 1-indexed
        day: number,
        hour: number,
        minute: number,
        tz: string
      ): Date => {
        // Create a formatter with the target timezone
        const formatter = new Intl.DateTimeFormat('en-US', {
          year: 'numeric',
          month: '2-digit',
          day: '2-digit',
          hour: '2-digit',
          minute: '2-digit',
          second: '2-digit',
          hour12: false,
          timeZone: tz
        });

        // Create a base date in UTC
        const baseDate = new Date(Date.UTC(year, month - 1, day, hour, minute, 0));
        
        // Format the base date using the target timezone
        // This gives us what that base date is in the target timezone
        const formattedParts = formatter.formatToParts(baseDate);
        
        // Extract the components from the formatted string
        const getPart = (type: string) => 
          parseInt(formattedParts.find(p => p.type === type)?.value || '0', 10);
        
        const tzYear = getPart('year');
        const tzMonth = getPart('month') - 1; // Convert to 0-indexed
        const tzDay = getPart('day');
        const tzHour = getPart('hour');
        const tzMinute = getPart('minute');
        const tzSecond = getPart('second');
        
        // Create a new UTC date from these timezone-specific components
        const utcFromTz = new Date(Date.UTC(tzYear, tzMonth, tzDay, tzHour, tzMinute, tzSecond));
        
        // Calculate the difference between the base UTC date and the UTC-from-TZ date
        // This gives us the timezone offset in milliseconds
        const offsetMs = baseDate.getTime() - utcFromTz.getTime();
        
        // Apply this offset to the desired date/time components (interpreted as UTC)
        // to get the final Date object
        return new Date(Date.UTC(year, month - 1, day, hour, minute, 0) + offsetMs);
      };
      
      const [year, month, day] = date.split('-').map(Number);
      const [hours, minutes] = time.split(':').map(Number);
      
      return createDateInTimezone(year, month, day, hours, minutes, timezone);
    } catch (e) {
      console.error('Error calculating scheduled date:', e);
      // Fallback: just parse as local time
      const [year, month, day] = date.split('-').map(Number);
      const [hours, minutes] = time.split(':').map(Number);
      return new Date(year, month - 1, day, hours, minutes);
    }
  }, [date, time, timezone, meetingType]);

  // Calculate expected end time
  const expectedEndTime = useMemo(() => {
    if (!scheduledDateTime) return null;
    const end = new Date(scheduledDateTime);
    end.setMinutes(end.getMinutes() + parseInt(duration, 10));
    return end;
  }, [scheduledDateTime, duration]);

  // Format date for display
  const formatDate = (dt: Date) => {
    return dt.toLocaleDateString('en-US', { 
      weekday: 'long', 
      year: 'numeric', 
      month: 'long', 
      day: 'numeric',
      timeZone: timezone 
    });
  };

  // Format time for display
  const formatTime = (dt: Date) => {
    return dt.toLocaleTimeString('en-US', { 
      hour: 'numeric', 
      minute: '2-digit',
      hour12: true,
      timeZone: timezone 
    });
  };

  // Calculate countdown
  const getCountdown = () => {
    if (!scheduledDateTime) return null;
    const diff = scheduledDateTime.getTime() - now.getTime();
    
    if (diff <= 0) return { isPast: true, text: 'Time is in the past' };
    
    const hours = Math.floor(diff / (1000 * 60 * 60));
    const minutes = Math.floor((diff % (1000 * 60 * 60)) / (1000 * 60));
    
    return { 
      isPast: false, 
      text: `${hours}h ${minutes}m from now` 
    };
  };

  const countdown = getCountdown();

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSuccess(null);

    // Validation
    if (!title.trim()) {
      setError('Meeting name is required');
      return;
    }
    
    if (!meetUrl.trim()) {
      setError('Google Meet URL is required');
      return;
    }
    
    if (!validateMeetUrl(meetUrl)) {
      setError('Please enter a valid Google Meet or Microsoft Teams URL');
      return;
    }
    
    if (meetingType === 'schedule') {
      if (!date || !time) {
        setError('Please select both date and time');
        return;
      }
      
      if (countdown?.isPast) {
        setError('Scheduled time cannot be in the past');
        return;
      }
    }
    
    if (!validateDuration(duration)) {
      setError('Duration must be between 15 and 480 minutes');
      return;
    }

    setSubmitting(true);
    try {
      // Build start_time
      let startTimeValue: string | null = null;
      
      if (meetingType === 'schedule' && scheduledDateTime) {
        // Convert to ISO string for backend
        startTimeValue = scheduledDateTime.toISOString();
      }

      let cleanMeetUrl = meetUrl;
      cleanMeetUrl = cleanMeetUrl.replaceAll('`', '');
      cleanMeetUrl = cleanMeetUrl.replaceAll("'", '');
      cleanMeetUrl = cleanMeetUrl.replaceAll('"', '');
      cleanMeetUrl = cleanMeetUrl.replaceAll(' ', '');
      cleanMeetUrl = cleanMeetUrl.replaceAll('\t', '');
      cleanMeetUrl = cleanMeetUrl.replaceAll('\n', '');
      cleanMeetUrl = cleanMeetUrl.replaceAll('\r', '');
        const body = {
          title: title.trim(),
          meet_url: cleanMeetUrl,
          start_time: startTimeValue,
          duration_minutes: parseInt(duration, 10),
          spoken_language: spokenLanguage,
          transcript_source: transcriptSource,
          report_language: reportLanguage,
        };

      const result = await api.createMeeting(body);
      setSuccess(
        result.mode === 'started'
          ? `Meeting "${result.title}" started successfully!`
          : `Meeting "${result.title}" scheduled successfully!`
      );

      // Reset form
      setTitle('');
      setMeetUrl('');
      setMeetingType('now');
      setDate('');
      setTime('');
      setDuration('60');
      setSpokenLanguage('bn');
      setTranscriptSource('captions_first');
      setReportLanguage('auto');

      // Navigate after delay
      setTimeout(() => navigate(`/meetings/${result.session_id}`), 1500);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to create meeting');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="p-8 max-w-4xl mx-auto">
      {/* Header */}
      <motion.div initial={{ opacity: 0, y: -12 }} animate={{ opacity: 1, y: 0 }}>
        <div className="mb-8">
          <h1 className="text-3xl font-bold text-[var(--text-primary)] mb-2">
            Schedule AI Meeting Assistant
          </h1>
          <p className="text-lg text-[var(--text-muted)]">
            Let MeetOS automatically join, record, transcribe and summarize your Google Meet session.
          </p>
        </div>
      </motion.div>

      <ErrorBanner message={error} />
      <SuccessBanner message={success} />

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Left Column - Meeting Information & Options */}
        <motion.div 
          initial={{ opacity: 0, x: -16 }} 
          animate={{ opacity: 1, x: 0 }} 
          transition={{ delay: 0.1 }}
          className="lg:col-span-2"
        >
          <Card className="!p-8">
            <form onSubmit={handleSubmit} className="space-y-8">
              {/* Meeting Type Selector */}
              <div>
                <h2 className="text-lg font-semibold text-[var(--text-primary)] mb-4">
                  Meeting Schedule
                </h2>
                <div className="grid grid-cols-2 gap-4">
                  <button
                    type="button"
                    onClick={() => setMeetingType('now')}
                    className={`p-4 rounded-xl border-2 transition-all ${
                      meetingType === 'now'
                        ? 'border-[#14B8A6] bg-[#14B8A6]/12 text-[#14B8A6]'
                        : 'border-[var(--border-color)] hover:border-[var(--border-hover)]'
                    }`}
                  >
                    <div className="flex items-center gap-3">
                      <div className="p-2 rounded-lg bg-[#14B8A6]/10">
                        <Zap size={20} className={meetingType === 'now' ? 'text-[#14B8A6]' : 'text-[var(--text-muted)]'} />
                      </div>
                      <div className="text-left">
                        <div className="font-medium">Start Now</div>
                        <div className="text-sm text-[var(--text-muted)]">Join immediately</div>
                      </div>
                    </div>
                  </button>
                  
                  <button
                    type="button"
                    onClick={() => setMeetingType('schedule')}
                    className={`p-4 rounded-xl border-2 transition-all ${
                      meetingType === 'schedule'
                        ? 'border-[#3B82F6] bg-[#3B82F6]/12 text-[#3B82F6]'
                        : 'border-[var(--border-color)] hover:border-[var(--border-hover)]'
                    }`}
                  >
                    <div className="flex items-center gap-3">
                      <div className="p-2 rounded-lg bg-[#3B82F6]/10">
                        <CalendarIcon size={20} className={meetingType === 'schedule' ? 'text-[#3B82F6]' : 'text-[var(--text-muted)]'} />
                      </div>
                      <div className="text-left">
                        <div className="font-medium">Schedule For Later</div>
                        <div className="text-sm text-[var(--text-muted)]">Pick a date and time</div>
                      </div>
                    </div>
                  </button>
                </div>
              </div>

              {/* Meeting Information */}
              <div>
                <h2 className="text-lg font-semibold text-[var(--text-primary)] mb-4">
                  Meeting Information
                </h2>
                <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
                  <Input
                    label="Meeting Name"
                    placeholder="e.g. Weekly Standup"
                    value={title}
                    onChange={(e) => setTitle(e.target.value)}
                    icon={<Video size={16} />}
                    required
                  />
                  <Input
                    label="Meeting URL (Google Meet or Teams)"
                    placeholder="https://meet.google.com/... or https://teams.live.com/meet/..."
                    value={meetUrl}
                    onChange={(e) => {
                      // Clean the URL EXTREMELY thoroughly as user types
                      let cleaned = e.target.value;
                      cleaned = cleaned.replaceAll('`', '');
                      cleaned = cleaned.replaceAll("'", '');
                      cleaned = cleaned.replaceAll('"', '');
                      cleaned = cleaned.replaceAll(' ', '');
                      cleaned = cleaned.replaceAll('\t', '');
                      cleaned = cleaned.replaceAll('\n', '');
                      cleaned = cleaned.replaceAll('\r', '');
                      setMeetUrl(cleaned);
                    }}
                    icon={<Link2 size={16} />}
                    required
                  />
                  
                  {meetingType === 'schedule' && (
                    <>
                      <Input
                        label="Date"
                        type="date"
                        value={date}
                        onChange={(e) => setDate(e.target.value)}
                        icon={<Calendar size={16} />}
                        required
                      />
                      <Input
                        label="Start Time"
                        type="time"
                        value={time}
                        onChange={(e) => setTime(e.target.value)}
                        icon={<Clock size={16} />}
                        required
                      />
                    </>
                  )}
                  
                  <Input
                    label="Duration (minutes)"
                    type="number"
                    min={15}
                    max={480}
                    value={duration}
                    onChange={(e) => setDuration(e.target.value)}
                    icon={<Clock size={16} />}
                  />
                  
                  {meetingType === 'schedule' && (
                    <div className="space-y-2">
                      <label className="block text-sm font-medium text-[var(--text-primary)]">
                        Timezone
                      </label>
                      <div className="flex items-center gap-2">
                        <Globe size={16} className="text-[var(--text-muted)]" />
                        <select
                          value={timezone}
                          onChange={(e) => setTimezone(e.target.value)}
                          className="flex-1 bg-[var(--input-bg)] border border-[var(--border-color)] rounded-lg px-3 py-2 text-[var(--text-primary)] focus:outline-none focus:ring-2 focus:ring-[#14B8A6]"
                        >
                          <option value={getUserTimezone()}>
                            Auto-detected: {getUserTimezone()}
                          </option>
                          {COMMON_TIMEZONES.filter(tz => tz !== getUserTimezone()).map(tz => (
                            <option key={tz} value={tz}>{tz}</option>
                          ))}
                          <option disabled>──────────</option>
                          <option value="UTC">UTC</option>
                        </select>
                      </div>
                    </div>
                  )}
                </div>
                
                <div className="mt-5 space-y-5">
                  <div>
                    <label className="block text-sm font-medium text-[var(--text-primary)] mb-2">
                      Spoken Meeting Language
                    </label>
                    <div className="grid grid-cols-2 gap-3">
                      <button
                        type="button"
                        onClick={() => setSpokenLanguage('bn')}
                        className={`p-3 rounded-lg border-2 transition-all ${
                          spokenLanguage === 'bn'
                            ? 'border-[#14B8A6] bg-[#14B8A6]/10 text-[#14B8A6]'
                            : 'border-[var(--border-color)] hover:border-[var(--border-hover)]'
                        }`}
                      >
                        Bengali (Bangladesh)
                      </button>
                      <button
                        type="button"
                        onClick={() => setSpokenLanguage('en')}
                        className={`p-3 rounded-lg border-2 transition-all ${
                          spokenLanguage === 'en'
                            ? 'border-[#14B8A6] bg-[#14B8A6]/10 text-[#14B8A6]'
                            : 'border-[var(--border-color)] hover:border-[var(--border-hover)]'
                        }`}
                      >
                        English
                      </button>
                    </div>
                  </div>

                  <div>
                    <label className="block text-sm font-medium text-[var(--text-primary)] mb-2">
                      Transcript Source
                    </label>
                    <div className="space-y-2">
                      <label className="flex items-center gap-2 p-2 rounded-lg border border-[var(--border-color)]">
                        <input
                          type="radio"
                          name="transcriptSource"
                          value="captions_first"
                          checked={transcriptSource === 'captions_first'}
                          onChange={(e) => setTranscriptSource(e.target.value as any)}
                        />
                        <span>Captions First – Recommended</span>
                      </label>
                      <label className="flex items-center gap-2 p-2 rounded-lg border border-[var(--border-color)]">
                        <input
                          type="radio"
                          name="transcriptSource"
                          value="whisper_first"
                          checked={transcriptSource === 'whisper_first'}
                          onChange={(e) => setTranscriptSource(e.target.value as any)}
                        />
                        <span>Whisper First</span>
                      </label>
                      <label className="flex items-center gap-2 p-2 rounded-lg border border-[var(--border-color)]">
                        <input
                          type="radio"
                          name="transcriptSource"
                          value="captions_only"
                          checked={transcriptSource === 'captions_only'}
                          onChange={(e) => setTranscriptSource(e.target.value as any)}
                        />
                        <span>Captions Only</span>
                      </label>
                    </div>
                  </div>

                  <div>
                    <label className="block text-sm font-medium text-[var(--text-primary)] mb-2">
                      Report Language
                    </label>
                    <p className="text-xs text-[var(--text-muted)] mb-2">
                      The generated summary and PDF report will be written in this language,
                      independent of the language spoken in the meeting.
                    </p>
                    <Select
                      value={reportLanguage}
                      onChange={(e) => setReportLanguage(e.target.value)}
                    >
                      {languageOptions.map((opt) => (
                        <option key={opt.code} value={opt.code}>
                          {opt.code === 'auto' ? opt.label : `${opt.label}${opt.label_bn && opt.label_bn !== opt.label ? ` (${opt.label_bn})` : ''}`}
                        </option>
                      ))}
                    </Select>
                  </div>
                </div>
              </div>

              {/* Submit Button */}
              <div className="flex items-center justify-end pt-4 border-t border-[var(--border-color)]">
                <Button
                  type="submit"
                  variant="primary"
                  size="lg"
                  icon={submitting ? undefined : <ArrowRight size={18} />}
                  disabled={submitting}
                  className="w-full md:w-auto"
                >
                  {submitting 
                    ? 'Creating...' 
                    : meetingType === 'now' 
                      ? 'Start Meeting' 
                      : 'Schedule Meeting'
                  }
                </Button>
              </div>
            </form>
          </Card>
        </motion.div>

        {/* Right Column - Scheduler Preview */}
        <motion.div 
          initial={{ opacity: 0, x: 16 }} 
          animate={{ opacity: 1, x: 0 }} 
          transition={{ delay: 0.2 }}
        >
          <Card className="!p-8 sticky top-8">
            <h2 className="text-lg font-semibold text-[var(--text-primary)] mb-4">
              Scheduler Preview
            </h2>
            
            {meetingType === 'now' ? (
              <div className="text-center py-8">
                <div className="w-16 h-16 rounded-full bg-[#14B8A6]/10 flex items-center justify-center mx-auto mb-4">
                  <Zap size={32} className="text-[#14B8A6]" />
                </div>
                <p className="text-[var(--text-primary)] font-medium">
                  MeetOS will join immediately
                </p>
                <p className="text-[var(--text-muted)] text-sm mt-2">
                  As soon as you click "Start Meeting"
                </p>
              </div>
            ) : scheduledDateTime ? (
              <div className="space-y-4">
                <div className="p-4 rounded-xl bg-[#3B82F6]/12">
                  <div className="flex items-center gap-3 mb-2">
                    <CheckCircle2 size={20} className="text-[#3B82F6]" />
                    <span className="font-medium text-[#3B82F6]">
                      MeetOS will join automatically
                    </span>
                  </div>
                  
                  <div className="mt-4 space-y-3">
                    <div>
                      <div className="text-sm text-[var(--text-muted)]">Date</div>
                      <div className="text-lg font-medium text-[var(--text-primary)]">
                        {formatDate(scheduledDateTime)}
                      </div>
                    </div>
                    
                    <div>
                      <div className="text-sm text-[var(--text-muted)]">Time</div>
                      <div className="text-lg font-medium text-[var(--text-primary)]">
                        {formatTime(scheduledDateTime)}
                      </div>
                    </div>
                    
                    <div>
                      <div className="text-sm text-[var(--text-muted)]">Timezone</div>
                      <div className="text-lg font-medium text-[var(--text-primary)]">
                        {timezone}
                      </div>
                    </div>
                    
                    <div className="pt-3 border-t border-[var(--border-color)]">
                      <div className="text-sm text-[var(--text-muted)]">Countdown</div>
                      <div className={`text-lg font-medium ${countdown?.isPast ? 'text-red-500' : 'text-[var(--text-primary)]'}`}>
                        {countdown?.text || 'Calculating...'}
                      </div>
                    </div>
                    
                    {expectedEndTime && (
                      <div className="pt-3 border-t border-[var(--border-color)]">
                        <div className="text-sm text-[var(--text-muted)]">Expected End</div>
                        <div className="text-lg font-medium text-[var(--text-primary)]">
                          {formatTime(expectedEndTime)}
                        </div>
                      </div>
                    )}
                  </div>
                </div>
                
                <div className="p-4 rounded-xl bg-[var(--input-bg)]">
                  <h3 className="font-medium text-[var(--text-primary)] mb-2">Meeting Details</h3>
                  <div className="space-y-1 text-sm">
                    <p className="text-[var(--text-muted)]">
                      <span className="text-[var(--text-primary)]">Name:</span> {title || 'Not set'}
                    </p>
                    <p className="text-[var(--text-muted)]">
                      <span className="text-[var(--text-primary)]">Duration:</span> {duration} minutes
                    </p>
                    <p className="text-[var(--text-muted)]">
                      <span className="text-[var(--text-primary)]">Spoken Language:</span> {spokenLanguage === 'bn' ? 'Bengali (Bangladesh)' : 'English'}
                    </p>
                  </div>
                </div>
              </div>
            ) : (
              <div className="text-center py-8 text-[var(--text-muted)]">
                <CalendarIcon size={32} className="mx-auto mb-2 opacity-50" />
                <p>Select a date and time to preview</p>
              </div>
            )}
          </Card>
        </motion.div>
      </div>
    </div>
  );
}