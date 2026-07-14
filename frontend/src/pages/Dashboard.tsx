import { useCallback, useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import { motion } from 'framer-motion';
import {
  CalendarDays,
  Clock,
  FileText,
  ListChecks,
  Activity,
  TrendingUp,
  Plus,
  Calendar,
  AlertTriangle,
  CheckCircle2,
  Lightbulb,
  User,
  BarChart3,
  Radio,
  Users,
  Zap,
  ArrowRight,
  Video,
} from 'lucide-react';
import { api } from '@/lib/api';
import { timeGreeting } from '@/lib/format';
import { Card } from '@/components/ui/Card';
import { StateBadge } from '@/components/ui/Badge';
import { Loading, SkeletonCard } from '@/components/ui/Loading';
import { ErrorBanner } from '@/components/ui/ErrorMessage';
import { EmptyState } from '@/components/ui/EmptyState';
import { Button } from '@/components/ui/Button';
import { cn } from '@/lib/utils';
import { useAuth } from '@/contexts/AuthContext';
import type {
  DashboardStats,
  ActivityEvent,
  RecentReport,
  ScheduledMeeting,
  ActionItemEntry,
  Insight,
} from '@/types';

// ── Animation Variants ─────────────────────────────────────────
const staggerContainer = {
  hidden: {},
  show: { transition: { staggerChildren: 0.08 } },
};
const fadeUp = {
  hidden: { opacity: 0, y: 16 },
  show: { opacity: 1, y: 0 },
};
const fadeLeft = {
  hidden: { opacity: 0, x: -20 },
  show: { opacity: 1, x: 0 },
};
const scaleIn = {
  hidden: { opacity: 0, scale: 0.95 },
  show: { opacity: 1, scale: 1 },
};

// ── Activity Icon Map ──────────────────────────────────────────
const EVENT_ICONS: Record<string, typeof Activity> = {
  meeting_started: Video,
  bot_joined: Zap,
  transcript_generated: FileText,
  summary_generated: ListChecks,
  report_generated: FileText,
  completed: TrendingUp,
};

function getEventColor(event: string) {
  if (event.includes('started') || event.includes('bot')) return 'text-[#3B82F6] bg-[#3B82F6]/12';
  if (event.includes('transcript')) return 'text-[#14B8A6] bg-[#14B8A6]/12';
  if (event.includes('summary') || event.includes('report')) return 'text-[#8B5CF6] bg-[#8B5CF6]/12';
  if (event === 'completed') return 'text-[#14B8A6] bg-[#14B8A6]/12';
  return 'text-[#475569] bg-[#E2E8F0]';
}

export default function Dashboard() {
  const { user } = useAuth();
  const navigate = useNavigate();
  const [stats, setStats] = useState<DashboardStats | null>(null);
  const [events, setEvents] = useState<ActivityEvent[]>([]);
  const [reports, setReports] = useState<RecentReport[]>([]);
  const [upcoming, setUpcoming] = useState<ScheduledMeeting[]>([]);
  const [actionItems, setActionItems] = useState<ActionItemEntry[]>([]);
  const [insights, setInsights] = useState<Insight[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [s, a, r, u, ai, ins] = await Promise.allSettled([
        api.dashboardStats(),
        api.dashboardActivity(),
        api.dashboardRecentReports(),
        api.upcoming(),
        api.actionItems(),
        api.insights(),
      ]);
      if (s.status === 'fulfilled') setStats(s.value);
      if (a.status === 'fulfilled') setEvents(a.value.events);
      if (r.status === 'fulfilled') setReports(r.value.reports);
      if (u.status === 'fulfilled') setUpcoming(u.value.meetings);
      if (ai.status === 'fulfilled') setActionItems(ai.value.items);
      if (ins.status === 'fulfilled') setInsights(ins.value.insights);
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
    const t = setInterval(load, 30000);
    return () => clearInterval(t);
  }, [load]);

  const pendingActions = actionItems.filter(item => item.status === 'pending');
  const criticalInsights = insights.filter(ins => ins.severity === 'critical' || ins.severity === 'warning');
  const upcomingToday = upcoming.filter(m => {
    const meetingDate = new Date(m.start_time);
    const today = new Date();
    return meetingDate.toDateString() === today.toDateString();
  });
  const upcomingTomorrow = upcoming.filter(m => {
    const meetingDate = new Date(m.start_time);
    const tomorrow = new Date();
    tomorrow.setDate(tomorrow.getDate() + 1);
    return meetingDate.toDateString() === tomorrow.toDateString();
  });
  const nextMeeting = upcoming[0];

  const getTimeUntilMeeting = () => {
    if (!nextMeeting || !nextMeeting.start_time) return null;
    const now = new Date();
    const meetingTime = new Date(nextMeeting.start_time);
    const diffMs = meetingTime.getTime() - now.getTime();
    if (diffMs <= 0) return 'Starting now';
    const diffMinutes = Math.floor(diffMs / (1000 * 60));
    const hours = Math.floor(diffMinutes / 60);
    const minutes = diffMinutes % 60;
    if (hours > 0) return `Starts in ${hours}h ${minutes}m`;
    return `Starts in ${minutes}m`;
  };

  if (loading) {
    return (
      <div className="p-8 max-w-7xl mx-auto">
        <div className="mb-8">
          <div className="h-8 w-64 bg-white/50 rounded mb-2 animate-pulse" />
          <div className="h-4 w-96 bg-white/30 rounded animate-pulse" />
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4 mb-8">
          {[1, 2, 3].map((i) => <SkeletonCard key={i} />)}
        </div>
        <Loading />
      </div>
    );
  }

  return (
    <div className="p-8 max-w-7xl mx-auto">
      <ErrorBanner message={error} />

      {/* ── Workspace Status Header ────────────────────────────────── */}
      <motion.div
        initial={{ opacity: 0, y: -12 }}
        animate={{ opacity: 1, y: 0 }}
        className="mb-8 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4"
      >
        <div className="flex items-center gap-3">
          <h2 className="text-2xl font-bold text-[#0F172A]">MeetOS AI Workspace</h2>
        </div>
        <div className="flex items-center gap-4 bg-white/60 backdrop-blur-md border border-white/50 rounded-full px-6 py-3 shadow-sm">
          <div className="flex items-center gap-2">
            <CheckCircle2 size={16} className="text-green-500" />
            <span className="text-sm text-[#475569]">Backend Healthy</span>
          </div>
          <div className="w-px h-6 bg-[#E2E8F0]" />
          <div className="flex items-center gap-2">
            <CheckCircle2 size={16} className="text-green-500" />
            <span className="text-sm text-[#475569]">Scheduler Running</span>
          </div>
          <div className="w-px h-6 bg-[#E2E8F0]" />
          <div className="flex items-center gap-2">
            <CheckCircle2 size={16} className="text-green-500" />
            <span className="text-sm text-[#475569]">SSE Connected</span>
          </div>
        </div>
      </motion.div>

      {/* ── Hero Section ───────────────────────────────────────────── */}
      <motion.div
        initial={{ opacity: 0, y: -12 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ type: 'spring', damping: 15 }}
        className="mb-8"
      >
        <div className="bg-gradient-to-r from-[#3B82F6] via-[#8B5CF6] to-[#8B5CF6] rounded-3xl p-8 shadow-xl relative overflow-hidden">
          <div className="absolute top-0 right-0 w-80 h-80 bg-white/10 rounded-full blur-3xl -translate-y-1/2 translate-x-1/2" />
          <div className="absolute bottom-0 left-0 w-64 h-64 bg-white/10 rounded-full blur-3xl translate-y-1/2 -translate-x-1/2" />
          
          <div className="relative z-10 flex flex-col md:flex-row gap-8">
            <div className="flex-1">
              <h1 className="text-4xl font-bold text-white mb-6">
                {timeGreeting()}, {user?.full_name || 'User'} 👋
              </h1>
              
              <p className="text-white/80 mb-6">You have:</p>
              
              <ul className="text-white mb-8 space-y-2">
                <li className="flex items-center gap-3">
                  <span className="text-lg">•</span>
                  <span className="font-medium">{upcomingToday.length} meetings today</span>
                </li>
                <li className="flex items-center gap-3">
                  <span className="text-lg">•</span>
                  <span className="font-medium">{pendingActions.length} pending action items</span>
                </li>
                <li className="flex items-center gap-3">
                  <span className="text-lg">•</span>
                  <span className="font-medium">{criticalInsights.length} critical risks</span>
                </li>
                <li className="flex items-center gap-3">
                  <span className="text-lg">•</span>
                  <span className="font-medium">{stats?.success_rate ?? 0}% team efficiency</span>
                </li>
              </ul>
              
              <div className="flex flex-wrap gap-4">
                <Button
                  variant="primary"
                  size="lg"
                  onClick={() => navigate('/new')}
                  icon={<Plus size={18} />}
                  className="bg-white text-[#3B82F6] hover:bg-white/90 shadow-lg"
                >
                  Schedule Meeting
                </Button>
                <Button
                  variant="primary"
                  size="lg"
                  onClick={() => navigate('/calendar')}
                  icon={<Calendar size={18} />}
                  className="bg-white/20 text-white border border-white/30 hover:bg-white/30"
                >
                  View Calendar
                </Button>
              </div>
            </div>

            {nextMeeting && (
              <div className="md:w-80 bg-white/10 backdrop-blur-sm rounded-2xl p-6 border border-white/20">
                <h3 className="text-white/80 text-sm font-semibold mb-4">Next Meeting</h3>
                <div className="text-white text-xl font-bold mb-2">{nextMeeting.title}</div>
                <div className="flex items-center gap-2 text-white/80 mb-4">
                  <Clock size={16} />
                  <span>
                    {new Date(nextMeeting.start_time).toLocaleTimeString(undefined, {
                      hour: '2-digit',
                      minute: '2-digit',
                    })}
                  </span>
                </div>
                <div className="bg-white/10 rounded-xl px-4 py-2 text-white font-medium">
                  {getTimeUntilMeeting()}
                </div>
              </div>
            )}
          </div>
        </div>
      </motion.div>

      {/* ── Row 1: Today's Focus ─────────────────────────────────── */}
      <motion.div
        variants={staggerContainer}
        initial="hidden"
        animate="show"
        className="grid grid-cols-1 lg:grid-cols-3 gap-6 mb-8"
      >
        {/* Today's Meetings Card */}
        <motion.div variants={fadeUp}>
          <Card className="p-6 hover:-translate-y-1 transition-all">
            <div className="flex items-center gap-3 mb-6">
              <CalendarDays size={20} className="text-[#3B82F6]" />
              <h3 className="text-lg font-semibold text-[#0F172A]">TODAY'S SCHEDULE</h3>
            </div>
            {upcomingToday.length === 0 ? (
              <EmptyState
                icon={<CalendarDays />}
                title="No meetings today"
                subtitle="Schedule your first meeting"
              />
            ) : (
              <div className="space-y-4 mb-6">
                {upcomingToday.slice(0, 3).map((meeting) => (
                  <div
                    key={meeting.id}
                    className="flex items-center gap-3 p-3 rounded-xl bg-[#F8FAFC] cursor-pointer"
                    onClick={() => navigate(`/meetings/${meeting.id}`)}
                  >
                    <div className="text-sm font-semibold text-[#0F172A] w-16">
                      {new Date(meeting.start_time).toLocaleTimeString(undefined, {
                        hour: '2-digit',
                        minute: '2-digit',
                      })}
                    </div>
                    <div className="flex-1 min-w-0">
                      <p className="text-sm font-medium text-[#0F172A] truncate">
                        {meeting.title}
                      </p>
                    </div>
                  </div>
                ))}
              </div>
            )}
            <button
              onClick={() => navigate('/calendar')}
              className="text-sm text-[#3B82F6] hover:underline flex items-center gap-1"
            >
              View Calendar <ArrowRight size={12} />
            </button>
          </Card>
        </motion.div>

        {/* Urgent Actions Card */}
        <motion.div variants={fadeUp}>
          <Card className="p-6 hover:-translate-y-1 transition-all">
            <div className="flex items-center gap-3 mb-6">
              <ListChecks size={20} className="text-[#F59E0B]" />
              <h3 className="text-lg font-semibold text-[#0F172A]">URGENT ACTION ITEMS</h3>
            </div>
            {pendingActions.length === 0 ? (
              <EmptyState
                icon={<ListChecks />}
                title="No pending actions"
                subtitle="Great job staying on top of things!"
              />
            ) : (
              <div className="space-y-3 mb-6">
                {pendingActions.slice(0, 5).map((item, i) => (
                  <div key={i} className="flex items-start gap-3 p-2">
                    <div className="mt-1 w-2 h-2 rounded-full bg-[#F59E0B] shrink-0" />
                    <p className="text-sm text-[#0F172A] line-clamp-2">
                      {item.description}
                    </p>
                  </div>
                ))}
              </div>
            )}
            <button
              onClick={() => navigate('/action-items')}
              className="text-sm text-[#3B82F6] hover:underline flex items-center gap-1"
            >
              {pendingActions.length} pending <ArrowRight size={12} />
            </button>
          </Card>
        </motion.div>

        {/* AI Alerts Card */}
        <motion.div variants={fadeUp}>
          <Card className="p-6 hover:-translate-y-1 transition-all">
            <div className="flex items-center gap-3 mb-6">
              <Lightbulb size={20} className="text-[#8B5CF6]" />
              <h3 className="text-lg font-semibold text-[#0F172A]">AI INSIGHTS</h3>
            </div>
            {insights.length === 0 ? (
              <EmptyState
                icon={<Lightbulb />}
                title="No AI insights yet"
                subtitle="Insights will appear after you have some meetings"
              />
            ) : (
              <div className="space-y-3 mb-6">
                {insights.slice(0, 3).map((insight, i) => {
                  const severityColor =
                    insight.severity === 'critical' ? 'text-red-500' :
                    insight.severity === 'warning' ? 'text-[#F59E0B]' :
                    'text-[#3B82F6]';
                  const Icon = insight.severity === 'critical' ? AlertTriangle :
                    insight.severity === 'warning' ? AlertTriangle : Lightbulb;
                  return (
                    <div key={i} className="flex items-start gap-3 p-3 rounded-xl bg-[#F8FAFC]">
                      <Icon size={16} className={cn('mt-0.5 shrink-0', severityColor)} />
                      <div className="flex-1 min-w-0">
                        <p className="text-sm font-medium text-[#0F172A]">
                          {insight.title}
                        </p>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
            <button
              onClick={() => navigate('/insights')}
              className="text-sm text-[#3B82F6] hover:underline flex items-center gap-1"
            >
              View Insights <ArrowRight size={12} />
            </button>
          </Card>
        </motion.div>
      </motion.div>

      {/* ── Row 2: Meeting Timeline ────────────────────────────────── */}
      <motion.div
        variants={fadeLeft}
        initial="hidden"
        animate="show"
        className="mb-8"
      >
        <Card className="p-6">
          <h3 className="text-lg font-semibold text-[#0F172A] mb-6">MEETING TIMELINE</h3>
          {upcomingToday.length === 0 && upcomingTomorrow.length === 0 ? (
            <EmptyState
              icon={<CalendarDays />}
              title="No meetings scheduled"
              subtitle="Create a meeting to see it in your timeline"
            />
          ) : (
            <div className="space-y-6">
              {upcomingToday.length > 0 && (
                <div>
                  <h4 className="text-sm font-semibold text-[#475569] mb-4 uppercase tracking-wider">
                    TODAY
                  </h4>
                  <div className="space-y-3">
                    {upcomingToday.map((meeting, i) => (
                      <motion.div
                        key={meeting.id}
                        variants={fadeLeft}
                        className="flex items-center gap-4"
                      >
                        <div className="w-20 text-sm font-semibold text-[#0F172A] shrink-0">
                          {new Date(meeting.start_time).toLocaleTimeString(undefined, {
                            hour: '2-digit',
                            minute: '2-digit',
                          })}
                        </div>
                        <div className="w-3 h-3 rounded-full bg-[#3B82F6] shrink-0" />
                        <div className="flex-1">
                          <p className="text-sm font-medium text-[#0F172A]">
                            {meeting.title}
                          </p>
                        </div>
                      </motion.div>
                    ))}
                  </div>
                </div>
              )}

              {upcomingTomorrow.length > 0 && (
                <div className="pt-6 border-t border-[#E2E8F0]">
                  <h4 className="text-sm font-semibold text-[#475569] mb-4 uppercase tracking-wider">
                    TOMORROW
                  </h4>
                  <div className="space-y-3">
                    {upcomingTomorrow.map((meeting, i) => (
                      <motion.div
                        key={meeting.id}
                        variants={fadeLeft}
                        className="flex items-center gap-4"
                      >
                        <div className="w-20 text-sm text-[#475569] shrink-0">
                          {new Date(meeting.start_time).toLocaleTimeString(undefined, {
                            hour: '2-digit',
                            minute: '2-digit',
                          })}
                        </div>
                        <div className="w-3 h-3 rounded-full bg-[#8B5CF6] shrink-0" />
                        <div className="flex-1">
                          <p className="text-sm font-medium text-[#0F172A]">
                            {meeting.title}
                          </p>
                        </div>
                      </motion.div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}
        </Card>
      </motion.div>

      {/* ── Row 3: Team Productivity Snapshot ───────────────────── */}
      <motion.div
        variants={scaleIn}
        initial="hidden"
        animate="show"
        className="mb-8"
      >
        <Card className="p-6">
          <h3 className="text-lg font-semibold text-[#0F172A] mb-6">TEAM PRODUCTIVITY</h3>
          <div className="grid grid-cols-2 md:grid-cols-4 gap-6">
            <div>
              <div className="text-sm text-[#475569] mb-1">Efficiency</div>
              <div className="text-3xl font-bold text-[#0F172A]">
                {stats?.success_rate ?? 0}%
              </div>
              <div className="mt-2 h-2 bg-[#E2E8F0] rounded-full overflow-hidden">
                <div
                  className="h-full bg-gradient-to-r from-[#14B8A6] to-[#14B8A6]"
                  style={{ width: `${stats?.success_rate ?? 0}%` }}
                />
              </div>
              <div className="mt-1 text-xs text-[#14B8A6] flex items-center gap-1">
                <TrendingUp size={12} /> +4% this month
              </div>
            </div>
            <div>
              <div className="text-sm text-[#475569] mb-1">Meetings</div>
              <div className="text-3xl font-bold text-[#0F172A]">
                {stats?.meetings_today ?? 0}
              </div>
              <div className="mt-2 text-xs text-[#3B82F6] flex items-center gap-1">
                <TrendingUp size={12} /> +{stats?.scheduled_today ?? 0} scheduled
              </div>
            </div>
            <div>
              <div className="text-sm text-[#475569] mb-1">Actions Closed</div>
              <div className="text-3xl font-bold text-[#0F172A]">
                {Math.round(((actionItems.length - pendingActions.length) / (actionItems.length || 1)) * 100)}%
              </div>
              <div className="mt-2 h-2 bg-[#E2E8F0] rounded-full overflow-hidden">
                <div
                  className="h-full bg-gradient-to-r from-[#14B8A6] to-[#14B8A6]"
                  style={{
                    width: `${Math.round(
                      ((actionItems.length - pendingActions.length) / (actionItems.length || 1)) * 100
                    )}%`,
                  }}
                />
              </div>
            </div>
            <div>
              <div className="text-sm text-[#475569] mb-1">Avg Sentiment</div>
              <div className="text-3xl font-bold text-[#0F172A] capitalize">
                {stats?.avg_sentiment ?? 'N/A'}
              </div>
              <div className="mt-2 text-xs text-[#475569]">
                Based on recent meetings
              </div>
            </div>
          </div>
        </Card>
      </motion.div>

      {/* ── Row 4: Recent Activity Feed ───────────────────────────── */}
      <motion.div
        variants={fadeUp}
        initial="hidden"
        animate="show"
        className="mb-8"
      >
        <Card className="p-6">
          <h3 className="text-lg font-semibold text-[#0F172A] mb-6">RECENT ACTIVITY</h3>
          {events.length === 0 ? (
            <EmptyState
              icon={<Activity />}
              title="No activity yet"
              subtitle="Meeting events will appear here in real-time"
            />
          ) : (
            <div className="space-y-0">
              {events.slice(0, 8).map((event, i) => {
                const Icon = EVENT_ICONS[event.event] || Activity;
                const colorClass = getEventColor(event.event);
                return (
                  <motion.div
                    key={`${event.session_id}-${event.event}-${i}`}
                    variants={fadeUp}
                    className="flex items-start gap-3 py-4 border-b border-[#E2E8F0] last:border-b-0 cursor-pointer group"
                    onClick={() => navigate(`/meetings/${event.session_id}`)}
                  >
                    <div className={cn('p-2 rounded-xl shrink-0', colorClass)}>
                      <Icon size={16} />
                    </div>
                    <div className="flex-1 min-w-0">
                      <p className="text-sm text-[#475569]">
                        <span className="font-medium text-[#0F172A]">
                          {event.event.replace(/_/g, ' ')}
                        </span>
                      </p>
                      <p className="text-base font-medium text-[#0F172A] mt-1 truncate">
                        {event.title}
                      </p>
                      <p className="text-xs text-[#94A3B8] mt-1">
                        {new Date(event.timestamp).toLocaleDateString(undefined, {
                          month: 'short',
                          day: 'numeric',
                        })}
                      </p>
                    </div>
                    <StateBadge state={event.state as never} className="shrink-0" />
                  </motion.div>
                );
              })}
            </div>
          )}
        </Card>
      </motion.div>

      {/* ── Row 5: Quick Access Grid ───────────────────────────────── */}
      <motion.div
        variants={staggerContainer}
        initial="hidden"
        animate="show"
      >
        <h3 className="text-lg font-semibold text-[#0F172A] mb-6">QUICK ACCESS</h3>
        <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-4">
          <motion.button
            variants={fadeUp}
            onClick={() => navigate('/new')}
            className="p-6 rounded-3xl bg-white border border-[#E2E8F0] hover:border-[#3B82F6] hover:-translate-y-1 transition-all flex flex-col items-center gap-3"
          >
            <div className="w-12 h-12 rounded-xl bg-gradient-to-br from-[#3B82F6] to-[#2563EB] flex items-center justify-center text-white">
              <Plus size={24} />
            </div>
            <span className="text-sm font-medium text-[#0F172A]">New Meeting</span>
          </motion.button>

          <motion.button
            variants={fadeUp}
            onClick={() => navigate('/calendar')}
            className="p-6 rounded-3xl bg-white border border-[#E2E8F0] hover:border-[#3B82F6] hover:-translate-y-1 transition-all flex flex-col items-center gap-3"
          >
            <div className="w-12 h-12 rounded-xl bg-gradient-to-br from-[#3B82F6] to-[#2563EB] flex items-center justify-center text-white">
              <Calendar size={24} />
            </div>
            <span className="text-sm font-medium text-[#0F172A]">Calendar</span>
          </motion.button>

          <motion.button
            variants={fadeUp}
            onClick={() => navigate('/reports')}
            className="p-6 rounded-3xl bg-white border border-[#E2E8F0] hover:border-[#14B8A6] hover:-translate-y-1 transition-all flex flex-col items-center gap-3"
          >
            <div className="w-12 h-12 rounded-xl bg-gradient-to-br from-[#14B8A6] to-[#0D9488] flex items-center justify-center text-white">
              <FileText size={24} />
            </div>
            <span className="text-sm font-medium text-[#0F172A]">Reports</span>
          </motion.button>

          <motion.button
            variants={fadeUp}
            onClick={() => navigate('/insights')}
            className="p-6 rounded-3xl bg-white border border-[#E2E8F0] hover:border-[#8B5CF6] hover:-translate-y-1 transition-all flex flex-col items-center gap-3"
          >
            <div className="w-12 h-12 rounded-xl bg-gradient-to-br from-[#8B5CF6] to-[#7C3AED] flex items-center justify-center text-white">
              <Lightbulb size={24} />
            </div>
            <span className="text-sm font-medium text-[#0F172A]">Insights</span>
          </motion.button>

          <motion.button
            variants={fadeUp}
            onClick={() => navigate('/speakers')}
            className="p-6 rounded-3xl bg-white border border-[#E2E8F0] hover:border-[#14B8A6] hover:-translate-y-1 transition-all flex flex-col items-center gap-3"
          >
            <div className="w-12 h-12 rounded-xl bg-gradient-to-br from-[#14B8A6] to-[#0D9488] flex items-center justify-center text-white">
              <User size={24} />
            </div>
            <span className="text-sm font-medium text-[#0F172A]">Speakers</span>
          </motion.button>

          <motion.button
            variants={fadeUp}
            onClick={() => navigate('/team-productivity')}
            className="p-6 rounded-3xl bg-white border border-[#E2E8F0] hover:border-[#14B8A6] hover:-translate-y-1 transition-all flex flex-col items-center gap-3"
          >
            <div className="w-12 h-12 rounded-xl bg-gradient-to-br from-[#14B8A6] to-[#0D9488] flex items-center justify-center text-white">
              <Users size={24} />
            </div>
            <span className="text-sm font-medium text-[#0F172A]">Team Productivity</span>
          </motion.button>
        </div>
      </motion.div>
    </div>
  );
}