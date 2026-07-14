import { useState, useEffect, useCallback, useMemo } from 'react';
import { useNavigate } from 'react-router-dom';
import { motion } from 'framer-motion';
import {
  ListChecks,
  CheckCircle2,
  Circle,
  CalendarDays,
  User,
  ExternalLink,
} from 'lucide-react';
import { api } from '@/lib/api';
import { fmtDate } from '@/lib/format';
import { cn } from '@/lib/utils';
import { Card } from '@/components/ui/Card';
import { Button } from '@/components/ui/Button';
import { Loading } from '@/components/ui/Loading';
import { EmptyState } from '@/components/ui/EmptyState';
import { ErrorBanner } from '@/components/ui/ErrorMessage';
import type { ActionItemEntry } from '@/types';

type Filter = 'all' | 'pending' | 'done';

const FILTERS: { key: Filter; label: string }[] = [
  { key: 'all', label: 'All' },
  { key: 'pending', label: 'Pending' },
  { key: 'done', label: 'Done' },
];

export default function ActionItems() {
  const navigate = useNavigate();
  const [items, setItems] = useState<ActionItemEntry[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [filter, setFilter] = useState<Filter>('all');
  const [totals, setTotals] = useState({ total: 0, pending: 0, done: 0 });

  const load = useCallback(async () => {
    try {
      const data = await api.actionItems();
      setItems(data.items);
      setTotals({ total: data.total, pending: data.pending, done: data.done });
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  const toggleStatus = async (item: ActionItemEntry) => {
    const newStatus = item.status === 'pending' ? 'done' : 'pending';
    try {
      await api.updateActionItem(item.session_id, item.index, newStatus);
      setItems((prev) =>
        prev.map((i) =>
          i.session_id === item.session_id && i.index === item.index
            ? { ...i, status: newStatus }
            : i
        )
      );
      setTotals((prev) => ({
        ...prev,
        pending: newStatus === 'done' ? prev.pending - 1 : prev.pending + 1,
        done: newStatus === 'done' ? prev.done + 1 : prev.done - 1,
      }));
    } catch {
      // silent
    }
  };

  const filtered = useMemo(() => {
    if (filter === 'all') return items;
    return items.filter((i) => i.status === filter);
  }, [items, filter]);

  if (loading) return <div className="p-8"><Loading /></div>;

  return (
    <div className="p-8 max-w-5xl mx-auto">
      <ErrorBanner message={error} />

      {/* Header */}
      <div className="flex items-center justify-between mb-6">
        <div className="flex items-center gap-3">
          <div className="p-2.5 rounded-2xl bg-success-dim">
            <ListChecks size={22} className="text-success" />
          </div>
          <div>
            <h1 className="text-2xl font-bold text-[var(--text-primary)]">Action Items</h1>
            <p className="text-sm text-[var(--text-muted)]">
              {totals.pending} pending / {totals.total} total
            </p>
          </div>
        </div>
      </div>

      {/* Filter tabs */}
      <div className="flex items-center gap-1 mb-6 p-1 rounded-xl bg-[var(--bg-secondary)] w-fit">
        {FILTERS.map(({ key, label }) => (
          <button
            key={key}
            onClick={() => setFilter(key)}
            className={cn(
              'px-4 py-2 rounded-lg text-sm font-medium transition-colors',
              filter === key
                ? 'bg-[var(--surface)] text-[var(--text-primary)] shadow-sm'
                : 'text-[var(--text-muted)] hover:text-[var(--text-primary)]'
            )}
          >
            {label}
            {key === 'pending' && totals.pending > 0 && (
              <span className="ml-1.5 text-[10px] font-bold bg-warning-dim text-warning px-1.5 py-0.5 rounded-full">
                {totals.pending}
              </span>
            )}
          </button>
        ))}
      </div>

      {/* Items */}
      {filtered.length === 0 ? (
        <EmptyState
          icon={<ListChecks />}
          title={filter === 'all' ? 'No action items yet' : `No ${filter} items`}
          subtitle="Action items from meeting summaries will appear here."
        />
      ) : (
        <Card className="!p-0 overflow-hidden">
          {/* Table header */}
          <div className="grid grid-cols-[1fr_180px_120px_120px_80px] gap-3 px-6 py-3 border-b border-[var(--border)] text-[11px] font-semibold uppercase tracking-wider text-[var(--text-muted)]">
            <span>Task</span>
            <span>Meeting</span>
            <span>Owner</span>
            <span>Due</span>
            <span>Status</span>
          </div>

          {/* Rows */}
          <div className="divide-y divide-[var(--border-subtle)]">
            {filtered.map((item, i) => (
              <motion.div
                key={`${item.session_id}-${item.index}`}
                initial={{ opacity: 0, y: 4 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ delay: Math.min(i * 0.02, 0.3) }}
                className={cn(
                  'grid grid-cols-[1fr_180px_120px_120px_80px] gap-3 px-6 py-3.5 items-center',
                  'hover:bg-[var(--surface-hover)] transition-colors',
                  item.status === 'done' && 'opacity-60',
                )}
              >
                {/* Task */}
                <div className="flex items-center gap-2.5 min-w-0">
                  <button onClick={() => toggleStatus(item)} className="shrink-0">
                    {item.status === 'done' ? (
                      <CheckCircle2 size={18} className="text-success" />
                    ) : (
                      <Circle size={18} className="text-[var(--text-muted)] hover:text-primary transition-colors" />
                    )}
                  </button>
                  <span className={cn(
                    'text-sm text-[var(--text-primary)]',
                    item.status === 'done' && 'line-through text-[var(--text-muted)]',
                  )}>
                    {item.description}
                  </span>
                </div>

                {/* Meeting */}
                <button
                  onClick={() => navigate(`/meetings/${item.session_id}`)}
                  className="flex items-center gap-1.5 text-sm text-[var(--text-secondary)] hover:text-primary transition-colors truncate"
                >
                  <ExternalLink size={12} className="shrink-0" />
                  <span className="truncate">{item.meeting_title}</span>
                </button>

                {/* Owner */}
                <div className="flex items-center gap-1.5 text-sm text-[var(--text-muted)] truncate">
                  {item.owner ? (
                    <>
                      <User size={12} className="shrink-0" />
                      <span className="truncate">{item.owner}</span>
                    </>
                  ) : (
                    <span className="text-[var(--text-muted)]">—</span>
                  )}
                </div>

                {/* Due */}
                <div className="flex items-center gap-1.5 text-sm text-[var(--text-muted)]">
                  {item.due ? (
                    <>
                      <CalendarDays size={12} className="shrink-0" />
                      <span>{item.due}</span>
                    </>
                  ) : (
                    <span>—</span>
                  )}
                </div>

                {/* Status toggle */}
                <Button
                  variant={item.status === 'done' ? 'ghost' : 'outline'}
                  size="sm"
                  onClick={() => toggleStatus(item)}
                  className="!px-2 !py-1 !text-[11px]"
                >
                  {item.status === 'done' ? 'Done' : 'Pending'}
                </Button>
              </motion.div>
            ))}
          </div>
        </Card>
      )}
    </div>
  );
}
