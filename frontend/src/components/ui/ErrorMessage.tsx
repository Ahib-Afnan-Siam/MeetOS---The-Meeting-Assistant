import { AlertCircle, CheckCircle } from 'lucide-react';
import { cn } from '@/lib/utils';

interface ErrorMessageProps {
  message?: string | null;
  className?: string;
}

export function ErrorBanner({ message, className }: ErrorMessageProps) {
  if (!message) return null;
  return (
    <div
      className={cn(
        'flex items-center gap-2 rounded-xl px-4 py-3 text-sm mb-4',
        'bg-danger-dim border border-danger/30 text-danger',
        className
      )}
    >
      <AlertCircle size={16} className="shrink-0" />
      {message}
    </div>
  );
}

export function SuccessBanner({ message, className }: ErrorMessageProps) {
  if (!message) return null;
  return (
    <div
      className={cn(
        'flex items-center gap-2 rounded-xl px-4 py-3 text-sm mb-4',
        'bg-success-dim border border-success/30 text-success',
        className
      )}
    >
      <CheckCircle size={16} className="shrink-0" />
      {message}
    </div>
  );
}
