import { useState, useEffect, useCallback } from 'react';
import { motion } from 'framer-motion';
import {
  Target,
  CheckCircle2,
  ListChecks,
  CalendarDays,
  Users,
  TrendingUp,
  Zap,
  Shield,
  BarChart3,
} from 'lucide-react';
import {
  AreaChart,
  Area,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
  Legend,
} from 'recharts';
import { api } from '@/lib/api';
import { Card, StatCard } from '@/components/ui/Card';
import { Loading, SkeletonCard } from '@/components/ui/Loading';
import { EmptyState } from '@/components/ui/EmptyState';
import { ErrorBanner } from '@/components/ui/ErrorMessage';
import { cn } from '@/lib/utils';
import type { TeamProductivity as TeamProductivityType } from '@/types';

const CHART_COLORS = {
  primary: '#3B82F6',
  accent: '#14B8A6',
  success: '#22C55E',
  warning: '#F59E0B',
  danger: '#EF4444',
  muted: '#94A3B8',
};

const stagger = {
  hidden: {},
  show: { transition: { staggerChildren: 0.08 } },
};
const fadeUp = {
  hidden: { opacity: 0, y: 16 },
  show: { opacity: 1, y: 0 },
};

function EfficiencyGauge({ score }: { score: number }) {
  const pct = Math.min(100, Math.max(0, score));
  const color = pct >= 70 ? CHART_COLORS.success : pct >= 40 ? CHART_COLORS.warning : CHART_COLORS.danger;
  const label = pct >= 70 ? 'Excellent' : pct >= 50 ? 'Good' : pct >= 30 ? 'Fair' : 'Low';

  return (
    <Card className="text-center">
      <h3 className="text-sm font-semibold text-[var(--text-primary)] mb-4">Team Efficiency Score</h3>
      <div className="relative w-32 h-32 mx-auto mb-3">
        <svg viewBox="0 0 100 100" className="w-full h-full -rotate-90">
          {/* Background ring */}
          <circle cx="50" cy="50" r="42" fill="none" stroke="var(--border)" strokeWidth="8" />
          {/* Progress ring */}
          <circle
            cx="50"
            cy="50"
            r="42"
            fill="none"
            stroke={color}
            strokeWidth="8"
            strokeLinecap="round"
            strokeDasharray={`${(pct / 100) * 264} 264`}
          />
        </svg>
        <div className="absolute inset-0 flex items-center justify-center">
          <div>
            <div className="text-3xl font-bold" style={{ color }}>{pct.toFixed(0)}</div>
            <div className="text-[11px] text-[var(--text-muted)]">/ 100</div>
          </div>
        </div>
      </div>
      <div className="text-sm font-medium" style={{ color }}>{label}</div>
      <p className="text-[11px] text-[var(--text-muted)] mt-1">
        Composite of completion, actions, decisions & sentiment
      </p>
    </Card>
  );
}

export default function TeamProductivity() {
  const [data, setData] = useState<TeamProductivityType | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const res = await api.teamProductivity();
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

  if (!data) {
    return (
      <div className="p-8">
        <ErrorBanner message={error} />
        <EmptyState
          icon={<Target />}
          title="No productivity data"
          subtitle="Team productivity metrics will appear once meetings are processed."
        />
      </div>
    );
  }

  // Prepare chart data
  const weeklyData = data.weekly_trend.map((w) => ({
    week: w.week.replace(/^\d{4}-/, ''),
    meetings: w.meetings,
    completed: w.completed,
    hours: w.hours,
  }));

  const actionData = data.monthly_action_items.map((m) => ({
    month: m.month,
    pending: m.pending,
    done: m.done,
  }));

  return (
    <div className="p-8 max-w-7xl mx-auto">
      <ErrorBanner message={error} />

      {/* Header */}
      <motion.div initial={{ opacity: 0, y: -12 }} animate={{ opacity: 1, y: 0 }} className="mb-8">
        <div className="flex items-center gap-3 mb-1">
          <div className="p-2.5 rounded-2xl bg-primary/15">
            <Target size={22} className="text-primary" />
          </div>
          <div>
            <h1 className="text-2xl font-bold text-[var(--text-primary)]">Team Productivity</h1>
            <p className="text-sm text-[var(--text-muted)]">
              Meeting health and efficiency metrics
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
            title="Completion Rate"
            value={`${data.completion_rate}%`}
            icon={<CheckCircle2 size={20} />}
            trend={`${data.completed} / ${data.total_meetings}`}
            gradient="bg-gradient-to-br from-blue-500 to-blue-700"
          />
        </motion.div>
        <motion.div variants={fadeUp}>
          <StatCard
            title="Action Item Rate"
            value={`${data.action_completion_rate}%`}
            icon={<ListChecks size={20} />}
            trend={`${data.done_action_items} done / ${data.total_action_items} total`}
            gradient="bg-gradient-to-br from-violet-500 to-purple-700"
          />
        </motion.div>
        <motion.div variants={fadeUp}>
          <StatCard
            title="Meetings / Week"
            value={data.meetings_per_week}
            icon={<CalendarDays size={20} />}
            gradient="bg-gradient-to-br from-teal-500 to-emerald-700"
          />
        </motion.div>
        <motion.div variants={fadeUp}>
          <StatCard
            title="Avg Attendees"
            value={data.avg_attendees}
            icon={<Users size={20} />}
            gradient="bg-gradient-to-br from-amber-500 to-orange-700"
          />
        </motion.div>
      </motion.div>

      {/* Efficiency Gauge + Decision Health */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6 mb-6">
        {/* Efficiency Gauge */}
        <EfficiencyGauge score={data.efficiency_score} />

        {/* Decision Health */}
        <Card>
          <div className="flex items-center gap-2 mb-4">
            <Shield size={18} className="text-accent" />
            <h2 className="text-base font-semibold text-[var(--text-primary)]">Decision Health</h2>
          </div>
          <div className="space-y-4">
            <div>
              <div className="flex items-center justify-between mb-1">
                <span className="text-sm text-[var(--text-secondary)]">Decision Velocity</span>
                <span className="text-sm font-bold text-[var(--text-primary)]">{data.decision_velocity}%</span>
              </div>
              <div className="h-2 rounded-full bg-[var(--border)] overflow-hidden">
                <div
                  className="h-full rounded-full bg-accent transition-all"
                  style={{ width: `${data.decision_velocity}%` }}
                />
              </div>
              <p className="text-[11px] text-[var(--text-muted)] mt-1">
                Meetings that produce decisions
              </p>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div className="p-3 rounded-xl bg-[var(--bg-secondary)]">
                <div className="text-lg font-bold text-[var(--text-primary)]">{data.total_decisions}</div>
                <div className="text-[11px] text-[var(--text-muted)]">Total Decisions</div>
              </div>
              <div className="p-3 rounded-xl bg-[var(--bg-secondary)]">
                <div className="text-lg font-bold text-[var(--text-primary)]">{data.total_risks}</div>
                <div className="text-[11px] text-[var(--text-muted)]">Total Risks</div>
              </div>
            </div>
            <div>
              <div className="flex items-center justify-between mb-1">
                <span className="text-sm text-[var(--text-secondary)]">Sentiment Health</span>
                <span className="text-sm font-bold text-[var(--text-primary)]">{data.sentiment_health}%</span>
              </div>
              <div className="h-2 rounded-full bg-[var(--border)] overflow-hidden">
                <div
                  className="h-full rounded-full bg-success transition-all"
                  style={{ width: `${data.sentiment_health}%` }}
                />
              </div>
              <p className="text-[11px] text-[var(--text-muted)] mt-1">
                Positive sentiment ratio
              </p>
            </div>
          </div>
        </Card>

        {/* Summary Cards */}
        <Card>
          <div className="flex items-center gap-2 mb-4">
            <Zap size={18} className="text-warning" />
            <h2 className="text-base font-semibold text-[var(--text-primary)]">Quick Stats</h2>
          </div>
          <div className="space-y-3">
            {[
              { label: 'Total Meetings', value: data.total_meetings, color: 'text-primary' },
              { label: 'Completed', value: data.completed, color: 'text-success' },
              { label: 'Failed', value: data.failed, color: 'text-danger' },
              { label: 'Action Items', value: data.total_action_items, color: 'text-warning' },
              { label: 'Pending Actions', value: data.pending_action_items, color: 'text-warning' },
            ].map((stat) => (
              <div key={stat.label} className="flex items-center justify-between py-1.5 border-b border-[var(--border-subtle)] last:border-0">
                <span className="text-sm text-[var(--text-secondary)]">{stat.label}</span>
                <span className={cn('text-sm font-bold font-mono', stat.color)}>{stat.value}</span>
              </div>
            ))}
          </div>
        </Card>
      </div>

      {/* Charts */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Meeting Velocity */}
        <Card>
          <div className="flex items-center gap-2 mb-5">
            <TrendingUp size={18} className="text-primary" />
            <h2 className="text-base font-semibold text-[var(--text-primary)]">Meeting Velocity (12 Weeks)</h2>
          </div>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={weeklyData}>
                <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" />
                <XAxis
                  dataKey="week"
                  tick={{ fill: 'var(--text-muted)', fontSize: 10 }}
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
                <Area
                  type="monotone"
                  dataKey="meetings"
                  stroke={CHART_COLORS.primary}
                  fill={CHART_COLORS.primary}
                  fillOpacity={0.15}
                  name="Meetings"
                />
                <Area
                  type="monotone"
                  dataKey="completed"
                  stroke={CHART_COLORS.success}
                  fill={CHART_COLORS.success}
                  fillOpacity={0.15}
                  name="Completed"
                />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </Card>

        {/* Action Item Funnel */}
        <Card>
          <div className="flex items-center gap-2 mb-5">
            <BarChart3 size={18} className="text-accent" />
            <h2 className="text-base font-semibold text-[var(--text-primary)]">Action Items by Month</h2>
          </div>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={actionData}>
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
                <Bar
                  dataKey="pending"
                  fill={CHART_COLORS.warning}
                  radius={[4, 4, 0, 0]}
                  name="Pending"
                />
                <Bar
                  dataKey="done"
                  fill={CHART_COLORS.success}
                  radius={[4, 4, 0, 0]}
                  name="Done"
                />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>
      </div>
    </div>
  );
}
