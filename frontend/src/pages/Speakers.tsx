import { useState, useEffect, useCallback } from 'react';
import { motion } from 'framer-motion';
import {
  UsersRound,
  Mic,
  Clock,
  Award,
  TrendingUp,
} from 'lucide-react';
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
  PieChart,
  Pie,
  Cell,
  Legend,
} from 'recharts';
import { api } from '@/lib/api';
import { Card, StatCard } from '@/components/ui/Card';
import { Loading, SkeletonCard } from '@/components/ui/Loading';
import { EmptyState } from '@/components/ui/EmptyState';
import { ErrorBanner } from '@/components/ui/ErrorMessage';
import { fmtDuration } from '@/lib/format';
import { cn } from '@/lib/utils';
import type { SpeakerAnalytics as SpeakerAnalyticsType, SpeakerMetric, Sentiment } from '@/types';

const CHART_COLORS = [
  '#3B82F6', '#22C55E', '#14B8A6', '#F59E0B',
  '#EF4444', '#A78BFA', '#F472B6', '#38BDF8',
  '#FB923C', '#94A3B8',
];

const SENTIMENT_COLORS: Record<string, string> = {
  positive: '#22C55E',
  negative: '#EF4444',
  neutral:  '#94A3B8',
  mixed:    '#F59E0B',
};

const stagger = {
  hidden: {},
  show: { transition: { staggerChildren: 0.08 } },
};
const fadeUp = {
  hidden: { opacity: 0, y: 16 },
  show: { opacity: 1, y: 0 },
};

function SentimentBadge({ sentiment }: { sentiment: Sentiment | null }) {
  if (!sentiment) return <span className="text-[var(--text-muted)]">—</span>;
  const color = SENTIMENT_COLORS[sentiment] ?? '#94A3B8';
  return (
    <span
      className="inline-flex items-center gap-1 text-[11px] font-medium px-2 py-0.5 rounded-full"
      style={{ background: `${color}15`, color }}
    >
      <span className="w-1.5 h-1.5 rounded-full" style={{ background: color }} />
      {sentiment}
    </span>
  );
}

export default function Speakers() {
  const [data, setData] = useState<SpeakerAnalyticsType | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const res = await api.speakerAnalytics();
      setData(res);
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  if (loading) {
    return (
      <div className="p-8 max-w-7xl mx-auto">
        <div className="mb-8">
          <div className="h-8 w-48 bg-[var(--border)] rounded mb-2 animate-pulse" />
          <div className="h-4 w-72 bg-[var(--border)] rounded animate-pulse" />
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 mb-8">
          {[1, 2, 3, 4].map((i) => <SkeletonCard key={i} />)}
        </div>
        <Loading />
      </div>
    );
  }

  if (!data || data.total_speakers === 0) {
    return (
      <div className="p-8">
        <ErrorBanner message={error} />
        <EmptyState
          icon={<UsersRound />}
          title="No speaker data"
          subtitle="Speaker analytics will appear once meetings with transcripts are processed."
        />
      </div>
    );
  }

  // Chart data
  const barData = data.top_speakers.map((s) => ({
    name: s.name.length > 14 ? s.name.slice(0, 14) + '...' : s.name,
    seconds: s.total_speaking_seconds,
  }));

  const pieData = data.distribution.map((d) => ({
    name: d.name,
    value: d.seconds,
  }));

  // Most active speaker
  const mostActive = data.top_speakers[0];
  // Top sentiment (first speaker with positive)
  const topSentimentSpeaker = data.speakers.find((s) => s.avg_sentiment === 'positive');

  return (
    <div className="p-8 max-w-7xl mx-auto">
      <ErrorBanner message={error} />

      {/* Header */}
      <motion.div initial={{ opacity: 0, y: -12 }} animate={{ opacity: 1, y: 0 }} className="mb-8">
        <div className="flex items-center gap-3 mb-1">
          <div className="p-2.5 rounded-2xl bg-accent/15">
            <UsersRound size={22} className="text-accent" />
          </div>
          <div>
            <h1 className="text-2xl font-bold text-[var(--text-primary)]">Speaker Analytics</h1>
            <p className="text-sm text-[var(--text-muted)]">
              {data.total_speakers} unique speakers across all meetings
            </p>
          </div>
        </div>
      </motion.div>

      {/* KPI Cards */}
      <motion.div
        variants={stagger}
        initial="hidden"
        animate="show"
        className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 mb-8"
      >
        <motion.div variants={fadeUp}>
          <StatCard
            title="Total Speakers"
            value={data.total_speakers}
            icon={<UsersRound size={20} />}
            gradient="bg-gradient-to-br from-blue-500 to-blue-700"
          />
        </motion.div>
        <motion.div variants={fadeUp}>
          <StatCard
            title="Total Speaking Time"
            value={fmtDuration(data.total_speaking_seconds)}
            icon={<Clock size={20} />}
            gradient="bg-gradient-to-br from-violet-500 to-purple-700"
          />
        </motion.div>
        <motion.div variants={fadeUp}>
          <StatCard
            title="Most Active"
            value={mostActive ? mostActive.name : '—'}
            icon={<Award size={20} />}
            trend={mostActive ? fmtDuration(mostActive.total_speaking_seconds) : undefined}
            gradient="bg-gradient-to-br from-teal-500 to-emerald-700"
          />
        </motion.div>
        <motion.div variants={fadeUp}>
          <StatCard
            title="Top Sentiment"
            value={topSentimentSpeaker ? topSentimentSpeaker.name : '—'}
            icon={<TrendingUp size={20} />}
            trend={topSentimentSpeaker?.avg_sentiment ?? undefined}
            gradient="bg-gradient-to-br from-amber-500 to-orange-700"
          />
        </motion.div>
      </motion.div>

      {/* Charts */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6 mb-6">
        {/* Speaking Time Leaderboard */}
        <Card>
          <div className="flex items-center gap-2 mb-5">
            <Mic size={18} className="text-primary" />
            <h2 className="text-base font-semibold text-[var(--text-primary)]">Speaking Time</h2>
          </div>
          <div className="h-72">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={barData} layout="vertical" margin={{ left: 20 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" horizontal={false} />
                <XAxis
                  type="number"
                  tick={{ fill: 'var(--text-muted)', fontSize: 11 }}
                  axisLine={{ stroke: 'var(--border)' }}
                  tickFormatter={(v: number) => fmtDuration(v)}
                />
                <YAxis
                  type="category"
                  dataKey="name"
                  tick={{ fill: 'var(--text-muted)', fontSize: 11 }}
                  axisLine={{ stroke: 'var(--border)' }}
                  width={90}
                />
                <Tooltip
                  contentStyle={{
                    background: 'var(--surface)',
                    border: '1px solid var(--border)',
                    borderRadius: 12,
                    fontSize: 12,
                  }}
                  formatter={(value: any) => [fmtDuration(Number(value)), 'Speaking Time']}
                />
                <Bar dataKey="seconds" radius={[0, 4, 4, 0]}>
                  {barData.map((_, i) => (
                    <Cell key={i} fill={CHART_COLORS[i % CHART_COLORS.length]} />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>

        {/* Participation Donut */}
        <Card>
          <h2 className="text-base font-semibold text-[var(--text-primary)] mb-5">Participation Distribution</h2>
          <div className="h-72 flex items-center justify-center">
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Pie
                  data={pieData}
                  cx="50%"
                  cy="50%"
                  innerRadius={60}
                  outerRadius={95}
                  paddingAngle={3}
                  dataKey="value"
                >
                  {pieData.map((_, i) => (
                    <Cell key={i} fill={CHART_COLORS[i % CHART_COLORS.length]} />
                  ))}
                </Pie>
                <Tooltip
                  contentStyle={{
                    background: 'var(--surface)',
                    border: '1px solid var(--border)',
                    borderRadius: 12,
                    fontSize: 12,
                  }}
                  formatter={(value: any) => [fmtDuration(Number(value)), 'Time']}
                />
                <Legend wrapperStyle={{ fontSize: 11 }} />
              </PieChart>
            </ResponsiveContainer>
          </div>
        </Card>
      </div>

      {/* Speaker Table */}
      <Card className="!p-0 overflow-hidden">
        <div className="px-6 py-4 border-b border-[var(--border)]">
          <h2 className="text-base font-semibold text-[var(--text-primary)]">All Speakers</h2>
        </div>
        <div className="overflow-x-auto">
          {/* Table header */}
          <div className="grid grid-cols-[1fr_100px_120px_100px_1fr] gap-3 px-6 py-3 border-b border-[var(--border)] text-[11px] font-semibold uppercase tracking-wider text-[var(--text-muted)] min-w-[640px]">
            <span>Name</span>
            <span>Appearances</span>
            <span>Speaking Time</span>
            <span>Sentiment</span>
            <span>Meetings</span>
          </div>

          <div className="divide-y divide-[var(--border-subtle)] min-w-[640px]">
            {data.speakers.map((speaker: SpeakerMetric, i: number) => (
              <motion.div
                key={speaker.name}
                initial={{ opacity: 0, y: 4 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ delay: Math.min(i * 0.02, 0.3) }}
                className="grid grid-cols-[1fr_100px_120px_100px_1fr] gap-3 px-6 py-3 items-center hover:bg-[var(--surface-hover)] transition-colors"
              >
                {/* Name */}
                <div className="flex items-center gap-2.5 min-w-0">
                  <span
                    className="w-7 h-7 rounded-full flex items-center justify-center text-xs font-bold shrink-0"
                    style={{
                      background: `${CHART_COLORS[i % CHART_COLORS.length]}20`,
                      color: CHART_COLORS[i % CHART_COLORS.length],
                    }}
                  >
                    {speaker.name.charAt(0).toUpperCase()}
                  </span>
                  <span className="text-sm text-[var(--text-primary)] truncate font-medium">
                    {speaker.name}
                  </span>
                </div>

                {/* Appearances */}
                <span className="text-sm text-[var(--text-secondary)] font-mono">
                  {speaker.appearances}
                </span>

                {/* Speaking Time */}
                <span className="text-sm text-[var(--text-secondary)] font-mono">
                  {fmtDuration(speaker.total_speaking_seconds)}
                </span>

                {/* Sentiment */}
                <SentimentBadge sentiment={speaker.avg_sentiment} />

                {/* Meetings */}
                <div className="flex items-center gap-1 flex-wrap">
                  {speaker.meetings.slice(0, 2).map((m) => (
                    <span
                      key={m}
                      className="text-[10px] px-1.5 py-0.5 rounded bg-[var(--bg-secondary)] text-[var(--text-muted)] truncate max-w-[100px]"
                    >
                      {m}
                    </span>
                  ))}
                  {speaker.meetings.length > 2 && (
                    <span className="text-[10px] text-[var(--text-muted)]">
                      +{speaker.meetings.length - 2}
                    </span>
                  )}
                </div>
              </motion.div>
            ))}
          </div>
        </div>
      </Card>
    </div>
  );
}
