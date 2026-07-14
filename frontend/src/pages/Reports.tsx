import { useState, useEffect, useCallback, useMemo } from 'react';
import { useNavigate } from 'react-router-dom';
import { motion } from 'framer-motion';
import {
  FileText,
  Download,
  Eye,
  Search,
  CheckCircle,
  MessageSquare,
  FileDown,
} from 'lucide-react';
import { api } from '@/lib/api';
import { fmtDate } from '@/lib/format';
import { cn } from '@/lib/utils';
import { Card } from '@/components/ui/Card';
import { StateBadge, SentimentBadge } from '@/components/ui/Badge';
import { Input } from '@/components/ui/Input';
import { Button } from '@/components/ui/Button';
import { Loading, SkeletonCard } from '@/components/ui/Loading';
import { EmptyState } from '@/components/ui/EmptyState';
import { ErrorBanner } from '@/components/ui/ErrorMessage';
import type { ReportEntry } from '@/types';

const stagger = {
  hidden: {},
  show: { transition: { staggerChildren: 0.04 } },
};
const fadeUp = {
  hidden: { opacity: 0, y: 12 },
  show: { opacity: 1, y: 0 },
};

function ArtifactBadge({ active, label, icon }: { active: boolean; label: string; icon: React.ReactNode }) {
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[11px] font-medium',
        active
          ? 'bg-success-dim text-success'
          : 'bg-[var(--bg-secondary)] text-[var(--text-muted)]'
      )}
    >
      {icon}
      {label}
    </span>
  );
}

export default function Reports() {
  const navigate = useNavigate();
  const [reports, setReports] = useState<ReportEntry[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [search, setSearch] = useState('');

  const load = useCallback(async () => {
    try {
      const data = await api.reports();
      setReports(data.reports);
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  const filtered = useMemo(() => {
    if (!search.trim()) return reports;
    const q = search.toLowerCase();
    return reports.filter((r) => r.title.toLowerCase().includes(q));
  }, [reports, search]);

  if (loading) {
    return (
      <div className="p-8 max-w-7xl mx-auto">
        <div className="mb-8">
          <div className="h-8 w-48 bg-[var(--border)] rounded mb-2 animate-pulse" />
          <div className="h-4 w-64 bg-[var(--border)] rounded animate-pulse" />
        </div>
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          {[1, 2, 3, 4, 5, 6].map((i) => <SkeletonCard key={i} />)}
        </div>
      </div>
    );
  }

  return (
    <div className="p-8 max-w-7xl mx-auto">
      <ErrorBanner message={error} />

      {/* Header */}
      <div className="flex items-center justify-between mb-6">
        <div className="flex items-center gap-3">
          <div className="p-2.5 rounded-2xl bg-info-dim">
            <FileText size={22} className="text-info" />
          </div>
          <div>
            <h1 className="text-2xl font-bold text-[var(--text-primary)]">Reports</h1>
            <p className="text-sm text-[var(--text-muted)]">
              {reports.length} report{reports.length !== 1 ? 's' : ''} available
            </p>
          </div>
        </div>
      </div>

      {/* Search */}
      <div className="mb-6 max-w-md">
        <Input
          placeholder="Search reports..."
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          icon={<Search size={16} />}
        />
      </div>

      {/* Reports Grid */}
      {filtered.length === 0 ? (
        <EmptyState
          icon={<FileText />}
          title={search ? 'No reports match your search' : 'No reports yet'}
          subtitle={search ? 'Try a different search term.' : 'Reports will appear once meetings are summarized.'}
        />
      ) : (
        <motion.div
          variants={stagger}
          initial="hidden"
          animate="show"
          className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4"
        >
          {filtered.map((r) => (
            <motion.div key={r.session_id} variants={fadeUp}>
              <Card hover className="h-full flex flex-col">
                {/* Title + State */}
                <div className="flex items-start justify-between mb-2">
                  <h3 className="text-sm font-semibold text-[var(--text-primary)] line-clamp-2 flex-1 mr-2">
                    {r.title}
                  </h3>
                  <StateBadge state={r.state as never} />
                </div>

                {/* Date + Sentiment */}
                <div className="flex items-center gap-2 mb-3">
                  <span className="text-xs text-[var(--text-muted)]">{fmtDate(r.date)}</span>
                  <SentimentBadge sentiment={r.sentiment} />
                </div>

                {/* Artifact badges */}
                <div className="flex flex-wrap gap-1.5 mb-3">
                  <ArtifactBadge active={r.has_summary} label="Summary" icon={<CheckCircle size={10} />} />
                  <ArtifactBadge active={r.has_transcript} label="Transcript" icon={<MessageSquare size={10} />} />
                  <ArtifactBadge active={r.has_report} label="PDF" icon={<FileDown size={10} />} />
                </div>

                {/* Preview */}
                {r.overview_preview && (
                  <p className="text-xs text-[var(--text-muted)] line-clamp-2 mb-4 flex-1">
                    {r.overview_preview}
                  </p>
                )}

                {/* Actions */}
                <div className="flex items-center gap-2 mt-auto pt-3 border-t border-[var(--border-subtle)]">
                  <Button
                    variant="outline"
                    size="sm"
                    icon={<Eye size={14} />}
                    onClick={() => navigate(`/meetings/${r.session_id}`)}
                  >
                    View
                  </Button>
                  {r.has_report && (
                    <Button
                      variant="ghost"
                      size="sm"
                      icon={<Download size={14} />}
                      onClick={async () => {
                        try {
                          await api.downloadReport(r.session_id);
                        } catch (e) {
                          console.error('Failed to download report:', e);
                        }
                      }}
                    >
                      PDF
                    </Button>
                  )}
                </div>
              </Card>
            </motion.div>
          ))}
        </motion.div>
      )}
    </div>
  );
}
