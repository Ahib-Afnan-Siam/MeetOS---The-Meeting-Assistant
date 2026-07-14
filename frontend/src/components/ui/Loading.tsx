import { motion } from 'framer-motion';

export function Loading() {
  return (
    <div className="flex justify-center items-center py-16">
      <div className="flex gap-1.5">
        {[0, 0.15, 0.3].map((delay, i) => (
          <motion.span
            key={i}
            className="w-2 h-2 rounded-full bg-primary"
            animate={{ opacity: [0.3, 1, 0.3], scale: [0.8, 1, 0.8] }}
            transition={{ duration: 1.2, delay, repeat: Infinity }}
          />
        ))}
      </div>
    </div>
  );
}

export function SkeletonCard() {
  return (
    <div className="rounded-3xl border border-[var(--border)] bg-[var(--surface)]/80 p-6 animate-pulse">
      <div className="h-4 bg-[var(--border)] rounded w-3/4 mb-4" />
      <div className="h-3 bg-[var(--border)] rounded w-1/2 mb-2" />
      <div className="h-3 bg-[var(--border)] rounded w-2/3" />
    </div>
  );
}
