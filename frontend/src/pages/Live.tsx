import { useCallback } from 'react';
import { useNavigate } from 'react-router-dom';
import { motion } from 'framer-motion';
import { Radio, StopCircle, Users, MessageSquare, Eye } from 'lucide-react';
import { api } from '@/lib/api';
import { usePoll } from '@/hooks/usePoll';
import { useEventStream } from '@/hooks/useEventStream';
import { Card } from '@/components/ui/Card';
import { StateBadge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Loading } from '@/components/ui/Loading';
import { EmptyState } from '@/components/ui/EmptyState';
import { ErrorBanner } from '@/components/ui/ErrorMessage';
import type { LiveSession, SSEEvent } from '@/types';

export default function Live() {
  const navigate = useNavigate();
  const { data, error, loading, refresh } = usePoll(
    useCallback(() => api.liveSessions(), []),
    5000
  );

  // SSE bridge — refresh on any event
  useEventStream(api.allEventsUrl(), (_e: SSEEvent) => {
    refresh();
  });

  const sessions = data?.sessions ?? [];

  const handleStop = async (id: string) => {
    if (!confirm('Stop this session?')) return;
    try {
      await api.stopSession(id);
      refresh();
    } catch {
      // silent
    }
  };

  if (loading) return <Loading />;

  return (
    <div className="p-8 max-w-5xl mx-auto">
      {/* Header */}
      <div className="flex items-center justify-between mb-8">
        <div className="flex items-center gap-3">
          <div className="p-2.5 rounded-2xl bg-danger-dim">
            <Radio size={22} className="text-danger" />
          </div>
          <div>
            <h1 className="text-2xl font-bold text-[var(--text-primary)]">Live Sessions</h1>
            <p className="text-sm text-[var(--text-muted)]">
              {sessions.length} active session{sessions.length !== 1 ? 's' : ''}
            </p>
          </div>
          {sessions.length > 0 && (
            <span className="flex items-center gap-1.5 px-3 py-1 rounded-full bg-danger-dim text-danger text-xs font-semibold">
              <span className="w-2 h-2 rounded-full bg-danger animate-pulse-dot" />
              LIVE
            </span>
          )}
        </div>
        <Button variant="ghost" size="sm" onClick={refresh}>
          Refresh
        </Button>
      </div>

      <ErrorBanner message={error} />

      {sessions.length === 0 ? (
        <EmptyState
          icon={<Radio />}
          title="No live sessions"
          subtitle="When a meeting starts, it will appear here in real-time."
        />
      ) : (
        <div className="grid gap-4">
          {sessions.map((s: LiveSession, i: number) => (
            <motion.div
              key={s.session_id}
              initial={{ opacity: 0, y: 12 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ delay: i * 0.05 }}
            >
              <Card hover className="flex items-center justify-between gap-4">
                <div
                  className="flex-1 min-w-0 cursor-pointer"
                  onClick={() => navigate(`/meetings/${s.session_id}`)}
                >
                  <div className="flex items-center gap-3 mb-2">
                    <h3 className="text-base font-semibold text-[var(--text-primary)] truncate">
                      {s.title}
                    </h3>
                    <StateBadge state={s.state} />
                  </div>
                  <div className="flex items-center gap-4 text-sm text-[var(--text-muted)]">
                    <span className="flex items-center gap-1.5">
                      <Users size={14} />
                      {s.participants.length} / {s.peak_participants}
                    </span>
                    <span className="flex items-center gap-1.5">
                      <MessageSquare size={14} />
                      {s.captions} captions
                    </span>
                    {s.error && (
                      <span className="text-danger text-xs">{s.error}</span>
                    )}
                  </div>
                </div>
                <div className="flex items-center gap-2 shrink-0">
                  <Button
                    variant="outline"
                    size="sm"
                    icon={<Eye size={14} />}
                    onClick={() => navigate(`/meetings/${s.session_id}`)}
                  >
                    View
                  </Button>
                  <Button
                    variant="danger"
                    size="sm"
                    icon={<StopCircle size={14} />}
                    onClick={() => handleStop(s.session_id)}
                  >
                    Stop
                  </Button>
                </div>
              </Card>
            </motion.div>
          ))}
        </div>
      )}
    </div>
  );
}
