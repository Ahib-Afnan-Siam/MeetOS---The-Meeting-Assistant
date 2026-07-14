import { cn } from '@/lib/utils';

interface EmptyStateProps {
  icon?: React.ReactNode;
  title?: string;
  subtitle?: string;
  action?: React.ReactNode;
  className?: string;
}

export function EmptyState({ icon, title, subtitle, action, className }: EmptyStateProps) {
  return (
    <div className={cn('text-center py-16 px-6', className)}>
      {icon && (
        <div className="text-[var(--text-muted)] opacity-40 mb-4 flex justify-center [&_svg]:w-10 [&_svg]:h-10">
          {icon}
        </div>
      )}
      {title && (
        <h3 className="text-base font-medium text-[var(--text-primary)] mb-1.5">
          {title}
        </h3>
      )}
      {subtitle && (
        <p className="text-sm text-[var(--text-muted)]">{subtitle}</p>
      )}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}
