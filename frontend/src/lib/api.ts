import type {
  Meeting,
  MeetingRow,
  MeetingSummary,
  Transcript,
  CaptionEntry,
  LiveSession,
  ScheduledMeeting,
  LanguageOption,
  DashboardStats,
  ActivityEvent,
  RecentReport,
  CreateMeetingRequest,
  AnalyticsOverview,
  SentimentTrend,
  ActionItemEntry,
  ReportEntry,
  InsightsResponse,
  GeneratedInsight,
  SpeakerAnalytics,
  TeamProductivity,
  AuthResponse,
  SignupRequest,
  LoginRequest,
  CaptionInsights,
} from '@/types';
import { config } from '@/config';

const BASE = config.apiUrl;

const getAuthToken = (): string | null => {
  return localStorage.getItem('auth_token');
};

const setAuthToken = (token: string): void => {
  localStorage.setItem('auth_token', token);
};

const removeAuthToken = (): void => {
  localStorage.removeItem('auth_token');
};

async function request<T>(path: string, opts: RequestInit = {}): Promise<T> {
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
  };
  
  const token = getAuthToken();
  if (token) {
    headers['Authorization'] = `Bearer ${token}`;
  }
  
  const res = await fetch(BASE + path, {
    headers,
    ...opts,
  });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(`${res.status}: ${text}`);
  }
  return res.json() as Promise<T>;
}

async function downloadFile(path: string, filename: string) {
  const headers: Record<string, string> = {};
  
  const token = getAuthToken();
  if (token) {
    headers['Authorization'] = `Bearer ${token}`;
  }
  
  const res = await fetch(BASE + path, {
    headers,
  });
  
  if (!res.ok) {
    const text = await res.text();
    throw new Error(`${res.status}: ${text}`);
  }
  
  const blob = await res.blob();
  const url = window.URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  window.URL.revokeObjectURL(url);
}

export const api = {
  base: BASE,
  getAuthToken,
  setAuthToken,
  removeAuthToken,

  // ── Auth ───────────────────────────────────────────────────────
  signup: (body: SignupRequest) =>
    request<AuthResponse>('/auth/signup', {
      method: 'POST',
      body: JSON.stringify(body),
    }),

  login: (body: LoginRequest) =>
    request<AuthResponse>('/auth/login', {
      method: 'POST',
      body: JSON.stringify(body),
    }),

  eventToken: () =>
    request<{ token: string; token_type: 'event'; expires_in_seconds: number }>('/auth/event-token'),

  // ── SSE URLs (for EventSource, not fetch) ────────────────────
  eventsUrl: (sessionId: string): string =>
    `${BASE}/sessions/${sessionId}/events`,
  allEventsUrl: (): string =>
    `${BASE}/sessions/events`,

  // ── Health ───────────────────────────────────────────────────
  health: () =>
    request<{ status: string; active_sessions: number }>('/health'),

  languages: () =>
    request<{ languages: LanguageOption[]; default: string }>('/config/languages'),

  // ── Meetings ─────────────────────────────────────────────────
  createMeeting: (body: CreateMeetingRequest) =>
    request<{ session_id: string; title: string; mode: 'started' | 'scheduled' }>(
      '/meetings',
      { method: 'POST', body: JSON.stringify(body) }
    ),

  bulkCreate: (meetings: CreateMeetingRequest[]) =>
    request<{ created: Array<{ session_id: string; title: string; mode: string }>; count: number }>(
      '/meetings/bulk',
      { method: 'POST', body: JSON.stringify({ meetings }) }
    ),

  meetings: () =>
    request<{ meetings: MeetingRow[]; count: number }>('/meetings'),

  searchMeetings: (params: URLSearchParams) =>
    request<{ meetings: MeetingRow[]; count: number }>(`/meetings/search?${params}`),

  upcoming: () =>
    request<{ meetings: ScheduledMeeting[] }>('/meetings/upcoming'),

  meeting: (id: string) =>
    request<Meeting>(`/meetings/${id}`),

  transcript: (id: string) =>
    request<Transcript>(`/meetings/${id}/transcript`),

  captions: (id: string) =>
    request<{ captions: CaptionEntry[]; live: boolean }>(`/meetings/${id}/captions`),

  captionInsights: (id: string) =>
    request<CaptionInsights>(`/meetings/${id}/caption-insights`),

  summary: (id: string) =>
    request<MeetingSummary>(`/meetings/${id}/summary`),

  quickSummary: (id: string) =>
    request<{ summary: MeetingSummary; source: string; caption_lines: number }>(
      `/meetings/${id}/quick-summary`,
      { method: 'POST' }
    ),

  getQuickSummary: (id: string) =>
    request<MeetingSummary>(`/meetings/${id}/quick-summary`),

  downloadReport: (id: string) =>
    downloadFile(`/meetings/${id}/report.pdf`, `meeting-report-${id}.pdf`),

  downloadAudio: (id: string) =>
    downloadFile(`/meetings/${id}/audio`, `meeting-audio-${id}.wav`),

  downloadMarkdown: (id: string) =>
    downloadFile(`/meetings/${id}/report-md`, `meeting-report-${id}.md`),

  downloadAttendance: (id: string) =>
    downloadFile(`/meetings/${id}/attendance.xlsx`, `attendance-${id}.xlsx`),

  reportUrl: (id: string): string =>
    `${BASE}/meetings/${id}/report.pdf`,

  // ── Sessions ─────────────────────────────────────────────────
  liveSessions: () =>
    request<{ sessions: LiveSession[] }>('/sessions/live'),

  stopSession: (id: string) =>
    request<{ session_id: string; stopping: boolean }>(`/sessions/${id}/stop`, {
      method: 'POST',
    }),

  // ── Dashboard ────────────────────────────────────────────────
  dashboardStats: () =>
    request<DashboardStats>('/dashboard/stats'),

  dashboardActivity: () =>
    request<{ events: ActivityEvent[] }>('/dashboard/activity'),

  dashboardRecentReports: () =>
    request<{ reports: RecentReport[] }>('/dashboard/recent-reports'),

  // ── Analytics (Phase 2) ──────────────────────────────────────
  analyticsOverview: () =>
    request<AnalyticsOverview>('/analytics/overview'),

  sentimentTrend: () =>
    request<{ trend: SentimentTrend[] }>('/analytics/sentiment-trend'),

  // ── Action Items (Phase 2) ───────────────────────────────────
  actionItems: () =>
    request<{ items: ActionItemEntry[]; total: number; pending: number; done: number }>('/action-items'),

  updateActionItem: (sessionId: string, index: number, status: 'pending' | 'done') =>
    request<{ session_id: string; index: number; description: string; status: string }>(
      `/action-items/${sessionId}/${index}`,
      { method: 'PATCH', body: JSON.stringify({ status }) }
    ),

  // ── Reports (Phase 2) ───────────────────────────────────────
  reports: () =>
    request<{ reports: ReportEntry[]; count: number }>('/reports'),

  // ── AI Insights (Phase 3) ───────────────────────────────────
  insights: () =>
    request<InsightsResponse>('/insights'),

  generateInsight: () =>
    request<GeneratedInsight>('/insights/generate'),

  // ── Speaker Analytics (Phase 3) ─────────────────────────────
  speakerAnalytics: () =>
    request<SpeakerAnalytics>('/speakers/analytics'),

  // ── Team Productivity (Phase 3) ─────────────────────────────
  teamProductivity: () =>
    request<TeamProductivity>('/team/productivity'),
};
