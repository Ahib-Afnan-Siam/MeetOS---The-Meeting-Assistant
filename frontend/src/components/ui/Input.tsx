import React, { useState } from 'react';
import { cn } from '@/lib/utils';

interface InputProps extends React.InputHTMLAttributes<HTMLInputElement> {
  label?: string;
  hint?: string;
  required?: boolean;
  icon?: React.ReactNode;
}

export function Input({
  label,
  hint,
  required,
  icon,
  className,
  ...props
}: InputProps) {
  const [focused, setFocused] = useState(false);

  return (
    <div className="mb-4">
      {label && (
        <label className="block text-[11px] font-medium uppercase tracking-wider text-[var(--text-muted)] mb-1.5">
          {label}
          {required && <span className="text-danger ml-1">*</span>}
        </label>
      )}
      <div className="relative">
        {icon && (
          <span className="absolute left-3 top-1/2 -translate-y-1/2 text-[var(--text-muted)] pointer-events-none">
            {icon}
          </span>
        )}
        <input
          {...props}
          onFocus={(e) => { setFocused(true); props.onFocus?.(e); }}
          onBlur={(e) => { setFocused(false); props.onBlur?.(e); }}
          className={cn(
            'w-full rounded-xl border bg-[var(--surface)] px-3 py-2.5 text-sm',
            'text-[var(--text-primary)] placeholder:text-[var(--text-muted)]',
            'outline-none transition-colors',
            focused
              ? 'border-primary ring-2 ring-primary/20'
              : 'border-[var(--border)]',
            icon && 'pl-9',
            className
          )}
        />
      </div>
      {hint && (
        <p className="text-[11px] text-[var(--text-muted)] mt-1">{hint}</p>
      )}
    </div>
  );
}
