import { useState, useEffect, useCallback } from 'react';
import { useNavigate } from 'react-router-dom';
import { motion } from 'framer-motion';
import {
  Sparkles,
  AlertTriangle,
  AlertCircle,
  TrendingUp,
  Layers,
  ShieldAlert,
  RefreshCw,
  ExternalLink,
  Brain,
  Info,
} from 'lucide-react';
import { api } from '@/lib/api';
import { Card } from '@/components/ui/Card';
import { Button } from '@/components/ui/Button';
import { Loading } from '@/components/ui/Loading';
import { EmptyState } from '@/components/ui/EmptyState';
import { ErrorBanner } from '@/components/ui/ErrorMessage';
import { cn } from '@/lib/utils';
import type { Insight, InsightsResponse, GeneratedInsight, InsightSeverity, InsightCategory } from '@/types';

// ── Category config ────────────────────────────────────────────
const CATEGORY_CONFIG: Record<InsightCategory, { icon: React.ReactNode; label: string; color: string }> = {
  overdue:  { icon: <AlertCircle size={16} />,  label: 'Overdue',     color: 'text-warning' },
  risk:     { icon: <ShieldAlert size={16} />,  label: 'Risk',        color: 'text-danger' },
  trend:    { icon: <TrendingUp size={16} />,   label: 'Trend',       color: 'text-primary' },
  pattern:  { icon: <Layers size={16} />,       label: 'Pattern',     color: 'text-accent' },
  blocker:  { icon: <AlertTriangle size={16} />, label: 'Blocker',    color: 'text-warning' },
};

const SEVERITY_STYLES: Record<InsightSeverity, { bg: string; border: string; dot: string }> = {
  critical: { bg: 'bg-danger/5',   border: 'border-danger/30',   dot: 'bg-danger' },
  warning:  { bg: 'bg-warning/5',  border: 'border-warning/30',  dot: 'bg-warning' },
  info:     { bg: 'bg-primary/5',  border: 'border-primary/30',  dot: 'bg-primary' },
};

const stagger = {
  hidden: {},
  show: { transition: { staggerChildren: 0.06 } },
};
const fadeUp = {
  hidden: { opacity: 0, y: 16 },
  show: { opacity: 1, y: 0 },
};

export default function Insights() {
  const navigate = useNavigate();
  const [data, setData] = useState<InsightsResponse | null>(null);
  const [generated, setGenerated] = useState<GeneratedInsight | null>(null);
  const [loading, setLoading] = useState(true);
  const [generating, setGenerating] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const res = await api.insights();
      setData(res);
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  const handleGenerate = async () => {
    setGenerating(true);
    try {
      const res = await api.generateInsight();
      setGenerated(res);
    } catch {
      // silent
    } finally {
      setGenerating(false);
    }
  };

  if (loading) return <div className="p-8"><Loading /></div>;

  const insights = data?.insights ?? [];
  const hasData = insights.length > 0;

  return (
    <div className="p-8 max-w-6xl mx-auto">
      <ErrorBanner message={error} />

      {/* Header */}
      <div className="flex items-center justify-between mb-6">
        <div className="flex items-center gap-3">
          <div className="p-2.5 rounded-2xl bg-accent/15">
            <Sparkles size={22} className="text-accent" />
          </div>
          <div>
            <h1 className="text-2xl font-bold text-[var(--text-primary)]">AI Insights</h1>
            <p className="text-sm text-[var(--text-muted)]">
              {data ? `${data.total_meetings_analyzed} meetings analyzed` : 'Intelligence from your meeting data'}
            </p>
          </div>
        </div>
        <Button
          variant="outline"
          size="sm"
          icon={<RefreshCw size={14} className={generating ? 'animate-spin' : ''} />}
          onClick={handleGenerate}
          disabled={generating}
        >
          {generating ? 'Generating...' : 'Generate AI Summary'}
        </Button>
      </div>

      {/* Summary bar */}
      {data?.summary && (
        <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }}>
          <Card className="mb-6 !py-4">
            <div className="flex items-start gap-3">
              <Brain size={18} className="text-accent shrink-0 mt-0.5" />
              <div>
                <p className="text-sm text-[var(--text-primary)]">{data.summary}</p>
                <p className="text-[11px] text-[var(--text-muted)] mt-1">
                  Generated {new Date(data.generated_at).toLocaleString()}
                </p>
              </div>
            </div>
          </Card>
        </motion.div>
      )}

      {/* LLM Generated summary */}
      {generated && (
        <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }}>
          <Card className="mb-6 border-accent/30">
            <div className="flex items-start gap-3">
              <Sparkles size={18} className="text-accent shrink-0 mt-0.5" />
              <div>
                <div className="flex items-center gap-2 mb-2">
                  <span className="text-xs font-semibold text-accent uppercase tracking-wide">AI-Generated Insight</span>
                  <span className="text-[10px] px-1.5 py-0.5 rounded-full bg-accent/10 text-accent font-medium">
                    {generated.source === 'llm' ? 'LLM' : 'Rule-based'}
                  </span>
                </div>
                <p className="text-sm text-[var(--text-primary)] whitespace-pre-line leading-relaxed">
                  {generated.generated_summary}
                </p>
                <p className="text-[11px] text-[var(--text-muted)] mt-2">
                  {generated.meetings_analyzed} meeting(s) analyzed
                </p>
              </div>
            </div>
          </Card>
        </motion.div>
      )}

      {/* Insight cards */}
      {!hasData ? (
        <EmptyState
          icon={<Sparkles />}
          title="No insights yet"
          subtitle="Not enough meeting data to generate insights. Run more meetings with summaries."
        />
      ) : (
        <motion.div
          variants={stagger}
          initial="hidden"
          animate="show"
          className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4"
        >
          {insights.map((insight, i) => {
            const catCfg = CATEGORY_CONFIG[insight.category] ?? CATEGORY_CONFIG.pattern;
            const sevStyle = SEVERITY_STYLES[insight.severity] ?? SEVERITY_STYLES.info;
            return (
              <motion.div key={i} variants={fadeUp}>
                <Card
                  hover
                  className={cn(
                    '!p-5 h-full flex flex-col',
                    sevStyle.bg,
                    `border ${sevStyle.border}`,
                  )}
                >
                  {/* Category + severity */}
                  <div className="flex items-center justify-between mb-3">
                    <div className={cn('flex items-center gap-1.5 text-xs font-semibold', catCfg.color)}>
                      {catCfg.icon}
                      <span>{catCfg.label}</span>
                    </div>
                    <span className="flex items-center gap-1.5 text-[10px] font-bold uppercase tracking-wider">
                      <span className={cn('w-2 h-2 rounded-full', sevStyle.dot)} />
                      <span className="text-[var(--text-muted)]">{insight.severity}</span>
                    </span>
                  </div>

                  {/* Title */}
                  <h3 className="text-sm font-semibold text-[var(--text-primary)] mb-2 leading-snug">
                    {insight.title}
                  </h3>

                  {/* Description */}
                  <p className="text-[13px] text-[var(--text-secondary)] leading-relaxed flex-1 mb-3">
                    {insight.description}
                  </p>

                  {/* Meeting refs */}
                  {insight.meeting_refs.length > 0 && (
                    <div className="flex items-center gap-1.5 flex-wrap pt-2 border-t border-[var(--border-subtle)]">
                      <Info size={11} className="text-[var(--text-muted)]" />
                      <span className="text-[10px] text-[var(--text-muted)]">
                        {insight.meeting_refs.length} meeting{insight.meeting_refs.length !== 1 ? 's' : ''}
                      </span>
                      {insight.meeting_refs.slice(0, 3).map((ref) => (
                        <button
                          key={ref}
                          onClick={() => navigate(`/meetings/${ref}`)}
                          className="inline-flex items-center gap-0.5 text-[10px] text-primary hover:underline"
                        >
                          <ExternalLink size={9} />
                          <span className="font-mono truncate max-w-[80px]">{ref.slice(-8)}</span>
                        </button>
                      ))}
                      {insight.meeting_refs.length > 3 && (
                        <span className="text-[10px] text-[var(--text-muted)]">
                          +{insight.meeting_refs.length - 3} more
                        </span>
                      )}
                    </div>
                  )}
                </Card>
              </motion.div>
            );
          })}
        </motion.div>
      )}
    </div>
  );
}
