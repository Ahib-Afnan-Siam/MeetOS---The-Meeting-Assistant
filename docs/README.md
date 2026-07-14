# MeetPilot — Meeting AI Assistant

An automated, multi-session meeting assistant for **Google Meet** and **Microsoft Teams**. It autonomously joins meetings via Playwright, records audio, tracks participants, captures live captions, transcribes with Whisper, generates AI-powered management summaries (with PDF reports), and exposes everything through a FastAPI + React dashboard. Multiple meetings run in parallel, each fully isolated.

## New Features (Latest Update)

- ✅ **Full Authentication System**: JWT-based auth with HRIS integration (optional)
- ✅ **React + TypeScript Dashboard**: Modern, responsive UI with Tailwind CSS
- ✅ **Additional Pages**: Calendar, Analytics, Reports, Action Items, Insights, Speakers, Team Productivity
- ✅ **User Signup/Login**: Secure authentication flow
- ✅ **Watchdog System**: Monitors pipeline stages for stalls
- ✅ **Structured Directory Layout**: Properly organized backend/frontend structure

---

## End-to-End Pipeline

```
meetings.json / POST /meetings
        │
        ▼
  MeetingScheduler ──(at start_time)──▶ MeetingManager ──▶ Session (isolated)
                                                              │
                  ┌───────────────────────────────────────────┘
                  ▼
          PlaywrightBot: launch Chrome → navigate → detect platform (Meet/Teams)
                          → mute mic/cam → "Join now" (platform-specific flow)
                          → wait_until_admitted (lobby polling)
                          → turn_on_captions
                  │
                  ▼  (3 concurrent async tasks)
          ┌───────────────┬──────────────────┬─────────────────┐
          │               │                  │                 │
   ParticipantTracker  CaptionListener  AudioRecorder      (wait loop)
   (People panel,      (DOM scraping,   (PyAudio,          10s poll:
    5s poll, diff)      debounce)        16kHz WAV)         - stop requested?
                                                           - still in call?
                                                           - max duration?
                  │
                  ▼  (meeting ends → graceful teardown)
          Leave call → stop recorder/captions/tracker → persist live artifacts
                  │
                  ▼
          WhisperService: audio.wav → transcript (thread pool, off event loop)
                  │             ↳ fallback: live captions if Whisper returns empty
                  ▼
          SummaryService: transcript → structured JSON (DeepSeek LLM)
                  │         ↳ short meetings: single-pass
                  │         ↳ long meetings: map-reduce (chunk → notes → merge)
                  ▼
          Report output: summary.json + report.md + report.pdf (HTML→Chrome print)
                  │
                  ▼
          FileService: upload audio/report.md/report.pdf to DigitalOcean Spaces
                  │
                  ▼
          Oracle 26ai: store metadata (meetings/participants/captions/transcripts/ai_artifacts/meeting_files)
                  │
                  ▼
          Dashboard API serves everything (file downloads redirect to Spaces presigned URLs)
```

---

## Architecture

### Core Principles

- **Per-session isolation** — Each `Session` owns its own browser context, audio recorder, collectors, output directory, and logger. Zero shared state between meetings.
- **Bounded concurrency** — `asyncio.Semaphore(MAX_CONCURRENT_SESSIONS)` gates parallel sessions. Extra meetings queue until a slot opens.
- **Non-blocking** — CPU-bound Whisper runs in a thread pool via `run_blocking()`. All network I/O is async. One slow meeting never starves others.
- **Fail-closed** — Sessions catch all exceptions internally, transition to `FAILED`, and never crash the manager.
- **Storage abstraction** — Everything persists through the `StorageBackend` ABC. Swapping file → Redis → Oracle 26ai is a config change.
- **Hybrid storage** — Metadata stays in Oracle 26ai, while large files (audio, reports) are stored in DigitalOcean Spaces (S3-compatible) for scalability.

### Module Map

```
backend/main.py                  Entry point: wires Settings → Manager → Scheduler → FastAPI → Uvicorn
backend/app/infrastructure/config.py  Pydantic Settings (all env vars, cached singleton)

backend/app/infrastructure/auth/google_auth.py  One-time interactive Google login (real Chrome profile)
backend/app/services/automation/playwright_bot.py   Google Meet + Microsoft Teams join/leave/stealth (3 browser connect modes)

backend/app/core/sessions/session.py  Isolated per-meeting pipeline orchestrator (state machine)
backend/app/core/manager/meeting_manager.py  Multi-session controller (semaphore-gated asyncio tasks)
backend/app/core/scheduler/meeting_scheduler.py  Async time-based queue (5s tick loop)

backend/app/services/tracker/participant_tracker.py  DOM-based join/leave tracking with hardened name filtering
backend/app/services/captions/caption_listener.py    Live caption scraper with debounce de-duplication
backend/app/services/recorder/audio_recorder.py      PyAudio WAV recorder (background thread)
backend/app/services/metadata/metadata_collector.py  Aggregates timing, participants, state

backend/app/services/transcriber/whisper_service.py  Whisper transcription (faster-whisper / openai-whisper)
backend/app/services/summary/summary_service.py      LLM summaries (single-pass + map-reduce for long meetings)
backend/app/services/summary/report_builder.py       Markdown management report (report.md)
backend/app/services/llm/deepseek_service.py         Async OpenAI-compatible chat completions client (httpx)

backend/app/services/report/report_service.py        PDF reports (HTML → Chrome print, reportlab fallback)
scripts/retranscribe.py                              CLI: re-process a recorded meeting offline
scripts/migrate_files_to_spaces.py                   CLI: one-time migration of local files to DigitalOcean Spaces

backend/app/services/file_service.py                 Central file service layer for DigitalOcean Spaces operations
                                                       • upload_artifact()
                                                       • get_download_url()
                                                       • delete_artifact()

backend/app/api/dashboard_api.py                     FastAPI REST API (create, monitor, browse, read, search, delete)

backend/app/infrastructure/storage/base.py           StorageBackend ABC + factory
backend/app/infrastructure/storage/object_storage.py ObjectStorageProvider ABC
backend/app/infrastructure/storage/digitalocean_spaces.py  DigitalOcean Spaces implementation using boto3
backend/app/infrastructure/storage/file_storage.py   File backend: JSON/TXT files per meeting (atomic writes)
backend/app/infrastructure/storage/redis_storage.py  Redis backend (stub)
backend/app/infrastructure/storage/oracle_storage.py Oracle 26ai backend (full implementation)

backend/app/infrastructure/utils/models.py           Shared Pydantic models (ScheduledMeeting, Transcript, MeetingSummary, etc.)
backend/app/infrastructure/utils/language.py         Language resolution (auto-detect → report language → LLM instruction)
backend/app/infrastructure/utils/helpers.py          JSON I/O, session IDs, run_blocking()
backend/app/infrastructure/utils/logger.py           Logging (plain + structured JSON), session-scoped LoggerAdapter
```

---

## Component Details

### Browser Automation (`app/services/automation/playwright_bot.py`)

Three **connect modes** to bypass Google's automated-browser detection:

| Mode | How | Reliability |
|------|-----|-------------|
| `persistent` (default) | Copies a real Chrome profile (logged in once by hand) per session | High |
| `cdp` | Attaches to an externally launched Chrome via `--remote-debugging-port` | Highest |
| `launch` | Fresh context + `storage_state.json` | Low (often blocked) |

**Stealth**: `navigator.webdriver` set to `undefined`, automation Blink features disabled, realistic user-agent injected, media prompts auto-accepted.

**Platform detection**: `_detect_platform(url)` inspects the meeting URL to determine if it's Google Meet (`meet.google.com`) or Microsoft Teams (`teams.microsoft.com` / `teams.live.com`). The bot dispatches all join/leave/caption/AV logic to the matching platform handler automatically.

#### Google Meet Flow

**Join**: Navigate → debug screenshot → check for sign-in/meeting-not-found errors → mute mic (button + `d` key fallback) → mute camera (button + `e` key fallback) → click "Join now"/"Ask to join" (12 fallback selectors including `jsname` attributes) → two-phase retry (phase 1: normal click, phase 2: force-click with deadline loop).

**Lobby admission** (`wait_until_admitted`): After "Ask to join", polls every 3s for the "Leave call" button (only appears once admitted). Detects meeting-ended/removed while in lobby. Re-mutes mic/cam after admission (Meet sometimes re-enables them). Times out after `join_timeout × 2` seconds.

**Caption toggle**: Clicks the captions button, verifies it worked (checks for "Turn off captions" label), falls back to `c` keyboard shortcut.

**Meeting-end detection** (checked every 10s): URL path changes → post-call text ("you left the meeting", "meeting has ended", "you have been removed") → Rejoin button visible → "Leave call" button absent.

#### Microsoft Teams Flow

**Join**: Navigate → debug screenshot → check for invalid/expired meeting → click "Continue on this browser" (force web client over desktop app) → detect and switch into Teams iframe if present → dismiss "Continue without audio/video" permission popups → type guest display name (`"Meeting AI Notetaker"`, no Microsoft sign-in needed) → turn off mic/camera on pre-join screen → click "Join now". Two-phase retry same as Meet.

**AV toggle** (`_ensure_teams_av_off`): Handles two distinct Teams UI patterns:
- **Pre-join screen**: `<input type="checkbox">` switches with `data-tid="toggle-video"` / `data-tid="toggle-mute"` — state via `checked` property, not `aria-pressed`. Unchecks to turn off.
- **In-call screen**: `#video-button` / `#mic-button` with action-describing aria-labels ("Turn camera off" = camera is ON, click to turn off; "Turn camera on" = already off). Retries up to 3 times per toggle with re-evaluation.

**Debug** (`_dump_av_controls`): Logs every element whose aria-label/id/data-tid mentions camera/mic/video/mute — with tag, aria-label, aria-pressed, checked state — so selector mismatches surface directly in logs.

**Lobby admission**: Same polling pattern as Meet, but checks for Teams-specific leave selectors (`[aria-label*="Leave"]`, `#hangup-button`, `[data-tid="hangup-leave-btn"]`). Re-mutes via `_ensure_teams_av_off` after admission.

**Caption toggle**: Clicks Teams-specific caption selectors (`"Turn on live captions"`, `captions-button`, `closed-captions-button`). No keyboard shortcut fallback on Teams (Meet's `c` shortcut doesn't exist in Teams).

**Meeting-end detection**: Same text signals as Meet ("left the meeting", "call ended"), plus Teams-specific hang-up button absence check.

**Frame-aware clicking** (`_safe_click_on`): Like `_safe_click` but operates on any Page or Frame target — needed because Teams sometimes nests the pre-join UI inside an iframe.

### Participant Tracking (`app/services/tracker/participant_tracker.py`)

Polls the People panel every 5 seconds. Diffs the current name set against the previous one to record `JOIN`/`LEAVE` events.

**Name filtering** — the hardest part. The Meet DOM is full of UI chrome mistaken for names. Three-layer defense:
1. **Exact match** denylist (~60 words: `"mute"`, `"camera"`, `"settings"`, etc.)
2. **Substring** denylist (~20 phrases: `"reducing noise"`, `"others may see"`, etc.)
3. **Regex** patterns (Material icon ligatures: `keep_*`, `frame_*`, `*_outline`, camelCase junk)

Plus validation: rejects strings <2 chars, purely numeric, lacking alpha chars, or matching browser extension names.

**Case-insensitive dedup** — "sayem biswas" and "Sayem Biswas" count as one person. Diff uses lower-cased keys to prevent phantom join/leave events from casing changes.

**Caption speaker enrichment** — `add_known_names()` merges speaker names from live captions into the roster. Runs both at meeting end and periodically during the meeting (every 10s in the wait loop). This catches participants the DOM tracker might miss.

**People panel management** — Checks panel visibility via `role="complementary"` before each poll. Re-opens it if closed. Falls back to video-tile scraping (`data-self-name`, `.zs7s8v` class) if the panel is unavailable.

### Live Captions (`app/services/captions/caption_listener.py`)

Polls the caption DOM every 1 second with a **debounce mechanism**: tracks last-seen text per speaker, only commits a `CaptionEntry` when a line has been stable for 2.5 seconds. This eliminates the massive duplication caused by Meet's in-place text updates.

**Growth-aware merging** (`_is_grown_version`): Meet edits punctuation and casing mid-line as it refines captions ("increased." → "increased by 12 percent"). A simple prefix test would miss these. The listener normalizes text and uses `difflib.SequenceMatcher` similarity (≥0.85) over the overlapping span to detect grown versions and merge them in-place.

**Self-healing**: if no captions have been captured yet, retries enabling them every 30 seconds — the attempt at join time can fail while Meet's UI is still settling.

Multiple fallback selectors for different Meet DOM versions. Speaker names extracted from avatar-anchored rows inside the caption region. Serves as **fallback transcript** when Whisper audio transcription produces nothing.

### Audio Recording (`app/services/recorder/audio_recorder.py`)

Records to `audio.wav` via PyAudio (16-bit PCM, 16kHz mono). Runs on a **dedicated background thread** (PyAudio is blocking). Default input device (`AUDIO_INPUT_DEVICE_INDEX=-1`), or explicit device for virtual audio routing.

**Device inspection**: on startup, inspects the input device name and warns if it looks like a physical microphone (no "cable", "virtual", "loopback", etc. in the name) — a physical mic records near-silence for meeting audio, causing Whisper to hallucinate text.

**Capturing other participants**: PyAudio captures the default *input* device. To record meeting audio, route Chrome's output into a virtual input:
- **Windows**: VB-CABLE → set index to "CABLE Output"
- **Linux**: PulseAudio virtual sink monitor
- **macOS**: BlackHole or similar

### Transcription (`app/services/transcriber/whisper_service.py`)

| Engine | Backend | Speed | Parallelism |
|--------|---------|-------|-------------|
| `faster-whisper` (default) | CTranslate2 | Fast | Excellent |
| `openai-whisper` | PyTorch | Slower | Good (GPU helps) |

Model loaded lazily, cached process-wide (keyed by engine/model/device/compute_type). Transcription runs via `run_blocking()` in a thread pool — never stalls the event loop. Language auto-detected or forced per-meeting.

**Soft VAD + no-VAD retry** (faster-whisper): The default Silero VAD settings are tuned for clean close-mic English and can discard far-field or non-English speech wholesale. The bot runs with a permissive VAD (threshold 0.2, long silence tolerance) and if the result still looks empty/degenerate, retries once with VAD fully OFF — keeping whichever result has more distinct content (`_content_score`).

### AI Summarization (`app/services/summary/summary_service.py`)

Two paths based on transcript length:

**Short** (≤24,000 chars) — Single LLM call with a constrained prompt.

**Long** (>24,000 chars, e.g. 1-2 hour meetings) — **Map-reduce**: splits into ~20,000-char chunks → each chunk condensed into structured notes (map phase, sequential with 0.5s delay for rate limits) → notes merged into final report (reduce phase). One failed chunk doesn't sink the whole report.

**Output structure** (`MeetingSummary`):
- `overview` — executive summary (max 4 sentences)
- `key_points` — max 8 bullets
- `decisions` — every decision (never dropped)
- `action_items` — every action with owner/due (never dropped)
- `risks` — max 5 risks/blockers
- `next_steps` — max 5
- `sentiment` — positive/neutral/negative/mixed

**Language-aware**: the report follows the meeting's language. `app/infrastructure/utils/language.py` resolves the report language from: (1) explicit user choice, (2) Whisper-detected language, (3) policy remaps (e.g. Hindi transcript → Bangla report). The LLM instruction is built dynamically — nothing is hardcoded to any language.

**Hallucination guard** (`_looks_degenerate`): detects when Whisper invents repeated phrases on silence/noise and skips the LLM entirely, returning a diagnostic message instead.

### PDF Reports (`app/services/report/report_service.py`)

HTML rendered with styled template → printed to PDF via **headless Chrome** (Playwright). This is deliberate: Chrome handles Bengali/Indic text shaping correctly (conjuncts, pre-base vowels), which reportlab cannot do.

**Fallback**: if Chrome is unavailable, reportlab produces an English-safe PDF so the session never fails.

**Font stack**: project's `assets/fonts/NotoSansBengali.ttf` → system "Noto Sans Bengali" → Windows "Nirmala UI" → generic sans-serif.

### Language System (`app/infrastructure/utils/language.py`)

Single source of truth for report language resolution:
1. `"mixed"` → preserve code-switching (e.g. Bangla with English technical terms)
2. Explicit user choice (`"en"`, `"bn"`, etc.) → honoured
3. `"auto"`/empty → follows Whisper's detected language
4. Policy remap table (e.g. `"hi"` → `"bn"`)

Supports 27+ languages with ISO 639-1 codes. Normalizes between codes and full names (Whisper APIs sometimes return `"english"` instead of `"en"`). Unknown codes still produce a correctly-matched report via a generic instruction.

### Re-transcription Tool (`scripts/retranscribe.py`)

CLI for offline re-processing:

```bash
python -m scripts.retranscribe <session_id> [language]
```

Re-runs: transcription → summary → report.md → report.pdf. Useful after fixing Whisper settings without re-holding the meeting.

---

## Session Lifecycle States

```
PENDING → JOINING → ACTIVE → LEAVING → RECORDING_DONE → TRANSCRIBING → SUMMARIZING → COMPLETED
                                                                                    → FAILED
                        → CANCELLED (on external cancellation)
```

Meeting ends when: (1) stop requested via API, (2) bot no longer in call, or (3) max duration elapsed.

---

## Configuration

All settings in `.env` (pydantic-settings). Key variables:

| Variable | Default | Purpose |
|----------|---------|---------|
| `MAX_CONCURRENT_SESSIONS` | 5 | Max parallel meetings |
| `STORAGE_BACKEND` | file | `file` / `redis` / `oracle` |
| `BROWSER_CONNECT_MODE` | persistent | How Chrome connects (`persistent`/`cdp`/`launch`) |
| `HEADLESS` | true | Run Chrome headless |
| `JOIN_TIMEOUT_SECONDS` | 60 | Max wait for join button |
| `MAX_MEETING_MINUTES` | 180 | Auto-leave after this |
| `AUDIO_INPUT_DEVICE_INDEX` | -1 | PyAudio device (-1 = default) |
| `WHISPER_ENGINE` | faster-whisper | Transcription engine |
| `WHISPER_MODEL` | base | Model size (`tiny`/`base`/`small`/`medium`/`large`) |
| `WHISPER_DEVICE` | auto | `auto`/`cpu`/`cuda` |
| `DEEPSEEK_API_KEY` | — | Required for summaries |
| `DEEPSEEK_BASE_URL` | https://api.deepseek.com | LLM API endpoint (any OpenAI-compatible) |
| `DEEPSEEK_MODEL` | deepseek-chat | Model name |
| `DEEPSEEK_TEMPERATURE` | 0.3 | Low = focused output |
| `API_HOST` / `API_PORT` | 0.0.0.0 / 8000 | Dashboard bind |
| `SPACES_ACCESS_KEY` | — | DigitalOcean Spaces access key |
| `SPACES_SECRET_KEY` | — | DigitalOcean Spaces secret key |
| `SPACES_BUCKET` | — | DigitalOcean Spaces bucket name |
| `SPACES_ENDPOINT` | — | DigitalOcean Spaces endpoint (e.g., `https://sgp1.digitaloceanspaces.com`) |
| `JWT_SECRET_KEY` | — | Secret key for JWT auth (required) |
| `JWT_ALGORITHM` | HS256 | JWT signing algorithm |
| `JWT_ACCESS_TOKEN_EXPIRE_MINUTES` | 10080 | Token expiration (7 days) |
| `HRIS_API_URL` | — | HRIS API endpoint for user validation |
| `HRIS_AUTH_HEADER` | — | HRIS auth header |
| `HRIS_S_KEY` | — | HRIS secret key |
| `BYPASS_HRIS_VALIDATION` | false | Skip HRIS check for local dev |
| `WATCHDOG_ENABLED` | true | Enable pipeline watchdog |
| `WATCHDOG_JOIN_TIMEOUT` | 120 | Max seconds for JOINING stage |
| `WATCHDOG_ACTIVE_STALL` | 60 | Max seconds without progress in ACTIVE |
| `WATCHDOG_TRANSCRIBE_TIMEOUT` | 600 | Max seconds for TRANSCRIBING stage |
| `WATCHDOG_SUMMARIZE_TIMEOUT` | 300 | Max seconds for SUMMARIZING stage |

See `backend/app/infrastructure/config.py` for the full list (40+ settings).

---

## Setup

### Backend

```bash
cd backend
py -3.11 -m venv venv 
.\venv\Scripts\activate   
pip install -r requirements.txt
playwright install chrome

# One-time: log in to Google (opens a real Chrome window)
python -m app.infrastructure.auth.google_auth

# Copy .env.example to .env and configure
cp .env.example .env
# Edit .env (at minimum: DEEPSEEK_API_KEY and JWT_SECRET_KEY)
```

### Frontend

```bash
cd frontend
npm install

# Copy .env.example to .env and configure (if needed)
cp .env.example .env
```

### Running

#### Backend
```bash
cd backend
python main.py
# API at http://localhost:8000
```

#### Frontend
```bash
cd frontend
npm run dev
# Dashboard at http://localhost:5173
```

### Seed Meetings (`meetings.json`)

```json
[{
  "id": "demo001",
  "title": "Weekly Sync",
  "meet_url": "https://meet.google.com/abc-defg-hij",
  "start_time": "2026-06-09T15:00:00+00:00",
  "duration_minutes": 60,
  "language": null,
  "enabled": true
}]
```

---

## Dashboard API

### Authentication Endpoints

| Method | Path | Description |
|--------|------|-------------|
| POST | `/auth/signup` | Sign up a new user |
| POST | `/auth/login` | Log in a user (returns JWT token) |

### Core Endpoints (require JWT auth)

| Method | Path | Description |
|--------|------|-------------|
| GET | `/health` | Liveness + active session count |
| GET | `/config/languages` | Language options for UI dropdown |
| GET | `/sessions/live` | Live status of running meetings |
| POST | `/meetings` | Start now or schedule a meeting |
| POST | `/meetings/bulk` | Start/schedule multiple meetings |
| POST | `/sessions/{id}/stop` | Gracefully leave a meeting |
| GET | `/meetings` | List all meetings (newest first) |
| GET | `/meetings/search` | Search by name and/or date range |
| GET | `/meetings/upcoming` | Scheduled (not yet started) meetings |
| GET | `/meetings/{id}` | Everything about one meeting (live-aware, includes file URLs) |
| GET | `/meetings/{id}/metadata` | Meeting metadata |
| GET | `/meetings/{id}/transcript` | Full time-aligned transcript |
| GET | `/meetings/{id}/captions` | Live captions (live=true while running) |
| GET | `/meetings/{id}/summary` | Structured AI summary |
| POST | `/meetings/{id}/quick-summary` | On-demand summary from captions (fast) |
| GET | `/meetings/{id}/quick-summary` | Get previously generated quick summary |
| GET | `/meetings/{id}/audio` | Download meeting audio (redirects to Spaces presigned URL) |
| GET | `/meetings/{id}/report.md` | Download markdown report (redirects to Spaces presigned URL) |
| GET | `/meetings/{id}/report.pdf` | Download management PDF (redirects to Spaces presigned URL) |
| DELETE | `/meetings/{id}` | Delete a meeting and all its artifacts from Oracle and Spaces |
| GET | `/sessions/{id}/events` | SSE stream for a single session (state_change, heartbeat) |
| GET | `/sessions/events` | SSE stream for all live session events |

### Quick Start

```bash
curl -X POST http://localhost:8000/meetings \
  -H "Content-Type: application/json" \
  -d '{"title":"Standup","meet_url":"https://meet.google.com/abc-defg-hij","language":"auto"}'
```

CORS is enabled (`allow_origins=["*"]`) for local frontend development.

---

## Output Artifacts

```
backend/data/meetings/meeting_<session_id>/
├── audio.wav                    # Raw audio (16kHz mono WAV)
├── transcript.txt               # Plain text transcript
├── transcript.json              # Time-aligned segments
├── metadata.json                # Timing, participants, state, detected language
├── participant_timeline.json    # Join/leave events with timestamps
├── captions.json                # De-duplicated live captions
├── summary.json                 # AI summary (overview, decisions, actions, risks)
├── quick_summary.json           # Caption-based quick summary (if generated)
├── report.md                    # Markdown management report
└── report.pdf                   # PDF management report (Bengali-capable)
```

---

## Storage Architecture

### Hybrid Storage (Oracle + DigitalOcean Spaces)

This is the **recommended production architecture**:
- **Oracle 26ai**: Single source of truth for all metadata (meetings, participants, captions, transcripts, AI artifacts, file metadata)
- **DigitalOcean Spaces**: Stores only large files (audio.wav, report.md, report.pdf) for scalability
- **Key format**: `MBOT/<session_id>/<filename>`

### Storage Backends

- **File** (local development): JSON files per meeting, atomic writes (write-to-tmp + rename).
- **Redis** (stub): implement with `redis.asyncio`, key pattern `{namespace}:{session_id}:{artifact}`, sorted set for session listing. Enable: `STORAGE_BACKEND=redis`.
- **Oracle 26ai** (production): Full implementation with hybrid storage (Oracle + Spaces). Enable: `STORAGE_BACKEND=oracle`.

### Migrating Existing Files

If you have existing meeting files stored locally, use the one-time migration script:

```bash
cd backend
python -m scripts.migrate_files_to_spaces
```

This script:
1. Finds all meeting_files records without `object_key`
2. Uploads the files to DigitalOcean Spaces
3. Updates Oracle with `object_key` and `storage_provider`
4. Logs progress and any errors

Zero code changes in sessions/manager/dashboard — only the backend class changes.

---

## Known Limitations

- **DOM selectors** depend on Google Meet's and Microsoft Teams' UI structures and change frequently. Treat as config needing periodic maintenance.
- **Teams iframe nesting** — Teams sometimes wraps the pre-join UI inside an iframe. The bot auto-detects and switches into it, but structural changes by Microsoft may require selector updates.
- **Teams guest name** — The bot joins Teams as `"Meeting AI Notetaker"` (configurable in `_TEAMS_BOT_NAME`). Some orgs restrict anonymous/guest join.
- **Audio capture** requires virtual device setup (VB-CABLE, PulseAudio sink) to record other participants.
- **No speaker diarization** — Whisper segments don't identify speakers. The `speaker` field on `TranscriptSegment` is unused.
- **Long transcripts** are chunked at ~20K chars for map-reduce. Very long meetings (3+ hours) may still lose some nuance.
- **PDF Bengali rendering** requires Chrome (or the bundled Chromium). The reportlab fallback only handles Latin scripts.

---

## Complete Project Architecture

### Directory Layout

```
Meeting_ai/
│
├── backend/                         # ── BACKEND ────────────────────────────────
│   ├── main.py                      # Entry point: wires everything together, starts Uvicorn
│   ├── requirements.txt             # Python dependencies
│   ├── .env.example                 # Config template
│   ├── .env                         # Runtime configuration (not in git)
│   ├── assets/fonts/                # Fonts for PDF generation
│   ├── data/                        # Local data storage
│   │   ├── meetings/                # Per-meeting artifacts
│   │   └── meetings.json            # Seed file for scheduled meetings
│   └── app/                         # ── LAYERED BACKEND PACKAGE ───────────────
│       ├── __init__.py
│       │
│       ├── auth/                    # ── AUTH MODULE ───────────────────────────
│       │   ├── __init__.py
│       │   ├── auth_router.py       # FastAPI auth router (/auth/*)
│       │   ├── auth_service.py      # Auth business logic
│       │   ├── hris_client.py       # HRIS API integration
│       │   └── models.py            # Pydantic auth models
│       │
│       ├── core/                    # ── CORE ORCHESTRATION ────────────────────
│       │   ├── __init__.py
│       │   ├── sessions/
│       │   │   ├── __init__.py
│       │   │   ├── event_log.py     # Event logging
│       │   │   └── session.py       # ★ CORE ENGINE - DO NOT MODIFY BEHAVIOR
│       │   │                        #   Isolated per-meeting pipeline (state machine)
│       │   │                        #   • join → capture → leave → transcribe → summarize
│       │   │                        #   • 3 concurrent async tasks (tracker/captions/recorder)
│       │   ├── manager/
│       │   │   ├── __init__.py
│       │   │   └── meeting_manager.py   # Semaphore-gated parallel session controller
│       │   └── scheduler/
│       │       ├── __init__.py
│       │       └── meeting_scheduler.py # Async time-based queue (5s tick loop)
│       │
│       ├── api/                     # ── REST + SSE API ─────────────────────────
│       │   ├── __init__.py
│       │   ├── events.py            # In-process event bus for SSE streaming
│       │   └── dashboard_api.py     # FastAPI app factory with all endpoints
│       │
│       ├── services/                # ── BUSINESS LOGIC SERVICES ───────────────
│       │   ├── __init__.py
│       │   ├── file_service.py      # Central file service for object storage
│       │   ├── automation/
│       │   │   ├── __init__.py
│       │   │   └── playwright_bot.py # Platform-aware bot (Google Meet + MS Teams)
│       │   ├── tracker/
│       │   │   ├── __init__.py
│       │   │   └── participant_tracker.py  # DOM-based join/leave detection
│       │   ├── captions/
│       │   │   ├── __init__.py
│       │   │   └── caption_listener.py  # Caption DOM scraper with debounce
│       │   ├── recorder/
│       │   │   ├── __init__.py
│       │   │   ├── audio_recorder.py    # PyAudio WAV recorder (background thread)
│       │   │   ├── audio_validator.py   # Audio validation utils
│       │   │   └── list_devices.py      # List available audio devices
│       │   ├── metadata/
│       │   │   ├── __init__.py
│       │   │   └── metadata_collector.py   # Assembles MeetingMetadata from tracker + clock
│       │   ├── transcriber/
│       │   │   ├── __init__.py
│       │   │   └── whisper_service.py   # Whisper transcription (thread pool)
│       │   ├── summary/
│       │   │   ├── __init__.py
│       │   │   ├── summary_service.py   # LLM summaries (single-pass + map-reduce)
│       │   │   └── report_builder.py    # Markdown report (report.md) from metadata + summary
│       │   ├── report/
│       │   │   ├── __init__.py
│       │   │   └── report_service.py    # HTML → Chrome print-to-PDF
│       │   └── llm/
│       │       ├── __init__.py
│       │       └── deepseek_service.py  # OpenAI-compatible chat completions
│       │
│       └── infrastructure/          # ── SHARED INFRASTRUCTURE ───────────────────
│           ├── __init__.py
│           ├── config.py            # Pydantic Settings singleton (40+ env vars)
│           ├── auth/
│           │   ├── __init__.py
│           │   └── google_auth.py   # One-time interactive Google login
│           ├── storage/
│           │   ├── __init__.py
│           │   ├── base.py          # StorageBackend ABC + factory
│           │   ├── object_storage.py # ObjectStorageProvider ABC
│           │   ├── digitalocean_spaces.py # DigitalOcean Spaces implementation
│           │   ├── file_storage.py  # File backend
│           │   ├── redis_storage.py # Redis backend
│           │   └── oracle_storage.py # Oracle 26ai backend
│           └── utils/
│               ├── __init__.py
│               ├── models.py        # Pydantic domain models
│               ├── language.py      # Language resolution
│               ├── helpers.py       # Utility functions
│               └── logger.py        # Logging setup
│
├── frontend/                        # ── FRONTEND ───────────────────────────────
│   ├── package.json                 # Dependencies and scripts
│   ├── package-lock.json            # Lock file
│   ├── tsconfig.json                # TypeScript config
│   ├── vite.config.js               # Vite config
│   ├── tailwind.config.js           # Tailwind config
│   ├── postcss.config.js            # PostCSS config
│   ├── index.html                   # HTML entry point
│   ├── .env.example                 # Config template
│   ├── .gitignore
│   ├── README.md
│   └── src/
│       ├── main.tsx                 # React entry point
│       ├── App.tsx                  # Root component with routes
│       ├── index.css                # Global styles
│       ├── vite-env.d.ts
│       ├── types/                   # TypeScript type definitions
│       │   └── index.ts
│       ├── lib/                     # Utility libraries
│       │   ├── api.ts               # API client
│       │   ├── format.ts            # Formatting utilities
│       │   └── utils.ts
│       ├── contexts/                # React contexts
│       │   ├── AuthContext.tsx      # Auth state management
│       │   └── ThemeContext.tsx     # Theme state management
│       ├── hooks/                   # Custom hooks
│       │   ├── useEventStream.ts
│       │   ├── useHealth.ts
│       │   └── usePoll.ts
│       ├── components/
│       │   ├── auth/
│       │   │   └── AuthLayout.tsx
│       │   ├── layout/
│       │   │   └── Sidebar.tsx
│       │   └── ui/
│       │       ├── Badge.tsx
│       │       ├── Button.tsx
│       │       ├── Card.tsx
│       │       ├── CommandPalette.tsx
│       │       ├── EmptyState.tsx
│       │       ├── ErrorMessage.tsx
│       │       ├── Input.tsx
│       │       ├── Loading.tsx
│       │       ├── ParticipantChips.tsx
│       │       └── Select.tsx
│       └── pages/                   # Page components
│           ├── Login.tsx
│           ├── Signup.tsx
│           ├── Dashboard.tsx
│           ├── Meetings.tsx
│           ├── MeetingDetail.tsx
│           ├── Live.tsx
│           ├── CreateMeeting.tsx
│           ├── Analytics.tsx
│           ├── CalendarPage.tsx
│           ├── Reports.tsx
│           ├── ActionItems.tsx
│           ├── Insights.tsx
│           ├── Speakers.tsx
│           └── TeamProductivity.tsx
│
├── scripts/                         # ── CLI TOOLS ───────────────────────────────
│   ├── retranscribe.py              # Offline re-processing (transcribe → summary → report)
│   ├── migrate_files_to_spaces.py   # One-time migration of local files to DigitalOcean Spaces
│   └── test.py
│
├── docs/                            # ── DOCUMENTATION ───────────────────────────
│   ├── README.md                    # This file
│   ├── DATA_DICTIONARY.md
│   └── FRONTEND_DESIGN.md
│
└── .gitignore
```

### Module Dependency Graph

```
                        ┌──────────────────────┐
                        │   backend/main.py    │
                        └──────────┬───────────┘
                                   │ wires
                  ┌────────────────┼────────────────┐
                  ▼                ▼                ▼
         ┌────────────────┐ ┌───────────────┐ ┌──────────────┐
         │ MeetingScheduler │ │MeetingManager │ │ Dashboard    │
         │ (time-based    │ │(semaphore    │ │ (FastAPI     │
         │  queue)        │ │ + tasks)     │ │  v2 API)     │
         └────────────────┘ └───────┬───────┘ └──────┬───────┘
                                   │                 │
                                   ▼                 ▼
                            ┌─────────────┐    ┌──────────────┐
                            │   Session   │◄───│  Storage     │
                            │ (pipeline   │    │  Backend     │
                            │ per meet)  │───►│   (ABC)      │
                            └─────┬───────┘    └──────────────┘
                                  │                   │
                   ┌──────────────┼──────────────┐    │
                   ▼              ▼              ▼    ▼
         ┌─────────────────┐ ┌─────────────┐  ┌──────────┐
         │ PlaywrightBot   │ │   Recorder  │  │  File    │
         │ (Meet+Teams)    │ │  (PyAudio)  │  │  Redis   │
         └─────────────────┘ └─────────────┘  │  Oracle  │
         ┌─────────────────┐ ┌─────────────┐  └──────────┘
         │ Participant     │ │   Captions  │
         │ Tracker         │ │(DOM scrape) │
         └─────────────────┘ └─────────────┘
                                      │
                    ┌─────────────────┼───────────────┐
                    ▼                 ▼               ▼
         ┌─────────────────┐ ┌─────────────┐  ┌───────────┐
         │  Whisper        │ │   Summary   │  │   Report  │
         │  Service        │ │   Service   │  │  Service  │
         │ (transcription  │ │ (LLM map-   │  │(HTML→PDF) │
         │ + soft VAD)     │ │  reduce)    │  └───────────┘
         └─────────────────┘ └───────┬─────┘
                                      │
                                      ▼
                              ┌─────────────────┐     ┌───────────────┐
                              │  DeepSeek       │     │  Language     │
                              │  Service        │◄────│  System       │
                              │ (OpenAI-        │     │ (resolve +    │
                              │ compatible)     │     │ rule for LLM) │
                              └─────────────────┘     └───────────────┘
```

### Concurrency Model

```
┌──────────────────────────────────────────────────────────────────────┐
│                      SINGLE PROCESS (Uvicorn)                        │
│                                                                      │
│  ┌──────────────────┐   asyncio event loop (single thread)          │
│  │ MeetingScheduler │─── 5s tick ──▶ fire due meetings              │
│  └──────────────────┘                                               │
│                                                                      │
│  ┌──────────────────┐   Semaphore(MAX=5) gates concurrency          │
│  │ MeetingManager   │─── create_task(session.run) per meeting       │
│  └──────────────────┘   done_callback cleans registry               │
│                                                                      │
│  ┌──────────────────┐ ┌──────────────────┐ ┌──────────────────┐ ...│
│  │   Session A      │ │    Session B     │ │    Session C     │    │
│  │  3 async tasks:  │ │  3 async tasks:  │ │  3 async tasks:  │    │
│  │    tracker       │ │    tracker       │ │    tracker       │    │
│  │    captions      │ │    captions      │ │    captions      │ ◄──│ async I/O
│  │    wait_loop     │ │    wait_loop     │ │    wait_loop     │    │ (non-blocking)
│  └──────────────────┘ └──────────────────┘ └──────────────────┘    │
│                                                                      │
│  ┌───────────────────────────────────────────────────────────────┐ │
│  │ Thread Pool:                                                   │ │ ◄── threads
│  │ - Whisper transcription (CPU-bound, off event loop)            │ │
│  │ - Audio recording (PyAudio blocking I/O)                       │ │
│  └───────────────────────────────────────────────────────────────┘ │
└──────────────────────────────────────────────────────────────────────┘
```

### Session State Machine

```
                        ┌──────────────────────────────────────────────┐
                        │                                              │
                        ▼                                              │
PENDING ──▶ JOINING ──▶ ACTIVE ──▶ LEAVING ──▶ RECORDING_DONE         │
                   │           │               │                        │
                   │           │               ▼                        │
                   │           │         TRANSCRIBING                  │
                   │           │               │                        │
                   │           │               ▼                        │
                   │           │         SUMMARIZING                   │
                   │           │               │                        │
                   │           │               ▼                        │
                   │           │          COMPLETED ◄───────────────────┘
                   │           │               │
                   │           │         ┌─────┴──────┐
                   │           │         │  FAILED   │ (any stage)
                   │           │         └────────────┘
                   │           │
           ┌───────┴───────┐   ┌─────────┴───────────┐
           │  CANCELLED    │   │ stop request        │
           │  (external    │   │ / not in call       │
           │   cancel)     │   │ / max time          │
           └───────────────┘   └─────────────────────┘

Files produced at each state:
  JOINING          → (none yet)
  ACTIVE           → (live in-memory: captions, participants)
  LEAVING          → audio.wav finalized
  RECORDING_DONE   → participant_timeline.json, captions.json
  TRANSCRIBING     → transcript.json, transcript.txt
  SUMMARIZING      → summary.json, report.md, report.pdf
  COMPLETED        → metadata.json (final)
  FAILED           → metadata.json (with error field)
```

### Data Flow Through the Pipeline

```
INPUT                        PROCESSING                       OUTPUT
──────                       ──────────                       ──────

backend/data/meetings.json ┌─────────────────────┐
       or                  │                     │
POST /meetings ────────────▶│ MeetingScheduler    │
 {title, url,              │ (waits for time)    │
  start_time,              └──────────┬──────────┘
  language}                           │ fires at start_time
                                      ▼
                             ┌─────────────────────┐
                             │ MeetingManager      │
                             │ (acquires slot)     │
                             └──────────┬──────────┘
                                        │
                                        ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ Session (isolated)                                                      │
│                                                                         │
│  ┌───────────────┐  ┌───────────────┐  ┌───────────────┐  ┌─────────────┐│
│  │ Browser Launch│─▶│ Join + Admit  │─▶│ Live Capture  │─▶│ Leave +     ││
│  │ (Chrome)      │  │ (lobby)       │  │ (3 tasks)     │  │ Persist     ││
│  └───────────────┘  └───────────────┘  └───────────────┘  └──────┬──────┘│
│                                                                   │       │
│                                            ┌──────────────────────┘       │
│                                            ▼                             │
│  ┌───────────────┐  ┌───────────────┐  ┌───────────────┐  ┌─────────────┐│
│  │ Audio .wav    │─▶│ Whisper       │─▶│ LLM Summary   │─▶│ Report      ││
│  │               │  │ (thread pool) │  │ (API)         │  │ .md + .pdf  ││
│  └───────────────┘  └───────────────┘  └───────────────┘  └─────────────┘│
│                    │                                                      │
│             fallback: captions if Whisper empty                          │
└─────────────────────────────────────────────────────────────────────────┘
                                        │
                                        ▼
                               ┌─────────────────────┐
                               │ Storage Backend     │
                               │ (file/redis/oracle) │
                               └──────────┬──────────┘
                                          │
                                          ▼
                               ┌─────────────────────┐
                               │ Dashboard API       │──▶ GET /meetings/{id}
                               │ (FastAPI)           │──▶ GET /meetings/{id}/transcript
                               │                     │──▶ GET /meetings/{id}/summary
                               │                     │──▶ GET /meetings/{id}/report.pdf
                               └─────────────────────┘
```

### External Service Dependencies

```
┌───────────────────────────────────────────────────────────────────┐
│                      Meeting AI Process                            │
│                                                                   │
│   ┌──────────────────┐    ┌────────────────┐    ┌──────────────────┐│
│   │  Playwright      │    │  PyAudio       │    │  faster-whisper  ││
│   │  (Chrome)        │    │  (OS audio)    │    │  (CTranslate2)   ││
│   └────────┬─────────┘    └───────┬────────┘    └─────────┬────────┘│
│            │                       │                       │         │
│            │ DOM interaction       │ WAV recording         │ model   │
└────────────┼───────────────────────┼───────────────────────┼─────────┘
             │                       │                       │
     ┌───────▼──────────┐   ┌────────▼──────────┐  ┌─────────▼───────────────┐
     │ Google Meet      │   │ System Audio       │  │ Hugging Face / local    │
     │ Microsoft Teams  │   │ Devices            │  │ model cache (~/.cache) │
     │ (web apps)       │   └───────────────────┘  └─────────────────────────┘
     └──────────────────┘
                         
     ┌──────────────────────┐
     │ LLM API              │
     │ (DeepSeek / Grok /   │◄── HTTP POST (chat completions)
     │ any OpenAI-compat)   │     Bearer token auth
     └──────────────────────┘     JSON mode
```

### Storage Abstraction Layers

```
┌─────────────────────────────────────────────────────────────────────┐
│ Application Layer (sessions, manager, dashboard)                   │
│ Calls: storage.save_metadata() / load_summary() / etc.             │
│ Never knows which backend is active.                               │
└───────────────────────────────────┬─────────────────────────────────┘
                                    │ StorageBackend ABC
                                    │ save_metadata()
                                    │ save_participants()
                                    │ save_captions()
                                    │ save_transcript()
                                    │ save_summary()
                                    │ list_sessions()
                                    │ load_*()
                                    ▼
                    ┌───────────────┼────────────────┐
                    ▼               ▼                ▼
         ┌───────────────┐ ┌───────────────┐ ┌──────────────────┐
         │ FileStorage   │ │ RedisStorage  │ │ Oracle26aiStorage │
         │ Backend       │ │ Backend (stub)│ │ Backend (full)   │
         │               │ │               │ │                  │
         │ JSON files    │ │               │ │ JSON columns     │
         │ atomic write  │ │ key:          │ │ AI Vector        │
         │ write→rename  │ │ ns:id:artifact│ │ Search ready     │
         └───────────────┘ └───────────────┘ └──────────────────┘
         STORAGE_BACKEND=  =redis             =oracle
             "file"
```

### Key Design Patterns

| Pattern | Where | Why |
|---------|-------|-----|
| **Factory** | `build_storage_backend()` | Swap persistence with one config change |
| **Strategy** | `PlaywrightBot` platform dispatch | Meet vs Teams join/leave/caption logic |
| **State Machine** | `Session` + `SessionState` enum | Clear lifecycle, fail-closed transitions |
| **Semaphore** | `MeetingManager._semaphore` | Bounded concurrency, queue overflow meetings |
| **Adapter** | `StorageBackend` ABC | Decouple app from persistence mechanism |
| **Observer** | `task.add_done_callback` | Clean task registry on completion |
| **Template Method** | `Session.run()` | Fixed pipeline, each stage swappable |
| **Singleton** | `@lru_cache get_settings()` | One config instance, no re-parsing |
| **Decorator** | `LoggerAdapter(session_id)` | Every log line traceable to one meeting |
| **Retry + Fallback** | `_safe_click`, Whisper VAD, captions | Graceful degradation at every layer |

### Technology Stack Summary

| Layer | Technology | Purpose |
|-------|-----------|--------|
| **Browser** | Playwright + Chrome | Meet/Teams automation, PDF rendering |
| **API** | FastAPI + Uvicorn | REST backend (20+ endpoints, SSE streaming) |
| **Frontend** | React 18 + TypeScript + Tailwind CSS + Vite | Dashboard UI |
| **Transcription** | faster-whisper (CTranslate2) | Speech-to-text, VAD, language detection |
| **LLM** | OpenAI-compatible API (DeepSeek) | Summarization (map-reduce for long meetings) |
| **Audio** | PyAudio | WAV recording (16kHz, 16-bit mono) |
| **Config** | pydantic-settings | Type-safe env vars with validation |
| **Auth** | JWT + python-jose + passlib | User authentication and authorization |
| **HTTP Client** | httpx | Async DeepSeek/Grok API calls |
| **Logging** | stdlib logging | Plain text + structured JSON output |
| **Storage (current)** | File system | JSON/TXT per meeting, atomic writes |
| **Storage (target)** | Oracle 26ai + DigitalOcean Spaces | Hybrid storage (metadata + objects) |
| **OS** | Windows / Linux | VB-CABLE (Win), PulseAudio (Linux) |
