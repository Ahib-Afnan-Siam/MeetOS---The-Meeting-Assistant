import { useState, useEffect, useCallback } from 'react';
import { motion } from 'framer-motion';
import {
  BarChart3,
  Clock,
  Users,
  Timer,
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
  AreaChart,
  Area,
  PieChart,
  Pie,
  Cell,
  Legend,
} from 'recharts';
import { api } from '@/lib/api';
import { Card, StatCard } from '@/components/ui/Card';
import { Loading, SkeletonCard } from '@/components/ui/Loading';
import { ErrorBanner } from '@/components/ui/ErrorMessage';
import { EmptyState } from '@/components/ui/EmptyState';
import { cn } from '@/lib/utils';
import type { AnalyticsOverview, SentimentTrend } from '@/types';

// ── Theme-aware chart colors ───────────────────────────────────
const CHART_COLORS = {
  primary: '#3B82F6',
  accent: '#14B8A6',
  success: '#22C55E',
  warning: '#F59E0B',
  danger: '#EF4444',
  info: '#38BDF8',
  muted: '#94A3B8',
};

const STATE_COLORS = [
  '#3B82F6', '#22C55E', '#EF4444', '#F59E0B',
  '#14B8A6', '#38BDF8', '#A78BFA', '#F472B6',
  '#FB923C', '#94A3B8',
];

const SENTIMENT_COLORS: Record<string, string> = {
  positive: '#22C55E',
  neutral: '#94A3B8',
  negative: '#EF4444',
  mixed: '#F59E0B',
};

const stagger = {
  hidden: {},
  show: { transition: { staggerChildren: 0.08 } },
};
const fadeUp = {
  hidden: { opacity: 0, y: 16 },
  show: { opacity: 1, y: 0 },
};

export default function Analytics() {
  const [overview, setOverview] = useState<AnalyticsOverview | null>(null);
  const [sentimentTrend, setSentimentTrend] = useState<SentimentTrend[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [o, s] = await Promise.allSettled([
        api.analyticsOverview(),
        api.sentimentTrend(),
      ]);
      if (o.status === 'fulfilled') setOverview(o.value);
      if (s.status === 'fulfilled') setSentimentTrend(s.value.trend);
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

  if (!overview) {
    return (
      <div className="p-8">
        <ErrorBanner message={error} />
        <EmptyState icon={<BarChart3 />} title="No analytics data" subtitle="Analytics will appear once meetings are processed." />
      </div>
    );
  }

  // Prepare chart data
  const stateData = Object.entries(overview.meetings_by_state).map(([name, value]) => ({
    name,
    value,
  }));

  const participantData = overview.top_participants.slice(0, 8).map((p) => ({
    name: p.name.length > 15 ? p.name.slice(0, 15) + '...' : p.name,
    appearances: p.appearances,
  }));

  return (
    <div className="p-8 max-w-7xl mx-auto">
      <ErrorBanner message={error} />

      {/* Header */}
      <motion.div initial={{ opacity: 0, y: -12 }} animate={{ opacity: 1, y: 0 }} className="mb-8">
        <div className="flex items-center gap-3 mb-1">
          <div className="p-2.5 rounded-2xl bg-primary-dim">
            <BarChart3 size={22} className="text-primary" />
          </div>
          <div>
            <h1 className="text-2xl font-bold text-[var(--text-primary)]">Analytics</h1>
            <p className="text-sm text-[var(--text-muted)]">Last 6 months overview</p>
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
            title="Total Meetings"
            value={overview.total_meetings}
            icon={<BarChart3 size={20} />}
            trend={`${overview.completed} completed`}
            gradient="bg-gradient-to-br from-blue-500 to-blue-700"
          />
        </motion.div>
        <motion.div variants={fadeUp}>
          <StatCard
            title="Hours Recorded"
            value={overview.total_hours.toFixed(1)}
            icon={<Clock size={20} />}
            gradient="bg-gradient-to-br from-violet-500 to-purple-700"
          />
        </motion.div>
        <motion.div variants={fadeUp}>
          <StatCard
            title="Avg Duration"
            value={`${overview.avg_duration_minutes.toFixed(0)}m`}
            icon={<Timer size={20} />}
            gradient="bg-gradient-to-br from-teal-500 to-emerald-700"
          />
        </motion.div>
        <motion.div variants={fadeUp}>
          <StatCard
            title="Avg Participants"
            value={overview.avg_participants.toFixed(1)}
            icon={<Users size={20} />}
            gradient="bg-gradient-to-br from-amber-500 to-orange-700"
          />
        </motion.div>
      </motion.div>

      {/* Charts Grid */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6 mb-6">
        {/* Meeting Volume */}
        <Card>
          <div className="flex items-center gap-2 mb-5">
            <TrendingUp size={18} className="text-primary" />
            <h2 className="text-base font-semibold text-[var(--text-primary)]">Meeting Volume</h2>
          </div>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={overview.monthly_trend}>
                <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" />
                <XAxis
                  dataKey="month"
                  tick={{ fill: 'var(--text-muted)', fontSize: 11 }}
                  axisLine={{ stroke: 'var(--border)' }}
                />
                <YAxis
                  yAxisId="left"
                  tick={{ fill: 'var(--text-muted)', fontSize: 11 }}
                  axisLine={{ stroke: 'var(--border)' }}
                />
                <YAxis
                  yAxisId="right"
                  orientation="right"
                  tick={{ fill: 'var(--text-muted)', fontSize: 11 }}
                  axisLine={{ stroke: 'var(--border)' }}
                />
                <Tooltip
                  contentStyle={{
                    background: 'var(--surface)',
                    border: '1px solid var(--border)',
                    borderRadius: 12,
                    fontSize: 12,
                  }}
                />
                <Bar yAxisId="left" dataKey="count" fill={CHART_COLORS.primary} radius={[4, 4, 0, 0]} name="Meetings" />
                <Bar yAxisId="right" dataKey="hours" fill={CHART_COLORS.accent} radius={[4, 4, 0, 0]} name="Hours" />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>

        {/* Sentiment Trends */}
        <Card>
          <div className="flex items-center gap-2 mb-5">
            <TrendingUp size={18} className="text-accent" />
            <h2 className="text-base font-semibold text-[var(--text-primary)]">Sentiment Trends</h2>
          </div>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={sentimentTrend}>
                <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" />
                <XAxis
                  dataKey="month"
                  tick={{ fill: 'var(--text-muted)', fontSize: 11 }}
                  axisLine={{ stroke: 'var(--border)' }}
                />
                <YAxis
                  tick={{ fill: 'var(--text-muted)', fontSize: 11 }}
                  axisLine={{ stroke: 'var(--border)' }}
                />
                <Tooltip
                  contentStyle={{
                    background: 'var(--surface)',
                    border: '1px solid var(--border)',
                    borderRadius: 12,
                    fontSize: 12,
                  }}
                />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                <Area type="monotone" dataKey="positive" stackId="1" stroke={SENTIMENT_COLORS.positive} fill={SENTIMENT_COLORS.positive} fillOpacity={0.6} />
                <Area type="monotone" dataKey="neutral" stackId="1" stroke={SENTIMENT_COLORS.neutral} fill={SENTIMENT_COLORS.neutral} fillOpacity={0.6} />
                <Area type="monotone" dataKey="negative" stackId="1" stroke={SENTIMENT_COLORS.negative} fill={SENTIMENT_COLORS.negative} fillOpacity={0.6} />
                <Area type="monotone" dataKey="mixed" stackId="1" stroke={SENTIMENT_COLORS.mixed} fill={SENTIMENT_COLORS.mixed} fillOpacity={0.6} />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </Card>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* State Distribution */}
        <Card>
          <h2 className="text-base font-semibold text-[var(--text-primary)] mb-5">Meeting States</h2>
          {stateData.length === 0 ? (
            <p className="text-sm text-[var(--text-muted)]">No data</p>
          ) : (
            <div className="h-64 flex items-center justify-center">
              <ResponsiveContainer width="100%" height="100%">
                <PieChart>
                  <Pie
                    data={stateData}
                    cx="50%"
                    cy="50%"
                    innerRadius={60}
                    outerRadius={90}
                    paddingAngle={3}
                    dataKey="value"
                  >
                    {stateData.map((_, i) => (
                      <Cell key={i} fill={STATE_COLORS[i % STATE_COLORS.length]} />
                    ))}
                  </Pie>
                  <Tooltip
                    contentStyle={{
                      background: 'var(--surface)',
                      border: '1px solid var(--border)',
                      borderRadius: 12,
                      fontSize: 12,
                    }}
                  />
                  <Legend wrapperStyle={{ fontSize: 11 }} />
                </PieChart>
              </ResponsiveContainer>
            </div>
          )}
        </Card>

        {/* Top Participants */}
        <Card>
          <h2 className="text-base font-semibold text-[var(--text-primary)] mb-5">Top Participants</h2>
          {participantData.length === 0 ? (
            <p className="text-sm text-[var(--text-muted)]">No participant data</p>
          ) : (
            <div className="space-y-3">
              {participantData.map((p, i) => {
                const maxVal = Math.max(...participantData.map((d) => d.appearances));
                const pct = maxVal > 0 ? (p.appearances / maxVal) * 100 : 0;
                return (
                  <div key={i} className="flex items-center gap-3">
                    <span className="w-7 h-7 rounded-full flex items-center justify-center text-xs font-bold shrink-0"
                      style={{ background: `${STATE_COLORS[i % STATE_COLORS.length]}20`, color: STATE_COLORS[i % STATE_COLORS.length] }}>
                      {i + 1}
                    </span>
                    <div className="flex-1 min-w-0">
                      <div className="flex items-center justify-between mb-1">
                        <span className="text-sm text-[var(--text-primary)] truncate">{p.name}</span>
                        <span className="text-xs font-mono text-[var(--text-muted)]">{p.appearances}</span>
                      </div>
                      <div className="h-1.5 rounded-full bg-[var(--border)] overflow-hidden">
                        <div
                          className="h-full rounded-full transition-all"
                          style={{ width: `${pct}%`, background: STATE_COLORS[i % STATE_COLORS.length] }}
                        />
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </Card>
      </div>
    </div>
  );
}
