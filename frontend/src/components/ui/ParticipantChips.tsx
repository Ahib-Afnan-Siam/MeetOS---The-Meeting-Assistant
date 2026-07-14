import { User } from 'lucide-react';
import { cn } from '@/lib/utils';

interface ParticipantChipsProps {
  names: string[];
  max?: number;
  className?: string;
}

export function ParticipantChips({ names = [], max = 4, className }: ParticipantChipsProps) {
  const visible = names.slice(0, max);
  const extra = names.length - max;

  return (
    <div className={cn('flex flex-wrap gap-1.5', className)}>
      {visible.map((name, i) => (
        <span
          key={i}
          className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full text-[11px] bg-[var(--surface-hover)] border border-[var(--border)] text-[var(--text-secondary)]"
        >
          <User size={10} className="shrink-0" />
          {name}
        </span>
      ))}
      {extra > 0 && (
        <span className="inline-flex items-center px-2.5 py-1 rounded-full text-[11px] bg-[var(--surface-hover)] border border-[var(--border)] text-[var(--text-muted)]">
          +{extra}
        </span>
      )}
    </div>
  );
}
