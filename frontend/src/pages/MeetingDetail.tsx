import { useState, useEffect, useCallback, useRef } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import { motion, AnimatePresence } from 'framer-motion';
import {
  ArrowLeft,
  Download,
  FileText,
  Clock,
  Users,
  Globe,
  CalendarDays,
  Zap,
  AlertTriangle,
  CheckCircle2,
  ListChecks,
  Target,
  MessageSquare,
  Radio,
  Volume2,
  ChevronDown,
  Copy,
  Share2,
  Sparkles,
  Lightbulb,
  ShieldAlert,
  FileSpreadsheet,
} from 'lucide-react';
import { api } from '@/lib/api';
import { fmtDate, fmtDuration, fmtTimestamp } from '@/lib/format';
import { cn } from '@/lib/utils';
import { Card } from '@/components/ui/Card';
import { StateBadge, SentimentBadge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Loading } from '@/components/ui/Loading';
import { EmptyState } from '@/components/ui/EmptyState';
import { ErrorBanner, SuccessBanner } from '@/components/ui/ErrorMessage';
import { ParticipantChips } from '@/components/ui/ParticipantChips';
import { useEventStream } from '@/hooks/useEventStream';
import { usePoll } from '@/hooks/usePoll';
import type {
  Meeting,
  MeetingSummary,
  Transcript,
  TranscriptSegment,
  CaptionEntry,
  SSEEvent,
  CaptionInsights,
} from '@/types';

type Tab = 'overview' | 'summary' | 'transcript' | 'captions' | 'audio';

const TABS: { key: Tab; label: string; icon: any }[] = [
  { key: 'overview', label: 'Overview', icon: Target },
  { key: 'summary', label: 'Summary', icon: FileText },
  { key: 'transcript', label: 'Transcript', icon: MessageSquare },
  { key: 'captions', label: 'Captions', icon: Radio },
  { key: 'audio', label: 'Audio', icon: Volume2 },
];

export default function MeetingDetail() {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const [meeting, setMeeting] = useState<Meeting | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<Tab>('overview');
  const [quickSummaryMsg, setQuickSummaryMsg] = useState<string | null>(null);

  // Lazy-loaded tab data
  const [transcript, setTranscript] = useState<Transcript | null>(null);
  const [transcriptLoading, setTranscriptLoading] = useState(false);
  const [captions, setCaptions] = useState<CaptionEntry[]>([]);
  const [captionsLive, setCaptionsLive] = useState(false);
  const [captionInsights, setCaptionInsights] = useState<CaptionInsights | null>(null);
  const [captionInsightsLoading, setCaptionInsightsLoading] = useState(false);
  const captionsEndRef = useRef<HTMLDivElement>(null);
  const [autoScroll, setAutoScroll] = useState(true);
  
  // Load captions count for overview
  useEffect(() => {
    if (!id) return;
    api.captions(id)
      .then(data => {
        setCaptions(data.captions);
        setCaptionsLive(data.live);
      })
      .catch(() => {});
  }, [id]);

  // Load meeting
  const loadMeeting = useCallback(async () => {
    if (!id) return;
    try {
      const data = await api.meeting(id);
      setMeeting(data);
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  }, [id]);

  useEffect(() => { loadMeeting(); }, [loadMeeting]);

  // SSE for live meetings
  const sseUrl = meeting?.live && id ? api.eventsUrl(id) : null;
  useEventStream(sseUrl, (_e: SSEEvent) => { loadMeeting(); });

  // Load transcript on tab open
  useEffect(() => {
    if (activeTab !== 'transcript' || transcript || !id) return;
    setTranscriptLoading(true);
    api.transcript(id)
      .then(setTranscript)
      .catch(() => setTranscript(null))
      .finally(() => setTranscriptLoading(false));
  }, [activeTab, transcript, id]);

  // Captions polling
  useEffect(() => {
    if (activeTab !== 'captions' || !id) return;
    let cancelled = false;
    const poll = async () => {
      try {
        const d = await api.captions(id);
        if (!cancelled) {
          setCaptions(d.captions);
          setCaptionsLive(d.live);
        }
      } catch { /* noop */ }
    };
    poll();
    const t = setInterval(poll, 4000);
    return () => { cancelled = true; clearInterval(t); };
  }, [activeTab, id]);

  // Load caption insights
  useEffect(() => {
    if (activeTab !== 'captions' || captionInsights || !id) return;
    setCaptionInsightsLoading(true);
    api.captionInsights(id)
      .then(setCaptionInsights)
      .catch(() => setCaptionInsights(null))
      .finally(() => setCaptionInsightsLoading(false));
  }, [activeTab, captionInsights, id]);

  // Auto-scroll captions
  useEffect(() => {
    if (autoScroll && captionsEndRef.current) {
      captionsEndRef.current.scrollIntoView({ behavior: 'smooth' });
    }
  }, [captions, autoScroll]);

  // Quick summary
  const handleQuickSummary = async () => {
    if (!id) return;
    try {
      await api.quickSummary(id);
      setQuickSummaryMsg('Quick summary generated! Refresh to see it.');
      loadMeeting();
    } catch (e) {
      setQuickSummaryMsg(e instanceof Error ? e.message : 'Failed to generate');
    }
  };

  const handleCopyLink = () => {
    navigator.clipboard.writeText(window.location.href);
    setQuickSummaryMsg('Link copied to clipboard!');
    setTimeout(() => setQuickSummaryMsg(null), 2000);
  };

  if (loading) return <div className="p-8"><Loading /></div>;
  if (!meeting || error) {
    return (
      <div className="p-8">
        <ErrorBanner message={error || 'Meeting not found'} />
        <Button variant="ghost" icon={<ArrowLeft size={16} />} onClick={() => navigate('/meetings')}>
          Back to Meetings
        </Button>
      </div>
    );
  }

  const { metadata: meta, summary, live } = meeting;

  return (
    <div className="min-h-full">
      {/* ── Hero Header ─────────────────────────────────────────── */}
      <div className="bg-gradient-to-br from-primary/10 via-accent/5 to-transparent border-b border-[var(--border)] px-8 py-8">
        <div className="max-w-5xl mx-auto">
          <button
            onClick={() => navigate('/meetings')}
            className="flex items-center gap-1.5 text-sm text-[var(--text-muted)] hover:text-[var(--text-primary)] transition-colors mb-4"
          >
            <ArrowLeft size={16} /> Back to Meetings
          </button>

          <div className="flex items-start justify-between gap-4">
            <div className="flex-1 min-w-0">
              <div className="flex items-center gap-3 mb-2 flex-wrap">
                <h1 className="text-2xl font-bold text-[var(--text-primary)]">{meta.title}</h1>
                <StateBadge state={meta.state} />
                {live && (
                  <span className="flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-danger-dim text-danger text-xs font-semibold">
                    <span className="w-2 h-2 rounded-full bg-danger animate-pulse-dot" />
                    LIVE
                  </span>
                )}
              </div>

              <div className="flex items-center gap-4 text-sm text-[var(--text-muted)] flex-wrap">
                <span className="flex items-center gap-1.5">
                  <CalendarDays size={14} /> {fmtDate(meta.actual_start || meta.scheduled_start)}
                </span>
                <span className="flex items-center gap-1.5">
                  <Clock size={14} /> {fmtDuration(meta.duration_seconds)}
                </span>
                <span className="flex items-center gap-1.5">
                  <Users size={14} /> {meta.peak_participant_count} participants
                </span>
                {meta.language && (
                  <span className="flex items-center gap-1.5">
                    <Globe size={14} /> {meta.language}
                  </span>
                )}
              </div>

              {meta.unique_participants.length > 0 && (
                <div className="mt-3">
                  <ParticipantChips names={meta.unique_participants} max={6} />
                </div>
              )}
            </div>

            <div className="flex items-center gap-2 shrink-0 flex-wrap">
              {meta.state === 'completed' && (
                <Button
                  variant="outline"
                  size="sm"
                  icon={<Download size={14} />}
                  onClick={async () => {
                    try {
                      await api.downloadReport(meta.session_id);
                    } catch (e) {
                      console.error('Failed to download report:', e);
                    }
                  }}
                >
                  PDF Report
                </Button>
              )}
              {meta.state === 'completed' && (
                <Button
                  variant="outline"
                  size="sm"
                  icon={<FileSpreadsheet size={14} />}
                  onClick={async () => {
                    try {
                      await api.downloadAttendance(meta.session_id);
                    } catch (e) {
                      console.error('Failed to download attendance report:', e);
                    }
                  }}
                >
                  Attendance Report
                </Button>
              )}
              <Button variant="ghost" size="sm" icon={<Zap size={14} />} onClick={handleQuickSummary}>
                Quick Summary
              </Button>
              <Button variant="ghost" size="sm" icon={<Share2 size={14} />} onClick={handleCopyLink}>
                Share
              </Button>
            </div>
          </div>
        </div>
      </div>

      {/* ── Tab Bar ─────────────────────────────────────────────── */}
      <div className="sticky top-0 z-10 bg-[var(--bg)]/90 backdrop-blur-md border-b border-[var(--border)]">
        <div className="max-w-5xl mx-auto px-8">
          <div className="flex gap-1">
            {TABS.map(({ key, label, icon: Icon }) => (
              <button
                key={key}
                onClick={() => setActiveTab(key)}
                className={cn(
                  'flex items-center gap-2 px-4 py-3 text-sm font-medium border-b-2 transition-colors',
                  activeTab === key
                    ? 'border-primary text-primary'
                    : 'border-transparent text-[var(--text-muted)] hover:text-[var(--text-primary)]'
                )}
              >
                <Icon size={15} />
                {label}
              </button>
            ))}
          </div>
        </div>
      </div>

      <SuccessBanner message={quickSummaryMsg} className="max-w-5xl mx-auto mt-4 mx-8" />

      {/* ── Tab Content ─────────────────────────────────────────── */}
      <div className="max-w-5xl mx-auto p-8">
        <AnimatePresence mode="wait">
          {activeTab === 'overview' && (
            <motion.div key="overview" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}>
              <OverviewTab summary={summary} metadata={meta} captionsCount={captions.length} />
            </motion.div>
          )}
          {activeTab === 'summary' && (
            <motion.div key="summary" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}>
              <SummaryTab summary={summary} />
            </motion.div>
          )}
          {activeTab === 'transcript' && (
            <motion.div key="transcript" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}>
              <TranscriptTab transcript={transcript} loading={transcriptLoading} />
            </motion.div>
          )}
          {activeTab === 'captions' && (
            <motion.div key="captions" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}>
              <CaptionsTab
                captions={captions}
                live={captionsLive}
                autoScroll={autoScroll}
                onToggleAutoScroll={() => setAutoScroll(!autoScroll)}
                endRef={captionsEndRef}
                onJumpToLatest={() => captionsEndRef.current?.scrollIntoView({ behavior: 'smooth' })}
                insights={captionInsights}
                insightsLoading={captionInsightsLoading}
              />
            </motion.div>
          )}
          {activeTab === 'audio' && (
            <motion.div key="audio" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}>
              <AudioTab sessionId={meta.session_id} />
            </motion.div>
          )}
        </AnimatePresence>
      </div>
    </div>
  );
}

// ── Overview Tab ─────────────────────────────────────────────────
function OverviewTab({
  summary,
  metadata,
  captionsCount,
}: {
  summary: MeetingSummary | null;
  metadata: any;
  captionsCount: number;
}) {
  // Helper to get display name for language code
  const getLanguageDisplayName = (code: string | null | undefined) => {
    if (!code) return 'Unknown';
    const names: Record<string, string> = { bn: 'Bengali (Bangladesh)', en: 'English' };
    return names[code] || code;
  };

  return (
    <div className="grid gap-6">
      {/* Meeting Details Card */}
      <Card>
        <div className="flex items-center gap-2 mb-3">
          <ListChecks size={18} className="text-primary" />
          <h3 className="text-base font-semibold text-[var(--text-primary)]">Meeting Details</h3>
        </div>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div>
            <p className="text-sm text-[var(--text-muted)]">Caption language requested</p>
            <p className="text-[var(--text-primary)] font-medium">
              Bengali (Bangladesh)
            </p>
          </div>
          <div>
            <p className="text-sm text-[var(--text-muted)]">Caption language applied</p>
            <p className="text-[var(--text-primary)] font-medium">
              {captionsCount > 0 ? 'Yes' : 'No'}
            </p>
          </div>
          <div>
            <p className="text-sm text-[var(--text-muted)]">Transcript source used</p>
            <p className="text-[var(--text-primary)] font-medium">
              {metadata.transcript_source || 'N/A'}
            </p>
          </div>
          <div>
            <p className="text-sm text-[var(--text-muted)]">Captured caption lines</p>
            <p className="text-[var(--text-primary)] font-medium">
              {captionsCount}
            </p>
          </div>
        </div>
      </Card>

      {/* Overview card */}
      {summary && (
        <Card>
          <div className="flex items-center gap-2 mb-3">
            <Sparkles size={18} className="text-primary" />
            <h3 className="text-base font-semibold text-[var(--text-primary)]">AI Overview</h3>
          </div>
          <blockquote className="text-sm text-[var(--text-secondary)] leading-relaxed border-l-4 border-primary/40 pl-4 italic">
            {summary.overview}
          </blockquote>
        </Card>
      )}

      {summary && (
        <>
          {/* Sentiment + Key Points row */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
            <Card>
              <div className="flex items-center gap-2 mb-3">
                <Target size={18} className="text-accent" />
                <h3 className="text-base font-semibold text-[var(--text-primary)]">Sentiment</h3>
              </div>
              <SentimentBadge sentiment={summary.sentiment} className="text-base px-4 py-2" />
            </Card>

            <Card>
              <div className="flex items-center gap-2 mb-3">
                <Lightbulb size={18} className="text-warning" />
                <h3 className="text-base font-semibold text-[var(--text-primary)]">Key Points</h3>
              </div>
              {summary.key_points.length > 0 ? (
                <ul className="space-y-2">
                  {summary.key_points.map((kp, i) => (
                    <li key={i} className="flex items-start gap-2 text-sm text-[var(--text-secondary)]">
                      <CheckCircle2 size={14} className="text-success mt-0.5 shrink-0" />
                      {kp}
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="text-sm text-[var(--text-muted)]">No key points recorded</p>
              )}
            </Card>
          </div>

          {/* Decisions */}
          {summary.decisions.length > 0 && (
            <Card>
              <div className="flex items-center gap-2 mb-3">
                <Target size={18} className="text-info" />
                <h3 className="text-base font-semibold text-[var(--text-primary)]">Key Decisions</h3>
              </div>
              <div className="space-y-2">
                {summary.decisions.map((d, i) => (
                  <div key={i} className="flex items-start gap-3 py-2 border-b border-[var(--border-subtle)] last:border-0">
                    <span className="flex items-center justify-center w-6 h-6 rounded-full bg-info-dim text-info text-xs font-bold shrink-0">
                      {i + 1}
                    </span>
                    <p className="text-sm text-[var(--text-secondary)]">{d}</p>
                  </div>
                ))}
              </div>
            </Card>
          )}

          {/* Action Items */}
          {summary.action_items.length > 0 && (
            <Card>
              <div className="flex items-center gap-2 mb-3">
                <ListChecks size={18} className="text-success" />
                <h3 className="text-base font-semibold text-[var(--text-primary)]">Action Items</h3>
              </div>
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead>
                    <tr className="border-b border-[var(--border)]">
                      <th className="text-left py-2 px-3 text-xs font-semibold text-[var(--text-muted)] uppercase">Task</th>
                      <th className="text-left py-2 px-3 text-xs font-semibold text-[var(--text-muted)] uppercase">Owner</th>
                      <th className="text-left py-2 px-3 text-xs font-semibold text-[var(--text-muted)] uppercase">Due</th>
                    </tr>
                  </thead>
                  <tbody>
                    {summary.action_items.map((ai, i) => (
                      <tr key={i} className="border-b border-[var(--border-subtle)] last:border-0">
                        <td className="py-2.5 px-3 text-[var(--text-primary)]">{ai.description}</td>
                        <td className="py-2.5 px-3 text-[var(--text-secondary)]">{ai.owner || '—'}</td>
                        <td className="py-2.5 px-3 text-[var(--text-secondary)]">{ai.due || '—'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Card>
          )}

          {/* Risks */}
          {summary.risks.length > 0 && (
            <Card>
              <div className="flex items-center gap-2 mb-3">
                <ShieldAlert size={18} className="text-danger" />
                <h3 className="text-base font-semibold text-[var(--text-primary)]">Risks & Concerns</h3>
              </div>
              <div className="space-y-2">
                {summary.risks.map((r, i) => (
                  <div key={i} className="flex items-start gap-2 px-3 py-2 rounded-xl bg-danger-dim/50 border border-danger/20">
                    <AlertTriangle size={14} className="text-danger mt-0.5 shrink-0" />
                    <p className="text-sm text-[var(--text-secondary)]">{r}</p>
                  </div>
                ))}
              </div>
            </Card>
          )}

          {/* Next Steps */}
          {summary.next_steps.length > 0 && (
            <Card>
              <div className="flex items-center gap-2 mb-3">
                <ChevronDown size={18} className="text-accent" />
                <h3 className="text-base font-semibold text-[var(--text-primary)]">Next Steps</h3>
              </div>
              <ul className="space-y-2">
                {summary.next_steps.map((ns, i) => (
                  <li key={i} className="flex items-start gap-2 text-sm text-[var(--text-secondary)]">
                    <span className="w-5 h-5 rounded-full bg-accent-dim text-accent text-xs font-bold flex items-center justify-center shrink-0 mt-0.5">
                      {i + 1}
                    </span>
                    {ns}
                  </li>
                ))}
              </ul>
            </Card>
          )}
        </>
      )}
    </div>
  );
}

// ── Summary Tab ──────────────────────────────────────────────────
function SummaryTab({ summary }: { summary: MeetingSummary | null }) {
  if (!summary) {
    return (
      <EmptyState
        icon={<FileText />}
        title="No summary available"
        subtitle="Generate a quick summary from the Actions menu above."
      />
    );
  }

  return (
    <Card>
      <div className="prose prose-sm max-w-none dark:prose-invert">
        <h3 className="text-lg font-semibold text-[var(--text-primary)] mb-4">Meeting Summary</h3>
        <div className="text-sm text-[var(--text-secondary)] leading-relaxed whitespace-pre-wrap">
          {summary.overview}
        </div>

        {summary.key_points.length > 0 && (
          <>
            <h4 className="text-base font-semibold text-[var(--text-primary)] mt-6 mb-2">Key Points</h4>
            <ul className="list-disc list-inside text-sm text-[var(--text-secondary)] space-y-1">
              {summary.key_points.map((kp, i) => <li key={i}>{kp}</li>)}
            </ul>
          </>
        )}

        {summary.decisions.length > 0 && (
          <>
            <h4 className="text-base font-semibold text-[var(--text-primary)] mt-6 mb-2">Decisions Made</h4>
            <ol className="list-decimal list-inside text-sm text-[var(--text-secondary)] space-y-1">
              {summary.decisions.map((d, i) => <li key={i}>{d}</li>)}
            </ol>
          </>
        )}

        {summary.action_items.length > 0 && (
          <>
            <h4 className="text-base font-semibold text-[var(--text-primary)] mt-6 mb-2">Action Items</h4>
            <ul className="text-sm text-[var(--text-secondary)] space-y-1">
              {summary.action_items.map((ai, i) => (
                <li key={i}>
                  <strong>{ai.description}</strong>
                  {ai.owner && ` — ${ai.owner}`}
                  {ai.due && ` (due: ${ai.due})`}
                </li>
              ))}
            </ul>
          </>
        )}

        {summary.next_steps.length > 0 && (
          <>
            <h4 className="text-base font-semibold text-[var(--text-primary)] mt-6 mb-2">Next Steps</h4>
            <ol className="list-decimal list-inside text-sm text-[var(--text-secondary)] space-y-1">
              {summary.next_steps.map((ns, i) => <li key={i}>{ns}</li>)}
            </ol>
          </>
        )}

        <p className="text-xs text-[var(--text-muted)] mt-6">
          Generated: {fmtDate(summary.generated_at)}
        </p>
      </div>
    </Card>
  );
}

// ── Transcript Tab ───────────────────────────────────────────────
function TranscriptTab({ transcript, loading }: { transcript: Transcript | null; loading: boolean }) {
  if (loading) return <Loading />;
  if (!transcript) {
    return (
      <EmptyState
        icon={<MessageSquare />}
        title="No transcript available"
        subtitle="Transcripts are generated automatically after the meeting ends."
      />
    );
  }

  // Group segments by speaker
  return (
    <div className="space-y-1">
      {transcript.segments.map((seg: TranscriptSegment, i: number) => (
        <motion.div
          key={i}
          initial={{ opacity: 0, y: 4 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ delay: Math.min(i * 0.01, 0.5) }}
          className="flex gap-3 py-2.5 px-3 rounded-xl hover:bg-[var(--surface-hover)] transition-colors"
        >
          <div className="shrink-0 w-8 text-center">
            <div className="w-7 h-7 rounded-full bg-primary-dim text-primary text-xs font-bold flex items-center justify-center">
              {(seg.speaker || '?')[0].toUpperCase()}
            </div>
          </div>
          <div className="flex-1 min-w-0">
            <div className="flex items-center gap-2 mb-0.5">
              <span className="text-xs font-semibold text-[var(--text-primary)]">
                {seg.speaker || 'Unknown'}
              </span>
              <span className="text-[11px] font-mono text-[var(--text-muted)]">
                {fmtTimestamp(seg.start)}
              </span>
            </div>
            <p className="text-sm text-[var(--text-secondary)] leading-relaxed">{seg.text}</p>
          </div>
        </motion.div>
      ))}
    </div>
  );
}

// ── Captions Tab ─────────────────────────────────────────────────
function CaptionsTab({
  captions,
  live,
  autoScroll,
  onToggleAutoScroll,
  endRef,
  onJumpToLatest,
  insights,
  insightsLoading,
}: {
  captions: CaptionEntry[];
  live: boolean;
  autoScroll: boolean;
  onToggleAutoScroll: () => void;
  endRef: React.RefObject<HTMLDivElement | null>;
  onJumpToLatest: () => void;
  insights: CaptionInsights | null;
  insightsLoading: boolean;
}) {
  if (captions.length === 0) {
    return (
      <EmptyState
        icon={<Radio />}
        title="No captions yet"
        subtitle={live ? 'Waiting for captions to stream in...' : 'No captions were captured for this meeting.'}
      />
    );
  }

  // Speaker colors
  const speakerColors: Record<string, string> = {};
  const colors = ['text-primary', 'text-accent', 'text-success', 'text-warning', 'text-info', 'text-danger'];
  const chartColors = ['#3B82F6', '#14B8A6', '#22C55E', '#F59E0B', '#06B6D4', '#EF4444'];
  let ci = 0;

  return (
    <div className="space-y-6">
      {/* Caption Insights */}
      {insights && (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
          {/* Speaker Stats */}
          <Card>
            <div className="flex items-center gap-2 mb-4">
              <Users size={18} className="text-primary" />
              <h3 className="text-base font-semibold text-[var(--text-primary)]">Speaker Participation</h3>
            </div>
            <div className="space-y-3">
              {insights.speakers.map((speaker, i) => (
                <div key={i} className="flex items-center gap-3">
                  <div className="w-8 h-8 rounded-full flex items-center justify-center text-xs font-bold shrink-0" style={{ backgroundColor: chartColors[i % chartColors.length] + '20', color: chartColors[i % chartColors.length] }}>
                    {speaker.name[0].toUpperCase()}
                  </div>
                  <div className="flex-1 min-w-0">
                    <div className="flex items-center justify-between mb-1">
                      <span className="text-sm text-[var(--text-primary)] truncate">{speaker.name}</span>
                      <span className="text-xs font-mono text-[var(--text-muted)]">{speaker.caption_count} entries</span>
                    </div>
                    <div className="h-2 rounded-full bg-[var(--border)] overflow-hidden">
                      <div
                        className="h-full rounded-full transition-all"
                        style={{ width: `${speaker.text_percentage}%`, backgroundColor: chartColors[i % chartColors.length] }}
                      />
                    </div>
                  </div>
                </div>
              ))}
            </div>
          </Card>

          {/* Top Speaker + Stats */}
          <Card>
            <div className="flex items-center gap-2 mb-4">
              <Target size={18} className="text-accent" />
              <h3 className="text-base font-semibold text-[var(--text-primary)]">Key Stats</h3>
            </div>
            <div className="space-y-4">
              {insights.top_speaker && (
                <div className="p-4 rounded-xl bg-accent-dim/30 border border-accent/20">
                  <p className="text-xs text-accent font-semibold uppercase mb-1">Top Speaker</p>
                  <p className="text-lg font-bold text-[var(--text-primary)]">{insights.top_speaker.name}</p>
                  <p className="text-sm text-[var(--text-muted)]">
                    {insights.top_speaker.caption_count} entries, {insights.top_speaker.text_percentage}% of conversation
                  </p>
                </div>
              )}
              <div className="grid grid-cols-2 gap-4">
                <div className="p-3 rounded-xl bg-primary-dim/30 border border-primary/20">
                  <p className="text-xs text-primary font-semibold uppercase mb-1">Total Captions</p>
                  <p className="text-xl font-bold text-[var(--text-primary)]">{insights.total_captions}</p>
                </div>
                <div className="p-3 rounded-xl bg-success-dim/30 border border-success/20">
                  <p className="text-xs text-success font-semibold uppercase mb-1">Total Speakers</p>
                  <p className="text-xl font-bold text-[var(--text-primary)]">{insights.speakers.length}</p>
                </div>
              </div>
            </div>
          </Card>
        </div>
      )}

      {/* Controls */}
      <div className="flex items-center justify-between mb-4">
        <div className="flex items-center gap-2">
          {live && (
            <span className="flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-danger-dim text-danger text-xs font-semibold">
              <span className="w-2 h-2 rounded-full bg-danger animate-pulse-dot" />
              LIVE
            </span>
          )}
          <span className="text-xs text-[var(--text-muted)]">{captions.length} entries</span>
        </div>
        <div className="flex items-center gap-2">
          <Button variant="ghost" size="sm" onClick={onToggleAutoScroll}>
            {autoScroll ? 'Pause scroll' : 'Resume scroll'}
          </Button>
          <Button variant="ghost" size="sm" onClick={onJumpToLatest}>
            Jump to latest
          </Button>
        </div>
      </div>

      {/* Caption stream */}
      <div className="space-y-0.5 max-h-[60vh] overflow-y-auto rounded-2xl border border-[var(--border)] p-4">
        {captions.map((c, i) => {
          if (!speakerColors[c.speaker]) {
            speakerColors[c.speaker] = colors[ci % colors.length];
            ci++;
          }
          return (
            <div key={i} className="flex gap-2 py-1.5 text-sm">
              <span className={cn('font-semibold shrink-0 text-xs', speakerColors[c.speaker])}>
                {c.speaker}
              </span>
              <span className="text-[var(--text-secondary)]">{c.text}</span>
            </div>
          );
        })}
        <div ref={endRef} />
      </div>
    </div>
  );
}

// ── Audio Tab ─────────────────────────────────────────────────
function AudioTab({ sessionId }: { sessionId: string }) {
  const [audioUrl, setAudioUrl] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    async function loadAudio() {
      try {
        const token = localStorage.getItem('auth_token');
        const headers: Record<string, string> = {};
        if (token) {
          headers['Authorization'] = `Bearer ${token}`;
        }
        const res = await fetch(`${api.base}/meetings/${sessionId}/audio`, { headers });
        if (!res.ok) {
          throw new Error(`${res.status}: Audio not found`);
        }
        const blob = await res.blob();
        const url = URL.createObjectURL(blob);
        setAudioUrl(url);
        setError(null);
      } catch (e) {
        setError(e instanceof Error ? e.message : 'Failed to load audio');
      } finally {
        setLoading(false);
      }
    }
    loadAudio();
    return () => {
      if (audioUrl) URL.revokeObjectURL(audioUrl);
    };
  }, [sessionId]);

  if (loading) return <Loading />;
  if (error) {
    return (
      <EmptyState
        icon={<Volume2 />}
        title="Audio not available"
        subtitle={error}
      />
    );
  }

  return (
    <Card>
      <div className="space-y-6">
        <div className="flex items-center gap-3">
          <div className="w-12 h-12 rounded-full bg-primary-dim flex items-center justify-center">
            <Volume2 size={24} className="text-primary" />
          </div>
          <div>
            <h3 className="text-base font-semibold text-[var(--text-primary)]">Meeting Audio</h3>
            <p className="text-sm text-[var(--text-muted)]">Play back the recorded meeting audio</p>
          </div>
        </div>
        <audio controls className="w-full">
          <source src={audioUrl} type="audio/wav" />
          Your browser does not support the audio element.
        </audio>
        <div className="flex justify-end">
          <Button
            variant="outline"
            icon={<Download size={14} />}
            onClick={() => api.downloadAudio(sessionId)}
          >
            Download Audio
          </Button>
        </div>
      </div>
    </Card>
  );
}