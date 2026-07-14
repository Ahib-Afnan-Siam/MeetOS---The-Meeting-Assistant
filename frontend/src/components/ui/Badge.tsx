import { cn } from '@/lib/utils';
import type { SessionState, Sentiment } from '@/types';

// ── StateBadge ─────────────────────────────────────────────────
const STATE_STYLES: Record<string, { bg: string; text: string }> = {
  completed:     { bg: 'bg-success-dim', text: 'text-success' },
  active:        { bg: 'bg-primary-dim', text: 'text-primary' },
  joining:       { bg: 'bg-primary-dim', text: 'text-primary' },
  leaving:       { bg: 'bg-primary-dim', text: 'text-primary' },
  transcribing:  { bg: 'bg-primary-dim', text: 'text-primary' },
  summarizing:   { bg: 'bg-primary-dim', text: 'text-primary' },
  recording_done:{ bg: 'bg-info-dim', text: 'text-info' },
  pending:       { bg: 'bg-warning-dim', text: 'text-warning' },
  scheduled:     { bg: 'bg-warning-dim', text: 'text-warning' },
  failed:        { bg: 'bg-danger-dim', text: 'text-danger' },
  cancelled:     { bg: 'bg-[var(--text-muted)]/10', text: 'text-[var(--text-muted)]' },
};

const PULSE_STATES = new Set(['active', 'joining', 'transcribing', 'summarizing']);

interface StateBadgeProps {
  state: SessionState;
  className?: string;
}

export function StateBadge({ state, className }: StateBadgeProps) {
  const style = STATE_STYLES[state] || STATE_STYLES.pending;
  const isPulsing = PULSE_STATES.has(state);

  return (
    <span
      className={cn(
        'inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full',
        'text-[11px] font-semibold uppercase tracking-wide font-mono',
        style.bg,
        style.text,
        className
      )}
    >
      <span
        className={cn(
          'w-1.5 h-1.5 rounded-full shrink-0',
          style.text.replace('text-', 'bg-'),
          isPulsing && 'animate-pulse-dot'
        )}
      />
      {state}
    </span>
  );
}

// ── SentimentBadge ─────────────────────────────────────────────
const SENTIMENT_STYLES: Record<string, { bg: string; text: string }> = {
  positive: { bg: 'bg-success-dim', text: 'text-success' },
  negative: { bg: 'bg-danger-dim', text: 'text-danger' },
  neutral:  { bg: 'bg-[var(--text-muted)]/10', text: 'text-[var(--text-muted)]' },
  mixed:    { bg: 'bg-warning-dim', text: 'text-warning' },
};

interface SentimentBadgeProps {
  sentiment: Sentiment | null;
  className?: string;
}

export function SentimentBadge({ sentiment, className }: SentimentBadgeProps) {
  if (!sentiment) return null;
  const style = SENTIMENT_STYLES[sentiment] || SENTIMENT_STYLES.neutral;

  return (
    <span
      className={cn(
        'inline-flex items-center px-3 py-1 rounded-lg text-xs font-semibold capitalize',
        style.bg,
        style.text,
        className
      )}
    >
      {sentiment}
    </span>
  );
}
