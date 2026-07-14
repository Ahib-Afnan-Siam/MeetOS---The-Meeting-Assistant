import { useState, useEffect } from 'react';
import { NavLink, useNavigate } from 'react-router-dom';
import { motion } from 'framer-motion';
import {
  LayoutDashboard,
  CalendarDays,
  Radio,
  Plus,
  ChevronLeft,
  ChevronRight,
  Bot,
  BarChart3,
  FileText,
  ListChecks,
  Sparkles,
  UsersRound,
  Target,
  Sun,
  Moon,
  LogOut,
} from 'lucide-react';
import { cn } from '@/lib/utils';
import { useHealth } from '@/hooks/useHealth';
import { useTheme } from '@/contexts/ThemeContext';
import { useAuth } from '@/contexts/AuthContext';

const COLLAPSE_KEY = 'meetpilot-sidebar-collapsed';

interface NavItem {
  to: string;
  label: string;
  icon: React.ReactNode;
  badge?: number;
}

interface NavSection {
  title: string;
  items: NavItem[];
  disabled?: boolean;
}

function buildSections(liveCount: number): NavSection[] {
  return [
    {
      title: 'General',
      items: [
        { to: '/', label: 'Dashboard', icon: <LayoutDashboard size={18} /> },
        { to: '/meetings', label: 'Meetings', icon: <CalendarDays size={18} /> },
        { to: '/live', label: 'Live Sessions', icon: <Radio size={18} />, badge: liveCount || undefined },
      ],
    },
    {
      title: 'Operations',
      items: [
        { to: '/new', label: 'Create Meeting', icon: <Plus size={18} /> },
      ],
    },
    {
      title: 'Analytics',
      items: [
        { to: '/analytics', label: 'Analytics', icon: <BarChart3 size={18} /> },
        { to: '/reports', label: 'Reports', icon: <FileText size={18} /> },
        { to: '/insights', label: 'Insights', icon: <Sparkles size={18} /> },
        { to: '/speakers', label: 'Speakers', icon: <UsersRound size={18} /> },
        { to: '/team-productivity', label: 'Team Productivity', icon: <Target size={18} /> },
      ],
    },
    {
      title: 'Management',
      items: [
        { to: '/calendar', label: 'Calendar', icon: <CalendarDays size={18} /> },
        { to: '/action-items', label: 'Action Items', icon: <ListChecks size={18} /> },
      ],
    },
  ];
}

export default function Sidebar({ liveCounts = 0 }: { liveCounts?: number }) {
  const [collapsed, setCollapsed] = useState(() => {
    try {
      return localStorage.getItem(COLLAPSE_KEY) === 'true';
    } catch {
      return false;
    }
  });
  const health = useHealth();
  const { resolvedTheme, setTheme } = useTheme();
  const { logout } = useAuth();
  const navigate = useNavigate();
  const sections = buildSections(liveCounts);

  useEffect(() => {
    try {
      localStorage.setItem(COLLAPSE_KEY, String(collapsed));
    } catch {}
  }, [collapsed]);

  return (
    <motion.aside
      animate={{ width: collapsed ? 80 : 280 }}
      transition={{ type: 'spring', stiffness: 300, damping: 30 }}
      className="h-screen sticky top-0 flex flex-col bg-gradient-to-b from-[#0B1220] to-[#020617] border-r border-[#1E293B] overflow-hidden shrink-0"
    >
      {/* Logo */}
      <div className="flex items-center gap-3 px-5 py-5 border-b border-[#1E293B] min-h-[72px]">
        <div className="w-9 h-9 rounded-xl bg-gradient-to-br from-[#3B82F6] to-[#14B8A6] flex items-center justify-center shrink-0">
          <Bot size={20} className="text-white" />
        </div>
        <motion.div
          animate={{ opacity: collapsed ? 0 : 1 }}
          transition={{ duration: 0.15 }}
          className="overflow-hidden whitespace-nowrap"
        >
          <div className="text-sm font-bold tracking-tight text-[#E2E8F0]">MeetOS</div>
          <div className="text-[10px] text-[#64748B] uppercase tracking-widest">
            AI Intelligence
          </div>
        </motion.div>
      </div>

      {/* Navigation */}
      <nav className="flex-1 overflow-y-auto py-4 px-3 space-y-6">
        {sections.map((section) => (
          <div key={section.title}>
            <motion.div
              animate={{ opacity: collapsed ? 0 : 1 }}
              transition={{ duration: 0.15 }}
              className="text-[10px] font-semibold uppercase tracking-widest text-[#64748B] px-3 mb-2"
            >
              {section.title}
            </motion.div>
            <div className="space-y-0.5">
              {section.items.map((item) => (
                <NavLink
                  key={item.to}
                  to={item.to}
                  end={item.to === '/'}
                  className={({ isActive }) =>
                    cn(
                      'flex items-center gap-3 px-3 py-2.5 rounded-xl text-sm font-medium transition-all',
                      isActive
                        ? 'bg-[#1E293B] text-[#E2E8F0]'
                        : 'text-[#94A3B8] hover:bg-[#1E293B] hover:text-[#E2E8F0]',
                      section.disabled && 'opacity-40 pointer-events-none',
                      collapsed && 'justify-center px-0'
                    )
                  }
                >
                  <span className="shrink-0">{item.icon}</span>
                  <motion.span
                    animate={{ opacity: collapsed ? 0 : 1, width: collapsed ? 0 : 'auto' }}
                    transition={{ duration: 0.15 }}
                    className="whitespace-nowrap overflow-hidden flex-1"
                  >
                    {item.label}
                  </motion.span>
                  {item.badge && (
                    <motion.span
                      animate={{ opacity: collapsed ? 0 : 1, scale: collapsed ? 0 : 1 }}
                      className="bg-[#3B82F6] text-white text-[10px] font-bold px-2 py-0.5 rounded-full font-mono"
                    >
                      {item.badge}
                    </motion.span>
                  )}
                </NavLink>
              ))}
            </div>
          </div>
        ))}
      </nav>

      {/* Footer */}
      <div className="border-t border-[#1E293B] px-3 py-3 space-y-2">
        {/* Health */}
        <div className="flex items-center gap-2 px-3 py-1.5">
          <span
            className={cn(
              'w-2 h-2 rounded-full shrink-0',
              health.ok ? 'bg-green-500 animate-pulse-dot' : 'bg-red-500'
            )}
          />
          <motion.span
            animate={{ opacity: collapsed ? 0 : 1 }}
            transition={{ duration: 0.15 }}
            className="text-[11px] text-[#94A3B8] whitespace-nowrap overflow-hidden"
          >
            {health.ok
              ? `${health.active_sessions} active session${health.active_sessions !== 1 ? 's' : ''}`
              : 'Backend offline'}
          </motion.span>
        </div>

        {/* Theme toggle */}
        <button
          onClick={() => setTheme(resolvedTheme === 'dark' ? 'light' : 'dark')}
          className="flex items-center gap-3 px-3 py-2 rounded-xl text-[#94A3B8] hover:bg-[#1E293B] hover:text-[#E2E8F0] transition-colors w-full"
        >
          <span className="shrink-0">
            {resolvedTheme === 'dark' ? <Sun size={16} /> : <Moon size={16} />}
          </span>
          <motion.span
            animate={{ opacity: collapsed ? 0 : 1, width: collapsed ? 0 : 'auto' }}
            transition={{ duration: 0.15 }}
            className="text-[12px] whitespace-nowrap overflow-hidden"
          >
            {resolvedTheme === 'dark' ? 'Light Mode' : 'Dark Mode'}
          </motion.span>
        </button>

        {/* Logout */}
        <button
          onClick={() => {
            logout();
            navigate('/login');
          }}
          className="flex items-center gap-3 px-3 py-2 rounded-xl text-[#EF4444] hover:bg-[#1E293B] transition-colors w-full"
        >
          <span className="shrink-0">
            <LogOut size={16} />
          </span>
          <motion.span
            animate={{ opacity: collapsed ? 0 : 1, width: collapsed ? 0 : 'auto' }}
            transition={{ duration: 0.15 }}
            className="text-[12px] whitespace-nowrap overflow-hidden"
          >
            Log Out
          </motion.span>
        </button>

        {/* Collapse toggle */}
        <button
          onClick={() => setCollapsed(!collapsed)}
          className="flex items-center justify-center w-full py-2 rounded-xl text-[#94A3B8] hover:bg-[#1E293B] hover:text-[#E2E8F0] transition-colors"
        >
          {collapsed ? <ChevronRight size={16} /> : <ChevronLeft size={16} />}
        </button>
      </div>
    </motion.aside>
  );
}