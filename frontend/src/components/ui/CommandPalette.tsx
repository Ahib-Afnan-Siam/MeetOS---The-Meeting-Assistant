import { useState, useEffect, useRef, useCallback, useMemo } from 'react';
import { useNavigate } from 'react-router-dom';
import { motion, AnimatePresence } from 'framer-motion';
import {
  LayoutDashboard,
  CalendarDays,
  Radio,
  Plus,
  BarChart3,
  FileText,
  ListChecks,
  Sparkles,
  UsersRound,
  Target,
  Sun,
  Moon,
  Search,
  Command,
  ArrowRight,
} from 'lucide-react';
import { useTheme } from '@/contexts/ThemeContext';
import { cn } from '@/lib/utils';

interface Command {
  id: string;
  label: string;
  description: string;
  icon: React.ReactNode;
  category: 'Navigation' | 'Actions';
  shortcut?: string;
  action: () => void;
}

interface CommandPaletteProps {
  /** Optional callback when palette opens (e.g. analytics tracking). */
  onOpen?: () => void;
}

export default function CommandPalette({ onOpen }: CommandPaletteProps) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState('');
  const [selected, setSelected] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);
  const navigate = useNavigate();
  const { resolvedTheme, setTheme } = useTheme();

  const go = useCallback(
    (path: string) => {
      setOpen(false);
      setQuery('');
      navigate(path);
    },
    [navigate]
  );

  const commands: Command[] = useMemo(
    () => [
      // Navigation
      {
        id: 'nav-dashboard',
        label: 'Dashboard',
        description: 'Go to the main dashboard',
        icon: <LayoutDashboard size={16} />,
        category: 'Navigation',
        action: () => go('/'),
      },
      {
        id: 'nav-meetings',
        label: 'Meetings',
        description: 'Browse all meetings',
        icon: <CalendarDays size={16} />,
        category: 'Navigation',
        action: () => go('/meetings'),
      },
      {
        id: 'nav-live',
        label: 'Live Sessions',
        description: 'Monitor active meetings',
        icon: <Radio size={16} />,
        category: 'Navigation',
        action: () => go('/live'),
      },
      {
        id: 'nav-analytics',
        label: 'Analytics',
        description: 'Meeting volume, sentiment, and trends',
        icon: <BarChart3 size={16} />,
        category: 'Navigation',
        action: () => go('/analytics'),
      },
      {
        id: 'nav-calendar',
        label: 'Calendar',
        description: 'Month view of meetings',
        icon: <CalendarDays size={16} />,
        category: 'Navigation',
        action: () => go('/calendar'),
      },
      {
        id: 'nav-reports',
        label: 'Reports Center',
        description: 'Summaries, transcripts, and PDFs',
        icon: <FileText size={16} />,
        category: 'Navigation',
        action: () => go('/reports'),
      },
      {
        id: 'nav-actions',
        label: 'Action Items',
        description: 'Track pending and done action items',
        icon: <ListChecks size={16} />,
        category: 'Navigation',
        action: () => go('/actions'),
      },
      {
        id: 'nav-insights',
        label: 'AI Insights',
        description: 'AI-detected risks, trends, and patterns',
        icon: <Sparkles size={16} />,
        category: 'Navigation',
        action: () => go('/insights'),
      },
      {
        id: 'nav-speakers',
        label: 'Speaker Analytics',
        description: 'Per-speaker metrics and participation',
        icon: <UsersRound size={16} />,
        category: 'Navigation',
        action: () => go('/speakers'),
      },
      {
        id: 'nav-team',
        label: 'Team Productivity',
        description: 'Team health and efficiency metrics',
        icon: <Target size={16} />,
        category: 'Navigation',
        action: () => go('/team'),
      },
      // Actions
      {
        id: 'action-create',
        label: 'Create Meeting',
        description: 'Start or schedule a new meeting',
        icon: <Plus size={16} />,
        category: 'Actions',
        action: () => go('/new'),
      },
      {
        id: 'action-theme',
        label: `Switch to ${resolvedTheme === 'dark' ? 'Light' : 'Dark'} Mode`,
        description: 'Toggle the interface theme',
        icon: resolvedTheme === 'dark' ? <Sun size={16} /> : <Moon size={16} />,
        category: 'Actions',
        action: () => {
          setTheme(resolvedTheme === 'dark' ? 'light' : 'dark');
          setOpen(false);
          setQuery('');
        },
      },
    ],
    [go, resolvedTheme, setTheme]
  );

  // Filtered commands
  const filtered = useMemo(() => {
    if (!query.trim()) return commands;
    const q = query.toLowerCase();
    return commands.filter(
      (c) =>
        c.label.toLowerCase().includes(q) ||
        c.description.toLowerCase().includes(q) ||
        c.category.toLowerCase().includes(q)
    );
  }, [commands, query]);

  // Reset selected when filter changes
  useEffect(() => {
    setSelected(0);
  }, [query]);

  // Global keyboard shortcut: Ctrl+K
  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key === 'k') {
        e.preventDefault();
        setOpen((prev) => {
          if (!prev) onOpen?.();
          return !prev;
        });
        setQuery('');
      }
      if (e.key === 'Escape' && open) {
        e.preventDefault();
        setOpen(false);
        setQuery('');
      }
    };
    window.addEventListener('keydown', handler);
    return () => window.removeEventListener('keydown', handler);
  }, [open, onOpen]);

  // Auto-focus input when opened
  useEffect(() => {
    if (open) {
      // Small delay to let animation start
      const t = setTimeout(() => inputRef.current?.focus(), 50);
      return () => clearTimeout(t);
    }
  }, [open]);

  // Keyboard navigation within results
  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'ArrowDown') {
      e.preventDefault();
      setSelected((prev) => Math.min(prev + 1, filtered.length - 1));
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      setSelected((prev) => Math.max(prev - 1, 0));
    } else if (e.key === 'Enter') {
      e.preventDefault();
      if (filtered[selected]) {
        filtered[selected].action();
      }
    }
  };

  return (
    <AnimatePresence>
      {open && (
        <motion.div
          key="cmd-overlay"
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          transition={{ duration: 0.12 }}
          className="fixed inset-0 z-50 flex items-start justify-center pt-[15vh] bg-black/50 backdrop-blur-sm"
          onClick={() => { setOpen(false); setQuery(''); }}
        >
          <motion.div
            initial={{ opacity: 0, y: 12, scale: 0.98 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: 12, scale: 0.98 }}
            transition={{ duration: 0.15, ease: 'easeOut' }}
            className="w-full max-w-lg bg-[var(--surface)] border border-[var(--border)] rounded-2xl shadow-2xl overflow-hidden"
            onClick={(e) => e.stopPropagation()}
          >
            {/* Search input */}
            <div className="flex items-center gap-3 px-4 py-3 border-b border-[var(--border)]">
              <Search size={16} className="text-[var(--text-muted)] shrink-0" />
              <input
                ref={inputRef}
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                onKeyDown={handleKeyDown}
                placeholder="Type a command or search..."
                className="flex-1 bg-transparent text-sm text-[var(--text-primary)] placeholder-[var(--text-muted)] outline-none"
              />
              <div className="flex items-center gap-1 text-[10px] text-[var(--text-muted)] shrink-0">
                <Command size={11} />
                <span>K</span>
              </div>
            </div>

            {/* Results */}
            <div className="max-h-72 overflow-y-auto p-2">
              {filtered.length === 0 && (
                <div className="px-4 py-8 text-center text-sm text-[var(--text-muted)]">
                  No commands match "{query}"
                </div>
              )}
              {filtered.length > 0 && (
                <>
                  {/* Group by category */}
                  {(['Navigation', 'Actions'] as const).map((cat) => {
                    const catCommands = filtered.filter((c) => c.category === cat);
                    if (catCommands.length === 0) return null;
                    return (
                      <div key={cat}>
                        <div className="px-3 pt-2 pb-1 text-[10px] font-semibold uppercase tracking-widest text-[var(--text-muted)]">
                          {cat}
                        </div>
                        {catCommands.map((cmd) => {
                          const globalIdx = filtered.indexOf(cmd);
                          const isActive = globalIdx === selected;
                          return (
                            <button
                              key={cmd.id}
                              onClick={() => cmd.action()}
                              onMouseEnter={() => setSelected(globalIdx)}
                              className={cn(
                                'flex items-center gap-3 w-full px-3 py-2.5 rounded-xl text-left transition-colors',
                                isActive
                                  ? 'bg-primary/10 text-primary'
                                  : 'text-[var(--text-secondary)] hover:bg-[var(--surface-hover)]'
                              )}
                            >
                              <span className={cn(
                                'w-7 h-7 rounded-lg flex items-center justify-center shrink-0',
                                isActive ? 'bg-primary/20' : 'bg-[var(--surface-hover)]'
                              )}>
                                {cmd.icon}
                              </span>
                              <div className="flex-1 min-w-0">
                                <div className="text-sm font-medium truncate">{cmd.label}</div>
                                <div className="text-[11px] text-[var(--text-muted)] truncate">
                                  {cmd.description}
                                </div>
                              </div>
                              {isActive && (
                                <ArrowRight size={13} className="shrink-0 text-primary opacity-60" />
                              )}
                            </button>
                          );
                        })}
                      </div>
                    );
                  })}
                </>
              )}
            </div>

            {/* Footer hint */}
            <div className="flex items-center justify-between px-4 py-2 border-t border-[var(--border)] text-[11px] text-[var(--text-muted)]">
              <div className="flex items-center gap-3">
                <span className="flex items-center gap-1">
                  <kbd className="px-1.5 py-0.5 bg-[var(--surface-hover)] rounded text-[10px] font-mono">↑</kbd>
                  <kbd className="px-1.5 py-0.5 bg-[var(--surface-hover)] rounded text-[10px] font-mono">↓</kbd>
                  navigate
                </span>
                <span className="flex items-center gap-1">
                  <kbd className="px-1.5 py-0.5 bg-[var(--surface-hover)] rounded text-[10px] font-mono">↵</kbd>
                  select
                </span>
                <span className="flex items-center gap-1">
                  <kbd className="px-1.5 py-0.5 bg-[var(--surface-hover)] rounded text-[10px] font-mono">esc</kbd>
                  close
                </span>
              </div>
              <span>MeetOS Command Palette</span>
            </div>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}