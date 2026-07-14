import { useState, useEffect, useCallback, useMemo } from 'react';
import { useNavigate } from 'react-router-dom';
import { motion } from 'framer-motion';
import {
  Search,
  CalendarDays,
  Clock,
  Users,
  Filter,
  X,
  SlidersHorizontal,
} from 'lucide-react';
import { api } from '@/lib/api';
import { fmtDate, fmtDuration } from '@/lib/format';
import { cn } from '@/lib/utils';
import { Card } from '@/components/ui/Card';
import { StateBadge, SentimentBadge } from '@/components/ui/Badge';
import { Input } from '@/components/ui/Input';
import { Button } from '@/components/ui/Button';
import { Loading, SkeletonCard } from '@/components/ui/Loading';
import { EmptyState } from '@/components/ui/EmptyState';
import { ErrorBanner } from '@/components/ui/ErrorMessage';
import { ParticipantChips } from '@/components/ui/ParticipantChips';
import type { MeetingRow, SessionState, Sentiment } from '@/types';

// ── Filter options ─────────────────────────────────────────────
const ALL_STATES: SessionState[] = [
  'pending', 'joining', 'active', 'leaving', 'recording_done',
  'transcribing', 'summarizing', 'completed', 'failed', 'cancelled',
];

const SENTIMENTS: Sentiment[] = ['positive', 'negative', 'neutral', 'mixed'];

const stagger = {
  hidden: {},
  show: { transition: { staggerChildren: 0.04 } },
};
const fadeUp = {
  hidden: { opacity: 0, y: 12 },
  show: { opacity: 1, y: 0 },
};

export default function Meetings() {
  const navigate = useNavigate();
  const [allMeetings, setAllMeetings] = useState<MeetingRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Filter state
  const [search, setSearch] = useState('');
  const [debouncedSearch, setDebouncedSearch] = useState('');
  const [selectedStates, setSelectedStates] = useState<Set<SessionState>>(new Set());
  const [selectedSentiments, setSelectedSentiments] = useState<Set<Sentiment>>(new Set());
  const [dateFrom, setDateFrom] = useState('');
  const [dateTo, setDateTo] = useState('');
  const [showFilters, setShowFilters] = useState(true);

  // Debounce search
  useEffect(() => {
    const t = setTimeout(() => setDebouncedSearch(search), 350);
    return () => clearTimeout(t);
  }, [search]);

  // Fetch
  const load = useCallback(async () => {
    try {
      const data = await api.meetings();
      setAllMeetings(data.meetings);
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  // Filter logic
  const filtered = useMemo(() => {
    return allMeetings.filter((m) => {
      if (debouncedSearch && !m.title.toLowerCase().includes(debouncedSearch.toLowerCase())) {
        return false;
      }
      if (selectedStates.size > 0 && !selectedStates.has(m.state)) {
        return false;
      }
      const date = m.date ? new Date(m.date) : null;
      if (dateFrom && date) {
        if (date < new Date(dateFrom)) return false;
      }
      if (dateTo && date) {
        const end = new Date(dateTo);
        end.setHours(23, 59, 59, 999);
        if (date > end) return false;
      }
      return true;
    });
  }, [allMeetings, debouncedSearch, selectedStates, selectedSentiments, dateFrom, dateTo]);

  const hasFilters = selectedStates.size > 0 || selectedSentiments.size > 0 || dateFrom || dateTo || search;

  function clearFilters() {
    setSearch('');
    setDebouncedSearch('');
    setSelectedStates(new Set());
    setSelectedSentiments(new Set());
    setDateFrom('');
    setDateTo('');
  }

  function toggleState(s: SessionState) {
    setSelectedStates((prev) => {
      const next = new Set(prev);
      next.has(s) ? next.delete(s) : next.add(s);
      return next;
    });
  }

  function toggleSentiment(s: Sentiment) {
    setSelectedSentiments((prev) => {
      const next = new Set(prev);
      next.has(s) ? next.delete(s) : next.add(s);
      return next;
    });
  }

  if (loading) {
    return (
      <div className="p-8 max-w-7xl mx-auto">
        <div className="h-8 w-48 bg-[var(--border)] rounded mb-6 animate-pulse" />
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          {[1, 2, 3, 4, 5, 6].map((i) => <SkeletonCard key={i} />)}
        </div>
      </div>
    );
  }

  return (
    <div className="p-8 max-w-7xl mx-auto">
      {/* Header */}
      <div className="flex items-center justify-between mb-6">
        <div className="flex items-center gap-3">
          <div className="p-2.5 rounded-2xl bg-primary-dim">
            <CalendarDays size={22} className="text-primary" />
          </div>
          <div>
            <h1 className="text-2xl font-bold text-[var(--text-primary)]">Meetings</h1>
            <p className="text-sm text-[var(--text-muted)]">
              {filtered.length} of {allMeetings.length} meetings
            </p>
          </div>
        </div>
        <Button
          variant="ghost"
          size="sm"
          icon={<SlidersHorizontal size={16} />}
          onClick={() => setShowFilters(!showFilters)}
        >
          {showFilters ? 'Hide Filters' : 'Show Filters'}
        </Button>
      </div>

      <ErrorBanner message={error} />

      <div className={cn('flex gap-6', !showFilters && 'flex-col')}>
        {/* ── Filter Sidebar ──────────────────────────────────────── */}
        {showFilters && (
          <motion.aside
            initial={{ opacity: 0, x: -16 }}
            animate={{ opacity: 1, x: 0 }}
            className="w-64 shrink-0"
          >
            <Card className="sticky top-8">
              <div className="flex items-center justify-between mb-4">
                <div className="flex items-center gap-2">
                  <Filter size={16} className="text-primary" />
                  <span className="text-sm font-semibold text-[var(--text-primary)]">Filters</span>
                </div>
                {hasFilters && (
                  <Button variant="ghost" size="sm" icon={<X size={14} />} onClick={clearFilters}>
                    Clear
                  </Button>
                )}
              </div>

              {/* Search */}
              <div className="mb-5">
                <Input
                  placeholder="Search meetings..."
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  icon={<Search size={16} />}
                />
              </div>

              {/* Status filter */}
              <div className="mb-5">
                <h3 className="text-xs font-semibold uppercase tracking-wide text-[var(--text-muted)] mb-2">
                  Status
                </h3>
                <div className="flex flex-wrap gap-1.5">
                  {ALL_STATES.map((s) => (
                    <button
                      key={s}
                      onClick={() => toggleState(s)}
                      className={cn(
                        'px-2 py-1 rounded-lg text-[11px] font-medium capitalize transition-colors',
                        selectedStates.has(s)
                          ? 'bg-primary text-white'
                          : 'bg-[var(--bg-secondary)] text-[var(--text-muted)] hover:text-[var(--text-primary)]'
                      )}
                    >
                      {s}
                    </button>
                  ))}
                </div>
              </div>

              {/* Date range */}
              <div className="mb-5">
                <h3 className="text-xs font-semibold uppercase tracking-wide text-[var(--text-muted)] mb-2">
                  Date Range
                </h3>
                <div className="space-y-2">
                  <input
                    type="date"
                    value={dateFrom}
                    onChange={(e) => setDateFrom(e.target.value)}
                    className="w-full px-3 py-1.5 rounded-lg text-xs bg-[var(--bg-secondary)] border border-[var(--border)] text-[var(--text-primary)]"
                  />
                  <input
                    type="date"
                    value={dateTo}
                    onChange={(e) => setDateTo(e.target.value)}
                    className="w-full px-3 py-1.5 rounded-lg text-xs bg-[var(--bg-secondary)] border border-[var(--border)] text-[var(--text-primary)]"
                  />
                </div>
              </div>

              {/* Sentiment */}
              <div>
                <h3 className="text-xs font-semibold uppercase tracking-wide text-[var(--text-muted)] mb-2">
                  Sentiment
                </h3>
                <div className="flex flex-wrap gap-1.5">
                  {SENTIMENTS.map((s) => (
                    <button
                      key={s}
                      onClick={() => toggleSentiment(s)}
                      className={cn(
                        'px-2 py-1 rounded-lg text-[11px] font-medium capitalize transition-colors',
                        selectedSentiments.has(s)
                          ? 'bg-primary text-white'
                          : 'bg-[var(--bg-secondary)] text-[var(--text-muted)] hover:text-[var(--text-primary)]'
                      )}
                    >
                      {s}
                    </button>
                  ))}
                </div>
              </div>
            </Card>
          </motion.aside>
        )}

        {/* ── Meeting Cards Grid ──────────────────────────────────── */}
        <div className="flex-1 min-w-0">
          {filtered.length === 0 ? (
            <EmptyState
              icon={<CalendarDays />}
              title={hasFilters ? 'No meetings match your filters' : 'No meetings yet'}
              subtitle={hasFilters ? 'Try adjusting or clearing your filters.' : 'Create your first meeting to get started.'}
              action={
                !hasFilters ? (
                  <Button variant="primary" onClick={() => navigate('/new')}>
                    Create Meeting
                  </Button>
                ) : undefined
              }
            />
          ) : (
            <motion.div
              variants={stagger}
              initial="hidden"
              animate="show"
              className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4"
            >
              {filtered.map((m) => (
                <motion.div key={m.session_id} variants={fadeUp}>
                  <Card
                    hover
                    onClick={() => navigate(`/meetings/${m.session_id}`)}
                    className="h-full"
                  >
                    <div className="flex items-start justify-between mb-3">
                      <h3 className="text-sm font-semibold text-[var(--text-primary)] line-clamp-2 flex-1 mr-2">
                        {m.title}
                      </h3>
                      <StateBadge state={m.state} />
                    </div>

                    <div className="flex items-center gap-3 text-xs text-[var(--text-muted)] mb-3">
                      <span className="flex items-center gap-1">
                        <CalendarDays size={12} />
                        {fmtDate(m.date)}
                      </span>
                      <span className="flex items-center gap-1">
                        <Clock size={12} />
                        {fmtDuration(m.duration_seconds)}
                      </span>
                    </div>

                    {m.participants.length > 0 && (
                      <div className="mb-3">
                        <ParticipantChips names={m.participants} max={4} />
                      </div>
                    )}

                    {m.error && (
                      <p className="text-xs text-danger mt-2 truncate">{m.error}</p>
                    )}
                  </Card>
                </motion.div>
              ))}
            </motion.div>
          )}
        </div>
      </div>
    </div>
  );
}
