import React, { useState } from 'react';
import { cn } from '@/lib/utils';

interface SelectProps extends React.SelectHTMLAttributes<HTMLSelectElement> {
  label?: string;
  hint?: string;
  required?: boolean;
  children: React.ReactNode;
}

export function Select({
  label,
  hint,
  required,
  children,
  className,
  ...props
}: SelectProps) {
  const [focused, setFocused] = useState(false);

  return (
    <div className="mb-4">
      {label && (
        <label className="block text-[11px] font-medium uppercase tracking-wider text-[var(--text-muted)] mb-1.5">
          {label}
          {required && <span className="text-danger ml-1">*</span>}
        </label>
      )}
      <select
        {...props}
        onFocus={(e) => { setFocused(true); props.onFocus?.(e); }}
        onBlur={(e) => { setFocused(false); props.onBlur?.(e); }}
        className={cn(
          'w-full rounded-xl border bg-[var(--surface)] px-3 py-2.5 text-sm',
          'text-[var(--text-primary)] outline-none transition-colors',
          'appearance-none cursor-pointer',
          focused
            ? 'border-primary ring-2 ring-primary/20'
            : 'border-[var(--border)]',
          className
        )}
      >
        {children}
      </select>
      {hint && (
        <p className="text-[11px] text-[var(--text-muted)] mt-1">{hint}</p>
      )}
    </div>
  );
}
