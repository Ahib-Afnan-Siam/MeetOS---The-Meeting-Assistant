import React from 'react';
import { motion } from 'framer-motion';
import { cn } from '@/lib/utils';

interface CardProps {
  children: React.ReactNode;
  className?: string;
  hover?: boolean;
  onClick?: () => void;
}

export function Card({ children, className, hover = false, onClick }: CardProps) {
  return (
    <motion.div
      whileHover={hover ? { y: -4, scale: 1.01 } : undefined}
      transition={{ type: 'spring', stiffness: 300, damping: 20 }}
      onClick={onClick}
      className={cn(
        'rounded-3xl border border-[var(--border)] bg-[var(--surface)]/80',
        'backdrop-blur-md shadow-xl shadow-[var(--shadow-color)]',
        'p-6 transition-colors',
        onClick && 'cursor-pointer',
        className
      )}
    >
      {children}
    </motion.div>
  );
}

// ── Gradient Stat Card ─────────────────────────────────────────
interface StatCardProps {
  title: string;
  value: string | number;
  icon: React.ReactNode;
  trend?: string;
  gradient: string;
  className?: string;
}

export function StatCard({ title, value, icon, trend, gradient, className }: StatCardProps) {
  return (
    <motion.div
      initial={{ opacity: 0, y: 20 }}
      animate={{ opacity: 1, y: 0 }}
      whileHover={{ y: -4, scale: 1.02 }}
      transition={{ type: 'spring', stiffness: 300, damping: 20 }}
      className={cn(
        'relative overflow-hidden rounded-3xl p-6 text-white shadow-xl',
        gradient,
        className
      )}
    >
      <div className="absolute top-0 right-0 w-32 h-32 rounded-full bg-white/10 -translate-y-8 translate-x-8" />
      <div className="relative z-10">
        <div className="flex items-center justify-between mb-3">
          <span className="text-sm font-medium text-white/80">{title}</span>
          <span className="text-white/70">{icon}</span>
        </div>
        <div className="text-3xl font-bold mb-1">{value}</div>
        {trend && (
          <div className="text-xs font-medium text-white/70">{trend}</div>
        )}
      </div>
    </motion.div>
  );
}
