import { useState, useEffect } from 'react';
import { Routes, Route, Navigate } from 'react-router-dom';
import Sidebar from '@/components/layout/Sidebar';
import CommandPalette from '@/components/ui/CommandPalette';
import Dashboard from '@/pages/Dashboard';
import Meetings from '@/pages/Meetings';
import MeetingDetail from '@/pages/MeetingDetail';
import Live from '@/pages/Live';
import CreateMeeting from '@/pages/CreateMeeting';
import Analytics from '@/pages/Analytics';
import CalendarPage from '@/pages/CalendarPage';
import Reports from '@/pages/Reports';
import ActionItems from '@/pages/ActionItems';
import Insights from '@/pages/Insights';
import Speakers from '@/pages/Speakers';
import TeamProductivity from '@/pages/TeamProductivity';
import Login from '@/pages/Login';
import Signup from '@/pages/Signup';
import { AuthProvider, useAuth } from '@/contexts/AuthContext';
import { api } from '@/lib/api';

function ProtectedRoute({ children }: { children: React.ReactNode }) {
  const { user, isLoading } = useAuth();
  const token = api.getAuthToken();
  
  if (isLoading) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-[var(--bg)]">
        <div className="animate-spin rounded-full h-12 w-12 border-b-2 border-blue-600"></div>
      </div>
    );
  }
  
  if (!token) {
    return <Navigate to="/login" replace />;
  }
  
  return <>{children}</>;
}

function ProtectedApp({ children }: { children: React.ReactNode }) {
  const [liveCounts, setLiveCounts] = useState(0);
  const token = api.getAuthToken();

  useEffect(() => {
    if (!token) return;
    
    const poll = async () => {
      try {
        const d = await api.liveSessions();
        setLiveCounts((d.sessions || []).length);
      } catch {
        // silent
      }
    };
    poll();
    const t = setInterval(poll, 15000);
    return () => clearInterval(t);
  }, [token]);

  return (
    <div className="flex h-screen overflow-hidden bg-[var(--bg)]">
      <Sidebar liveCounts={liveCounts} />
      <main className="flex-1 overflow-y-auto">
        {children}
      </main>
      <CommandPalette />
    </div>
  );
}

function AppContent() {
  return (
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route path="/signup" element={<Signup />} />
      <Route
        path="/*"
        element={
          <ProtectedRoute>
            <ProtectedApp>
              <Routes>
                <Route path="/" element={<Dashboard />} />
                <Route path="/meetings" element={<Meetings />} />
                <Route path="/meetings/:id" element={<MeetingDetail />} />
                <Route path="/live" element={<Live />} />
                <Route path="/new" element={<CreateMeeting />} />
                <Route path="/analytics" element={<Analytics />} />
                <Route path="/calendar" element={<CalendarPage />} />
                <Route path="/reports" element={<Reports />} />
                <Route path="/action-items" element={<ActionItems />} />
                <Route path="/actions" element={<ActionItems />} />
                <Route path="/insights" element={<Insights />} />
                <Route path="/speakers" element={<Speakers />} />
                <Route path="/team-productivity" element={<TeamProductivity />} />
                <Route path="/team" element={<TeamProductivity />} />
              </Routes>
            </ProtectedApp>
          </ProtectedRoute>
        }
      />
    </Routes>
  );
}

export default function App() {
  return (
    <AuthProvider>
      <AppContent />
    </AuthProvider>
  );
}
