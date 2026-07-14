import { useState, useEffect, useCallback, useMemo } from 'react';
import { useNavigate } from 'react-router-dom';
import { motion, AnimatePresence } from 'framer-motion';
import {
  CalendarDays,
  ChevronLeft,
  ChevronRight,
  Clock,
  X,
} from 'lucide-react';
import { api } from '@/lib/api';
import { fmtDate, fmtDuration } from '@/lib/format';
import { cn } from '@/lib/utils';
import { Card } from '@/components/ui/Card';
import { StateBadge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Loading } from '@/components/ui/Loading';
import { EmptyState } from '@/components/ui/EmptyState';
import { ErrorBanner } from '@/components/ui/ErrorMessage';
import type { MeetingRow } from '@/types';

const DAY_NAMES = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
const MONTH_NAMES = [
  'January', 'February', 'March', 'April', 'May', 'June',
  'July', 'August', 'September', 'October', 'November', 'December',
];

function getDaysInMonth(year: number, month: number): number {
  return new Date(year, month + 1, 0).getDate();
}

function getFirstDayOfMonth(year: number, month: number): number {
  return new Date(year, month, 1).getDay();
}

function dateKey(year: number, month: number, day: number): string {
  return `${year}-${String(month + 1).padStart(2, '0')}-${String(day).padStart(2, '0')}`;
}

// State-colored pill for calendar cells
const STATE_PILL: Record<string, string> = {
  completed: 'bg-success-dim text-success',
  active: 'bg-primary-dim text-primary',
  failed: 'bg-danger-dim text-danger',
  cancelled: 'bg-[var(--text-muted)]/10 text-[var(--text-muted)]',
  // Scheduled (not yet started) meetings are surfaced as "pending".
  pending: 'bg-warning-dim text-warning',
};

function pillColor(state: string): string {
  return STATE_PILL[state] || 'bg-[var(--bg-secondary)] text-[var(--text-secondary)]';
}

export default function CalendarPage() {
  const navigate = useNavigate();
  const now = new Date();
  const [year, setYear] = useState(now.getFullYear());
  const [month, setMonth] = useState(now.getMonth());
  const [selectedDate, setSelectedDate] = useState<string | null>(null);
  const [meetings, setMeetings] = useState<MeetingRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      // Completed/past meetings come from /meetings (persisted on disk).
      // Scheduled (future) meetings live only in the scheduler and are served
      // by /meetings/upcoming, so fetch both and merge them for the calendar.
      const [data, upcomingData] = await Promise.all([
        api.meetings(),
        api.upcoming().catch(() => ({ meetings: [] })),
      ]);

      const scheduledRows: MeetingRow[] = (upcomingData.meetings || []).map(
        (m) => ({
          session_id: m.id,
          title: m.title,
          meet_url: m.meet_url,
          date: m.start_time,
          duration_seconds: (m.duration_minutes || 0) * 60,
          participants: [],
          state: 'pending' as MeetingRow['state'],
          error: null,
        })
      );

      // Avoid duplicates if a meeting appears in both lists.
      const seen = new Set(data.meetings.map((m) => m.session_id));
      const merged = [
        ...data.meetings,
        ...scheduledRows.filter((m) => !seen.has(m.session_id)),
      ];

      setMeetings(merged);
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  // Group meetings by date
  const meetingsByDate = useMemo(() => {
    const map: Record<string, MeetingRow[]> = {};
    for (const m of meetings) {
      if (!m.date) continue;
      const d = new Date(m.date);
      const key = dateKey(d.getFullYear(), d.getMonth(), d.getDate());
      if (!map[key]) map[key] = [];
      map[key].push(m);
    }
    return map;
  }, [meetings]);

  // Calendar grid
  const daysInMonth = getDaysInMonth(year, month);
  const firstDay = getFirstDayOfMonth(year, month);
  const todayKey = dateKey(now.getFullYear(), now.getMonth(), now.getDate());

  function prevMonth() {
    if (month === 0) { setMonth(11); setYear(year - 1); }
    else setMonth(month - 1);
    setSelectedDate(null);
  }

  function nextMonth() {
    if (month === 11) { setMonth(0); setYear(year + 1); }
    else setMonth(month + 1);
    setSelectedDate(null);
  }

  function goToday() {
    setYear(now.getFullYear());
    setMonth(now.getMonth());
    setSelectedDate(todayKey);
  }

  const selectedMeetings = selectedDate ? (meetingsByDate[selectedDate] || []) : [];

  if (loading) return <div className="p-8"><Loading /></div>;

  // Build grid cells
  const cells: (number | null)[] = [];
  for (let i = 0; i < firstDay; i++) cells.push(null);
  for (let d = 1; d <= daysInMonth; d++) cells.push(d);
  while (cells.length % 7 !== 0) cells.push(null);

  return (
    <div className="p-8 max-w-7xl mx-auto">
      <ErrorBanner message={error} />

      {/* Header */}
      <div className="flex items-center justify-between mb-6">
        <div className="flex items-center gap-3">
          <div className="p-2.5 rounded-2xl bg-accent-dim">
            <CalendarDays size={22} className="text-accent" />
          </div>
          <div>
            <h1 className="text-2xl font-bold text-[var(--text-primary)]">
              {MONTH_NAMES[month]} {year}
            </h1>
            <p className="text-sm text-[var(--text-muted)]">
              {meetings.length} total meetings
            </p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <Button variant="ghost" size="sm" onClick={goToday}>Today</Button>
          <Button variant="ghost" size="sm" icon={<ChevronLeft size={16} />} onClick={prevMonth} />
          <Button variant="ghost" size="sm" icon={<ChevronRight size={16} />} onClick={nextMonth} />
        </div>
      </div>

      <div className="flex gap-6">
        {/* Calendar Grid */}
        <div className="flex-1 min-w-0">
          <Card className="!p-0 overflow-hidden">
            {/* Day headers */}
            <div className="grid grid-cols-7 border-b border-[var(--border)]">
              {DAY_NAMES.map((d) => (
                <div key={d} className="py-3 text-center text-[11px] font-semibold uppercase tracking-wider text-[var(--text-muted)]">
                  {d}
                </div>
              ))}
            </div>

            {/* Date cells */}
            <div className="grid grid-cols-7">
              {cells.map((day, i) => {
                if (day === null) {
                  return <div key={`e-${i}`} className="min-h-[88px] border-b border-r border-[var(--border-subtle)] bg-[var(--bg-secondary)]/30" />;
                }
                const key = dateKey(year, month, day);
                const dayMeetings = meetingsByDate[key] || [];
                const isToday = key === todayKey;
                const isSelected = key === selectedDate;

                return (
                  <button
                    key={key}
                    onClick={() => setSelectedDate(isSelected ? null : key)}
                    className={cn(
                      'min-h-[88px] border-b border-r border-[var(--border-subtle)] p-2 text-left transition-colors',
                      'hover:bg-[var(--surface-hover)]',
                      isSelected && 'bg-primary-dim/40 ring-1 ring-inset ring-primary/30',
                      isToday && !isSelected && 'bg-primary-dim/20',
                    )}
                  >
                    <span className={cn(
                      'inline-flex items-center justify-center w-6 h-6 rounded-full text-xs font-medium',
                      isToday ? 'bg-primary text-white' : 'text-[var(--text-primary)]',
                    )}>
                      {day}
                    </span>
                    {dayMeetings.length > 0 && (
                      <div className="mt-1 space-y-0.5">
                        {dayMeetings.slice(0, 2).map((m) => (
                          <div
                            key={m.session_id}
                            className={cn(
                              'text-[10px] font-medium truncate px-1.5 py-0.5 rounded',
                              pillColor(m.state)
                            )}
                          >
                            {m.title}
                          </div>
                        ))}
                        {dayMeetings.length > 2 && (
                          <div className="text-[10px] text-[var(--text-muted)] px-1.5">
                            +{dayMeetings.length - 2} more
                          </div>
                        )}
                      </div>
                    )}
                  </button>
                );
              })}
            </div>
          </Card>
        </div>

        {/* Selected Day Panel */}
        <AnimatePresence>
          {selectedDate && (
            <motion.div
              initial={{ opacity: 0, x: 16 }}
              animate={{ opacity: 1, x: 0 }}
              exit={{ opacity: 0, x: 16 }}
              className="w-80 shrink-0"
            >
              <Card className="sticky top-8">
                <div className="flex items-center justify-between mb-4">
                  <h3 className="text-sm font-semibold text-[var(--text-primary)]">
                    {new Date(selectedDate + 'T12:00:00').toLocaleDateString(undefined, {
                      weekday: 'long',
                      month: 'long',
                      day: 'numeric',
                    })}
                  </h3>
                  <button
                    onClick={() => setSelectedDate(null)}
                    className="text-[var(--text-muted)] hover:text-[var(--text-primary)] transition-colors"
                  >
                    <X size={16} />
                  </button>
                </div>

                {selectedMeetings.length === 0 ? (
                  <p className="text-sm text-[var(--text-muted)]">No meetings on this day.</p>
                ) : (
                  <div className="space-y-3">
                    {selectedMeetings.map((m) => (
                      <div
                        key={m.session_id}
                        className="py-2.5 border-b border-[var(--border-subtle)] last:border-0 cursor-pointer group"
                        onClick={() => navigate(`/meetings/${m.session_id}`)}
                      >
                        <div className="flex items-center justify-between mb-1">
                          <h4 className="text-sm font-medium text-[var(--text-primary)] truncate group-hover:text-primary transition-colors">
                            {m.title}
                          </h4>
                          <StateBadge state={m.state} />
                        </div>
                        <div className="flex items-center gap-3 text-xs text-[var(--text-muted)]">
                          <span className="flex items-center gap-1">
                            <Clock size={11} />
                            {m.date ? new Date(m.date).toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' }) : '—'}
                          </span>
                          <span>{fmtDuration(m.duration_seconds)}</span>
                          <span>{m.participants.length} people</span>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </Card>
            </motion.div>
          )}
        </AnimatePresence>
      </div>
    </div>
  );
}
