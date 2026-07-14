// ── Enums ──────────────────────────────────────────────────────
export type SessionState =
  | 'pending'
  | 'joining'
  | 'active'
  | 'leaving'
  | 'recording_done'
  | 'transcribing'
  | 'summarizing'
  | 'completed'
  | 'failed'
  | 'cancelled';

export type Sentiment = 'positive' | 'negative' | 'neutral' | 'mixed';

// ── Domain Models ──────────────────────────────────────────────
export interface ActionItem {
  description: string;
  owner?: string | null;
  due?: string | null;
  status?: string | null;
}

export interface MeetingSummary {
  session_id: string;
  overview: string;
  key_points: string[];
  decisions: string[];
  action_items: ActionItem[];
  risks: string[];
  next_steps: string[];
  sentiment: Sentiment | null;
  generated_at: string;
}

export interface TranscriptSegment {
  start: number;
  end: number;
  text: string;
  speaker?: string | null;
}

export interface Transcript {
  language?: string | null;
  duration: number;
  segments: TranscriptSegment[];
}

export interface CaptionEntry {
  speaker: string;
  text: string;
  timestamp: string;
}

export interface MeetingMetadata {
  session_id: string;
  title: string;
  meet_url: string;
  language: string | null;
  scheduled_start: string | null;
  actual_start: string | null;
  actual_end: string | null;
  duration_seconds: number;
  unique_participants: string[];
  peak_participant_count: number;
  state: SessionState;
  error: string | null;
}

export interface Meeting {
  metadata: MeetingMetadata;
  summary: MeetingSummary | null;
  live: boolean;
}

// ── List/Search Row ────────────────────────────────────────────
export interface MeetingRow {
  session_id: string;
  title: string;
  meet_url: string;
  date: string | null;
  duration_seconds: number;
  participants: string[];
  state: SessionState;
  error: string | null;
}

// ── Live Session ───────────────────────────────────────────────
export interface LiveSession {
  session_id: string;
  title: string;
  state: SessionState;
  participants: string[];
  peak_participants: number;
  captions: number;
  error: string | null;
}

// ── Dashboard ──────────────────────────────────────────────────
export interface DashboardStats {
  meetings_today: number;
  hours_recorded: number;
  summaries_generated: number;
  action_items_pending: number;
  active_now: number;
  scheduled_today: number;
  completed_this_week: number;
  avg_sentiment: string | null;
  success_rate: number;
}

export interface ActivityEvent {
  session_id: string;
  title: string;
  event: string;
  timestamp: string;
  state: string;
}

export interface RecentReport {
  session_id: string;
  title: string;
  date: string | null;
  sentiment: Sentiment | null;
  overview_preview: string;
}

// ── Scheduled ──────────────────────────────────────────────────
export interface ScheduledMeeting {
  id: string;
  title: string;
  meet_url: string;
  start_time: string;
  duration_minutes: number;
  spoken_language?: string | null;
  transcript_source?: string | null;
  report_language?: string | null;
  caption_translation_language?: string | null;
  user_id?: number | null;
}

// ── Language Config ────────────────────────────────────────────
export interface LanguageOption {
  code: string;
  label: string;
  label_bn?: string;
}

// ── SSE Events ─────────────────────────────────────────────────
export interface SSEEvent {
  session_id: string;
  type: 'state_change' | 'heartbeat';
  data: Record<string, unknown>;
  timestamp: number;
}

// ── Create Meeting ─────────────────────────────────────────────
export type SpokenLanguage = 'bn' | 'en';
export type TranscriptSource = 'captions_first' | 'whisper_first' | 'captions_only';
// "auto" (follow the meeting's language) or any language code the backend
// supports (see backend/app/infrastructure/utils/language.py LANGUAGE_NAMES,
// exposed via GET /config/languages). Kept as a plain string instead of a
// narrow union so new languages don't require a frontend type change.
export type ReportLanguage = string;

export interface CreateMeetingRequest {
  title: string;
  meet_url: string;
  start_time?: string | null;
  duration_minutes?: number;
  spoken_language: SpokenLanguage;
  transcript_source: TranscriptSource;
  report_language: ReportLanguage;
}

// ── Analytics (Phase 2) ────────────────────────────────────────
export interface MonthlyTrend {
  month: string;
  count: number;
  hours: number;
}

export interface SentimentTrend {
  month: string;
  positive: number;
  negative: number;
  neutral: number;
  mixed: number;
}

export interface TopParticipant {
  name: string;
  appearances: number;
}

export interface AnalyticsOverview {
  period: { from: string; to: string };
  total_meetings: number;
  completed: number;
  failed: number;
  total_hours: number;
  avg_duration_minutes: number;
  avg_participants: number;
  meetings_by_state: Record<string, number>;
  monthly_trend: MonthlyTrend[];
  sentiment_distribution: Record<string, number>;
  top_participants: TopParticipant[];
}

// ── Action Items (Phase 2) ─────────────────────────────────────
export interface ActionItemEntry {
  session_id: string;
  meeting_title: string;
  meeting_date: string | null;
  index: number;
  description: string;
  owner: string | null;
  due: string | null;
  status: 'pending' | 'done';
}

// ── Reports (Phase 2) ──────────────────────────────────────────
export interface ReportEntry {
  session_id: string;
  title: string;
  date: string | null;
  state: string;
  has_summary: boolean;
  has_transcript: boolean;
  has_report: boolean;
  overview_preview: string;
  sentiment: Sentiment | null;
}

// ── AI Insights (Phase 3) ─────────────────────────────────────
export type InsightSeverity = 'critical' | 'warning' | 'info';
export type InsightCategory = 'overdue' | 'risk' | 'trend' | 'pattern' | 'blocker';

export interface Insight {
  category: InsightCategory;
  title: string;
  description: string;
  severity: InsightSeverity;
  meeting_refs: string[];
  date: string;
}

export interface InsightsResponse {
  insights: Insight[];
  generated_at: string;
  summary: string;
  total_meetings_analyzed: number;
}

export interface GeneratedInsight {
  generated_summary: string;
  meetings_analyzed: number;
  source: 'llm' | 'rule_based' | 'none';
}

// ── Speaker Analytics (Phase 3) ───────────────────────────────
export interface SpeakerMetric {
  name: string;
  total_speaking_seconds: number;
  appearances: number;
  avg_sentiment: Sentiment | null;
  meetings: string[];
}

export interface SpeakerDistribution {
  name: string;
  seconds: number;
  percentage: number;
}

export interface SpeakerAnalytics {
  speakers: SpeakerMetric[];
  top_speakers: SpeakerMetric[];
  distribution: SpeakerDistribution[];
  total_speakers: number;
  total_speaking_seconds: number;
}

// ── Team Productivity (Phase 3) ───────────────────────────────
export interface WeeklyMeetingTrend {
  week: string;
  meetings: number;
  completed: number;
  hours: number;
}

export interface MonthlyActionItems {
  month: string;
  pending: number;
  done: number;
}

export interface TeamProductivity {
  completion_rate: number;
  action_completion_rate: number;
  meetings_per_week: number;
  avg_attendees: number;
  decision_velocity: number;
  total_meetings: number;
  completed: number;
  failed: number;
  total_action_items: number;
  done_action_items: number;
  pending_action_items: number;
  total_risks: number;
  total_decisions: number;
  sentiment_health: number;
  efficiency_score: number;
  weekly_trend: WeeklyMeetingTrend[];
  monthly_action_items: MonthlyActionItems[];
}

// ── Caption Insights (Phase 6) ─────────────────────────────────
export interface CaptionPreview {
  text: string;
  timestamp: string | null;
}

export interface CaptionSpeakerStat {
  name: string;
  text_length: number;
  caption_count: number;
  text_percentage: number;
  caption_percentage: number;
  caption_preview: CaptionPreview[];
}

export interface CaptionDistributionItem {
  name: string;
  text_length: number;
  caption_count: number;
  percentage: number;
}

export interface CaptionInsights {
  session_id: string;
  total_captions: number;
  total_text_length: number;
  speakers: CaptionSpeakerStat[];
  distribution: CaptionDistributionItem[];
  top_speaker: CaptionSpeakerStat | null;
}

// ── Auth Types ────────────────────────────────────────────────
export interface User {
  user_id: number;
  full_name: string;
  employee_id: string;
  email: string;
  department?: string | null;
  designation?: string | null;
  created_at: string;
}

export interface AuthResponse {
  success: boolean;
  message?: string | null;
  token?: string | null;
  user?: User | null;
}

export interface SignupRequest {
  full_name: string;
  employee_id: string;
  email: string;
  department?: string | null;
  designation?: string | null;
}

export interface LoginRequest {
  employee_id: string;
  password: string;
}