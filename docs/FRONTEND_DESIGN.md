# MeetPilot Frontend — Design & Feature Analysis

## 1. Product Overview

MeetPilot is an AI-powered meeting assistant. A bot joins Google Meet calls, captures captions in real time, records audio, transcribes it with Whisper, generates AI summaries, and produces PDF reports. The frontend is the **control dashboard** — it lets a single user (the "CEO workflow") create meetings, monitor live sessions, browse history, and review summaries, transcripts, and captions.

The frontend is a **React 18 SPA** built with **Vite 5** and **React Router v6**. It has zero UI framework dependencies — every visual element is hand-styled with inline styles referencing CSS custom properties. The entire codebase is 14 files, ~1,570 lines.

---

## 2. Design Philosophy

### 2.1 Zero-Dependency UI

The most deliberate design decision is the **complete absence of a UI framework**. No Material UI, no Tailwind, no Bootstrap, no component library. This means:

- **Total visual control** — every pixel is intentional, no fighting a framework's opinions.
- **Tiny bundle** — only `react` and `react-router-dom` ship to the browser. No CSS framework overhead.
- **Co-located styles** — inline `style={{}}` objects sit next to the JSX they style. No context-switching between `.css` and `.jsx` files.
- **Trade-off accepted** — no pseudo-selectors (`:hover`, `:focus`), no media queries, no CSS cascading. These limitations are worked around with React state and DOM manipulation.

### 2.2 Dark-First, Data-Dense

The UI is exclusively dark-themed with no light mode. This is appropriate for a **monitoring dashboard** that may be open for hours. The design draws from developer-tool aesthetics (VS Code, Grafana, Linear):

- Near-black backgrounds with subtle surface layering (4 depth levels).
- Blue accent (`#3B82F6`) for primary actions and active states.
- Semantic colors (green/amber/red/gray) for status communication.
- Monospace font (`JetBrains Mono`) for all data: timestamps, durations, counts, IDs, badges.
- Sans-serif font (`Inter`) for UI chrome: headings, labels, buttons.

This dual-font strategy creates a clear **visual separation between interface and data** — the user instantly knows what's a label vs. a value.

### 2.3 Real-Time First

The dashboard is designed around the assumption that **things are happening right now**. Every page has some form of live updating:

- Sidebar shows active session count and backend health.
- Live page streams session state changes in real time.
- Meeting detail shows live captions as people speak.
- Green pulsing dots throughout the UI signal "connected and streaming."

This isn't a static CRUD app — it's a **mission control** interface.

### 2.4 Single-User, Local-First

The frontend is designed for one person running the system locally. There's no auth, no user switching, no role-based UI. The sidebar health indicator talks about "the backend" as a single entity. This simplifies the entire design — no login flows, no permission checks, no multi-tenant concerns.

---

## 3. Visual Design System

### 3.1 Color Architecture

The palette uses **23 CSS custom properties** organized into functional groups:

**Background layers** create depth through subtle luminance steps:
- `--bg` (#0F1117) → page canvas
- `--surface` (#161B27) → cards, sidebar
- `--surface2` (#1E2535) → inputs, table headers, chips
- `--surface3` (#242D40) → scrollbar thumb

Each step is ~3% lighter, creating a layered dark interface without harsh contrasts.

**Border tokens** use white at low opacity (8% and 14%), ensuring they adapt naturally to any surface color.

**Accent system** revolves around blue (#3B82F6):
- Full accent for primary buttons, active nav links.
- 12% opacity accent for backgrounds of active elements, badges, owner chips.
- 20% opacity reserved for hover states.

**Semantic colors** communicate meeting lifecycle:
- **Green** (#22C55E) — completed, online, positive sentiment.
- **Blue** (#3B82F6) — active, joining, transcribing, summarizing (processing states).
- **Cyan** (#38BDF8) — recording done (transitional info).
- **Amber** (#F59E0B) — pending, scheduled (waiting states).
- **Red** (#EF4444) — failed, errors, stop actions, negative sentiment.
- **Gray** (#8B95A5) — cancelled, neutral, muted.

### 3.2 Typography Strategy

| Role | Font | Weights | Where |
|------|------|---------|-------|
| UI chrome | Inter | 400, 500, 600 | Headings, labels, buttons, nav, body text |
| Data display | JetBrains Mono | 400, 500 | Timestamps, durations, IDs, badge text, stats, table data |

Base size is **14px** with **1.5 line-height**. Section headers use **11px uppercase** in monospace — a deliberate "label tape" aesthetic that clearly separates sections without large headings.

### 3.3 Spacing & Geometry

Two border-radius tokens: **8px** (inputs, buttons, small cards) and **12px** (large cards, panels). Consistent padding: **20px** inside cards, **24-28px** page margins, **12-16px** table cells. The overall feel is compact and information-dense without being cramped.

### 3.4 Motion & Animation

Two keyframe animations power the entire UI:
- **Pulse** (opacity 1→0.3→1) — used on status dots to indicate "alive/active." Applied to: active meeting states, SSE connection indicators, health indicator, live recording dot.
- **Blink** (opacity 0.2→1→0.2) — used on the three loading dots with staggered delays (0s, 0.2s, 0.4s).

Both are **opacity-only** animations — no transforms, no layout shifts. This keeps animations GPU-friendly and subtle. Transitions (150ms) are used on nav links, buttons, and inputs for color/border changes.

---

## 4. Layout & Navigation

### 4.1 Two-Column Shell

The app uses a **persistent two-column layout**: a fixed 220px sidebar and a scrollable main area. This never changes — every route renders inside the same shell. The sidebar is sticky (`position: sticky; top: 0`), so it stays visible as content scrolls.

### 4.2 Sidebar Design

The sidebar has three zones:

1. **Logo area** (top) — 🎙 emoji in a blue rounded square + "MeetPilot" brand + "AI Assistant" subtitle. Separated by a bottom border.
2. **Navigation** (middle, flex: 1) — three links: New Meeting, Live, Meetings. Each has a hand-coded SVG icon. Active link gets blue text on a blue-tinted background. The Live link shows a blue badge with the count of active sessions.
3. **Health footer** (bottom) — a colored dot + text. Green pulsing dot = backend online with session count. Red static dot = backend offline. Separated by a top border.

The sidebar icons are **custom SVGs** (17×17, stroke-based) — not from any icon library. Three icons: circle-plus (New Meeting), radio-waves (Live), calendar (Meetings).

### 4.3 Routing

Five routes, all client-side via React Router v6:

| Path | Purpose | Key Feature |
|------|---------|-------------|
| `/` | Redirect | → `/meetings` |
| `/new` | Create meeting | Form with start-now or schedule |
| `/live` | Live dashboard | Real-time session cards + upcoming table |
| `/meetings` | History | Searchable/filterable table |
| `/meetings/:id` | Detail | Summary, transcript, live captions |

Navigation is a mix of declarative (`<NavLink>` in sidebar) and programmatic (`useNavigate` for row clicks, post-submit redirects). The `:id` param in MeetingDetail extracts the session ID from the URL.

---

## 5. Feature Analysis

### 5.1 Meeting Creation (NewMeeting page)

**What it does:** Lets the user create a new meeting — either start a bot immediately or schedule it for a future time.

**Design decisions:**
- **Two-column form grid** — name and URL side by side, then start time and duration side by side. Efficient use of horizontal space.
- **Language dropdown** — fetched dynamically from the backend (`/config/languages`), supporting auto-detect, Bangla, English, and mixed. This means language options are server-controlled and can be extended without frontend changes.
- **Smart redirect** — after successful creation, waits 1.4s (showing a success banner) then navigates to `/live` if the meeting started immediately, or `/meetings` if it was scheduled. The user sees confirmation before being moved.
- **Validation** — only title and URL are required. Duration defaults to 60 minutes. Start time defaults to "now" if empty.
- **No URL validation** — the frontend trusts whatever URL the user provides. Backend validation would catch invalid Meet URLs.

### 5.2 Live Session Monitoring (Live page)

**What it does:** Shows all currently active meeting sessions in a responsive card grid, plus a table of upcoming scheduled meetings.

**Design decisions:**
- **Dual real-time strategy** — both SSE (push) and polling (pull) run simultaneously. SSE provides instant updates on state changes; polling every 10s ensures data freshness even if SSE drops. This is a **reliability-first** approach.
- **Card-based layout** — each live session gets its own card with a stats grid (Now/Peak/Captions), participant chips, and a stop button. CSS Grid with `auto-fill, minmax(300px, 1fr)` makes it responsive to window width without media queries.
- **Visual hierarchy for urgency** — active sessions get a blue border highlight. The page header shows a green "LIVE" indicator when SSE is connected. This gives instant visual feedback about system connectivity.
- **Stop with confirmation** — the stop button triggers a native `confirm()` dialog. Simple, effective, no custom modal needed.
- **Upcoming section** — separated by a labeled divider ("SCHEDULED / UPCOMING"), displayed as a clean table with monospace data columns. Polled every 30s (less urgent than live data).
- **Empty states** — "No active sessions" with an emoji and helpful subtitle when nothing is running. Prevents a confusing blank page.

### 5.3 Meeting History & Search (Meetings page)

**What it does:** Displays all past and present meetings in a searchable, filterable table.

**Design decisions:**
- **Debounced search (350ms)** — typing in the search box doesn't fire a request on every keystroke. A `setTimeout`/`clearTimeout` pattern waits 350ms after the last keystroke before querying. This prevents API spam during fast typing.
- **Smart API routing** — when no filters are active, calls `/meetings` (fast path). When filters exist, calls `/meetings/search?params`. This avoids unnecessary query parsing on the backend for the common case.
- **Date range filtering** — two native `<input type="date">` fields with a "→" separator. Converts to ISO strings for the API. The "to" date gets `T23:59:59` appended to include the entire end day.
- **Clear filters button** — one click resets all three filters (name, date from, date to) and re-fetches.
- **Row click navigation** — clicking any row navigates to the detail page. Cursor changes to pointer on hover.
- **DOM-manipulated hover** — row hover highlighting is done via `onMouseEnter`/`onMouseLeave` directly changing `td.style.background`. This is a workaround for inline styles not supporting `:hover`. It's pragmatic but breaks React's declarative model.
- **Session ID subtitle** — each title row shows the session ID below the title in small monospace text. Useful for debugging/support but visually de-emphasized.
- **Participant chips with overflow** — shows up to 3 participant names, then "+N" for the rest. Keeps the table compact regardless of participant count.
- **Error display** — if a meeting has an error, it appears below the StateBadge in red. Errors are visible in the list without opening the detail page.

### 5.4 Meeting Detail (MeetingDetail page)

**What it does:** The most feature-rich page. Shows everything about a single meeting: metadata, AI-generated summary, full transcript, and live captions.

**Design decisions:**

**Header card** — a single card consolidates all meeting metadata: title, state badge, SSE streaming indicator, quick summary button, PDF download link, date, duration, language, participant count (with peak), join URL link, and participant chips. This is the "at a glance" zone — everything a user needs to know before diving into tabs.

**Three-tab system** — Summary, Transcript, Captions. Only one tab renders at a time. The active tab has a blue bottom border (2px) and blue text. Tabs use a simple click handler, not a routing library.

**Summary tab** — renders the AI-generated meeting summary in structured sections:
- **Overview** — displayed in a blockquote-style box with a blue left border. Visually distinct from other sections.
- **Sentiment badge** — colored pill showing positive (green), negative (red), neutral (gray), or mixed (amber).
- **Key points, Decisions, Risks, Next steps** — rendered as bulleted lists with accent-colored `›` markers. Sections are separated by subtle bottom borders between items.
- **Action items** — rendered as a proper table with Task, Owner, and Due columns. Owner is shown as a blue chip, due date as an amber chip. Empty cells show an em-dash.
- **Quick summary fallback** — if no full summary exists but a quick summary (generated from captions) does, it's shown with an info banner explaining it's a preview. This is a graceful degradation pattern.

**Transcript tab** — lazy-loaded on first tab open. Shows language, duration, and segment count in a header. Each segment has a timestamp range (MM:SS format), speaker name, and text. Timestamps and speakers use monospace font for alignment.

**Captions tab** — the real-time feature. While the meeting is live and the captions tab is open:
- Polls captions every 4 seconds.
- Listens for SSE-driven custom DOM events for instant refresh (bypasses the 4s delay).
- Shows a red pulsing dot + "LIVE" label + line count.
- Each caption line shows speaker (blue, left-aligned) and text.
- When the meeting ends, polling stops and the page fetches final meeting data.

**SSE integration** — the detail page subscribes to a per-session SSE stream. On `state_change`, it re-fetches meeting metadata. On `heartbeat` with increased caption count, it dispatches a custom DOM event (`sse-caption-update`) that the captions polling effect listens to. This is a **bridge pattern** — SSE pushes trigger immediate polls without coupling the SSE handler directly to the caption state.

**Quick summary button** — in the header, generates an AI summary from live captions on demand. Shows a loading state ("Generating…") and displays the result in the Summary tab. This is the "urgent" feature — get a summary now from whatever captions exist, don't wait for the full Whisper transcript.

**PDF download** — an `<a>` tag that opens the report PDF in a new tab. The PDF is generated on demand by the backend if it doesn't already exist.

---

## 6. Real-Time Architecture Analysis

### 6.1 Hybrid Push/Pull Strategy

The frontend doesn't rely on a single real-time mechanism. It uses **both SSE and polling** simultaneously, which is a deliberate reliability choice:

- **SSE (push)** — instant updates when things change. Used for state transitions and heartbeat data. Two streams: per-session (detail page) and global (live page).
- **Polling (pull)** — periodic data refresh as a safety net. Different intervals for different urgency levels: 4s (captions), 10s (live sessions), 15s (health, badge count), 30s (upcoming meetings).

If SSE drops (network hiccup, server restart), polling keeps the UI fresh. If polling is slow (30s for upcoming), SSE provides instant updates when a state change occurs.

### 6.2 Connection Awareness

The UI **shows its own connectivity state**. Green pulsing dots appear next to "LIVE" labels and "streaming" indicators when SSE is connected. When SSE disconnects, these indicators disappear. The user always knows whether they're seeing live data or potentially stale data.

### 6.3 The SSE-Polling Bridge

The most interesting real-time pattern is in MeetingDetail. The SSE handler and the caption polling system communicate through a **custom DOM event** (`sse-caption-update`):

1. SSE receives a heartbeat with increased caption count.
2. SSE handler dispatches `new CustomEvent('sse-caption-update')` on `window`.
3. The captions polling `useEffect` has a `window.addEventListener` for this event.
4. Listener triggers an immediate caption fetch, bypassing the 4s polling timer.

This decouples the SSE handler from the caption state management. The SSE handler doesn't need to know about React state or the polling timer — it just fires a DOM event. The polling effect listens for it independently.

### 6.4 Callback Stability Pattern

The `useEventStream` hook uses a **callback ref pattern** to avoid re-subscribing the EventSource when the callback changes. The callback is stored in a `useRef` that's updated every render, but the `useEffect` only depends on `[url]`. This means the SSE connection stays open as long as the URL doesn't change, even if the parent component re-renders with a new callback function.

---

## 7. Component Architecture Analysis

### 7.1 Primitive-First Design

Instead of using a component library, the project defines **12 reusable UI primitives** in a single `UI.jsx` file. These are the building blocks every page composes:

| Primitive | Purpose | Key Design Choice |
|-----------|---------|-------------------|
| StateBadge | Meeting lifecycle pill | 11 states, pulse animation on active states |
| Button | Actions | 3 variants (primary/ghost/danger), 2 sizes |
| Card | Container | Surface + border + radius |
| Loading | Async feedback | 3 staggered animated dots |
| EmptyState | No-data placeholder | Icon + title + subtitle + action slot |
| ErrorBanner | Error display | Red-tinted, dismissible by null message |
| SuccessBanner | Success display | Green-tinted, dismissible by null message |
| ParticipantChips | People display | Max N chips with +overflow |
| FormField | Label + input + hint | Uppercase label, required asterisk |
| Input | Text input | React-managed focus ring |
| Select | Dropdown | React-managed focus ring |

This is a **design-system-in-a-file** approach. All primitives share the same design tokens, ensuring visual consistency. Adding a new page means composing existing primitives — no new styles needed for basic UI elements.

### 7.2 StateBadge as the Central Status Communicator

The StateBadge is the most information-dense component. It maps **11 meeting states** to 5 color categories:

- **Blue** (5 states: active, joining, leaving, transcribing, summarizing) — the meeting is being processed.
- **Green** (1 state: completed) — done successfully.
- **Amber** (2 states: pending, scheduled) — waiting to start.
- **Red** (1 state: failed) — something went wrong.
- **Gray** (1 state: cancelled) — intentionally stopped.
- **Cyan** (1 state: recording_done) — audio captured, next stage pending.

States that involve active processing (active, joining, transcribing, summarizing) get a **pulsing dot** — the animation signals "work in progress" without any text.

### 7.3 Focus Ring Workaround

Since inline styles can't use CSS `:focus`, the Input and Select components use a **React state workaround**: `useState(false)` tracks focus, `onFocus`/`onBlur` toggle it, and the border color changes conditionally. This creates a blue accent border on focus — functionally identical to a CSS focus ring but implemented entirely in React.

### 7.4 Hover Workaround

The Meetings table uses **direct DOM manipulation** for row hover: `onMouseEnter` changes all `<td>` backgrounds to `var(--surface2)`, `onMouseLeave` resets them. This is pragmatic but the least "React-like" pattern in the codebase — it bypasses the virtual DOM.

---

## 8. API Integration Analysis

### 8.1 Centralized Client

All API communication flows through a single `api.js` module with **22 endpoint methods** built on a shared `request()` function. This provides:

- **Single point of configuration** — base URL, headers, error handling all in one place.
- **Consistent error handling** — non-OK responses throw `Error(status: text)`.
- **SSE URL helpers** — `eventsUrl()` and `allEventsUrl()` return raw URL strings for `EventSource`, bypassing the fetch wrapper.

### 8.2 Environment-Based Configuration

The API base URL comes from `VITE_API_URL` environment variable, defaulting to `http://localhost:8000`. In development, Vite's proxy rewrites `/api/*` requests to the backend, avoiding CORS issues. In production, the frontend talks directly to the backend (CORS is configured with `allow_origins=["*"]`).

---

## 9. Strengths of the Current Design

1. **Extremely lightweight** — 2 runtime dependencies, no CSS framework, ~1,570 lines total. Fast to load, fast to build, easy to understand.
2. **Real-time reliability** — the hybrid SSE + polling approach means the UI always shows reasonably fresh data, even when one mechanism fails.
3. **Connection transparency** — the user always knows if they're seeing live data (green dots) or potentially stale data (no indicator).
4. **Consistent visual language** — the design token system ensures every element looks like it belongs. No style inconsistencies from mixing frameworks.
5. **Graceful degradation** — quick summaries when full summaries aren't ready, empty states instead of blank pages, error messages with context.
6. **Information density** — the dark theme + monospace data + compact spacing creates a dashboard that shows a lot of information without feeling cluttered.
7. **Lazy loading** — transcripts are only fetched when the tab is opened. Captions only poll when the tab is active and the meeting is live. This avoids unnecessary API calls.

---

## 10. Design Limitations & Risks

1. **Not responsive** — no media queries, no mobile layout. The 220px sidebar + flex main area assumes a desktop viewport. On mobile, the sidebar would consume most of the screen.
2. **No accessibility framework** — no ARIA labels, no focus trapping, no keyboard navigation beyond native browser defaults. The custom focus rings are visual only.
3. **No error boundaries** — React error boundaries aren't implemented. An unhandled render error would crash the entire app.
4. **DOM manipulation for hover** — breaks React's declarative model. Could cause issues with concurrent rendering or strict mode double-renders.
5. **No pagination** — the Meetings page loads all meetings at once. This works for dozens of meetings but won't scale to thousands.
6. **No optimistic updates** — all state changes wait for server confirmation. The stop button, for example, shows no immediate feedback beyond the confirm dialog.
7. **No offline support** — if the backend goes down, the UI shows error states but doesn't cache any data for offline viewing.
8. **Hardcoded intervals** — polling intervals (4s, 10s, 15s, 30s) are hardcoded. No adaptive polling based on network conditions or user activity.
9. **No internationalization** — all UI text is hardcoded in English. The Bangla support is only for meeting content (transcripts/summaries), not the UI itself.
10. **Single-user assumption** — no authentication, no multi-user awareness. If two people open the dashboard simultaneously, they see the same data but have no awareness of each other.

---

## 11. Feature Completeness Summary

| Feature | Status | Notes |
|---------|--------|-------|
| Create meeting (start now) | Complete | Form → API → redirect to Live |
| Schedule meeting (future) | Complete | Form → API → redirect to Meetings |
| Language selection | Complete | Auto-detect, Bangla, English, Mixed |
| Live session cards | Complete | Real-time stats, participants, stop |
| Upcoming meetings table | Complete | 30s polling |
| Meeting search | Complete | Debounced name search |
| Date range filtering | Complete | From/to date inputs |
| Meeting metadata display | Complete | Header card with all fields |
| AI summary display | Complete | Overview, key points, decisions, actions, risks, next steps |
| Sentiment display | Complete | 4 sentiment states |
| Quick summary (on-demand) | Complete | Generate from captions, fallback preview |
| Transcript display | Complete | Lazy-loaded, timestamped segments |
| Live captions | Complete | 4s polling + SSE bridge for instant refresh |
| PDF report download | Complete | On-demand generation |
| Stop session | Complete | With confirmation dialog |
| Backend health monitoring | Complete | 15s polling, green/red indicator |
| SSE connection indicators | Complete | Green pulsing dots when connected |
| State badge system | Complete | 11 states, 5 color categories, pulse animation |
| Participant display | Complete | Chips with overflow |
| Empty states | Complete | Icon + title + subtitle for all empty scenarios |
| Error display | Complete | Banners, inline errors, error states |

---

## 12. Key Metrics

| Metric | Value |
|--------|-------|
| Source files | 14 |
| Total lines | ~1,570 |
| Runtime dependencies | 2 |
| CSS custom properties | 23 |
| UI primitives | 12 |
| Custom hooks | 3 |
| Pages | 4 |
| API methods | 22 |
| Meeting states | 11 |
| SSE streams | 2 (per-session + global) |
| Polling intervals | 5 (4s–30s) |
