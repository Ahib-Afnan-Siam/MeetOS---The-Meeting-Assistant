# Meeting AI — Data Dictionary & Output Reference

> **Purpose**: This document describes the current data storage architecture, including both local file system and Oracle 26ai database implementations, how data flows through the pipeline, and how outputs are generated and stored.

---

## 1. Storage Architecture Overview

The system supports multiple storage backends through an abstract `StorageBackend` interface:

- **File Storage**: Default implementation (local JSON/TXT files)
- **Oracle 26ai**: Database implementation with JSON-first schema
- **Redis**: Migration stub (not yet implemented)

The storage backend is configurable via `STORAGE_BACKEND` environment variable (can be "file", "oracle", or "redis").

---

## 2. Local File System Storage (FileBackend)

### Directory Structure

Every processed meeting produces a directory under `<storage_root>/meeting_<session_id>/`:

```
meetings/
└── meeting_<session_id>/
    ├── audio.wav              ← Binary: raw audio recording (16-bit PCM, 16kHz, mono)
    ├── metadata.json          ← Core meeting record (written LAST, always)
    ├── participant_timeline.json ← Join/leave event log
    ├── captions.json          ← De-duplicated live captions from Meet UI
    ├── transcript.json        ← Time-aligned Whisper transcript
    ├── transcript.txt         ← Plain-text transcript (segments joined)
    ├── summary.json           ← AI-generated structured summary
    ├── quick_summary.json     ← On-demand caption-based summary (optional)
    ├── report.md              ← Markdown management report
    └── report.pdf             ← PDF management report
    └── events.jsonl           ← Session event log (always local)
```

### File Presence Guarantees

| File | Always present? | Condition for existence |
|------|-----------------|------------------------|
| `metadata.json` | **Yes** (written last, even on failure) | Written in `finally` block of `Session.run()` |
| `audio.wav` | No | Audio recorder started successfully and captured >1 KB |
| `participant_timeline.json` | No | Bot was admitted into the meeting and tracker started |
| `captions.json` | No | Bot was admitted and captions were turned on |
| `transcript.json` | No | Audio file existed and Whisper ran (or caption fallback used) |
| `transcript.txt` | No | Same as `transcript.json` |
| `summary.json` | No | Transcript existed (non-empty or fallback) and LLM call succeeded |
| `quick_summary.json` | No | Only created via `POST /meetings/{id}/quick-summary` API call |
| `report.md` | No | Summary was generated successfully |
| `report.pdf` | No | Summary was generated AND Chrome (or reportlab) succeeded |
| `events.jsonl` | No | Session events are logged locally regardless of backend |

---

## 3. Oracle 26ai Database Storage (Oracle26aiStorageBackend)

### Schema Overview

Uses a JSON-first, vector-ready schema defined in `schema.sql`.

### Core Tables

#### `meetings` (Primary source of truth)
- `session_id`: Primary key (VARCHAR2(64))
- `title`, `meet_url`: Meeting details
- `status`: Meeting state (PENDING, JOINING, ACTIVE, LEAVING, RECORDING_DONE, TRANSCRIBING, SUMMARIZING, COMPLETED, FAILED, CANCELLED)
- `scheduled_at`, `started_at`, `ended_at`: Timestamps (naive local time for Oracle compatibility)
- `duration_minutes`, `language_requested`, `language_detected`: Meeting metadata
- `participant_count`: Number of unique participants
- `metadata`: JSON CLOB with additional meeting data
- `created_at`, `updated_at`, `deleted_at`: Audit timestamps

#### `participants` (Final roster)
- `participant_id`: Auto-incrementing primary key
- `session_id`: Foreign key to meetings
- `participant_name`, `first_seen`, `last_seen`, `source`: Participant details

#### `participant_timeline` (Join/leave history)
- `timeline_id`: Auto-incrementing primary key
- `session_id`: Foreign key to meetings
- `participant_name`, `event_type` (join/leave), `event_time`: Timeline event

#### `captions` (Raw caption stream)
- `caption_id`: Auto-incrementing primary key
- `session_id`: Foreign key to meetings
- `timestamp_sec`, `speaker`, `text`: Caption data

#### `transcripts` (One per meeting)
- `session_id`: Primary key (foreign key to meetings)
- `transcript_text`: Full plain-text transcript
- `transcript_json`: JSON CLOB with time-aligned segments
- `word_count`, `generated_at`: Transcript metadata

#### `ai_artifacts` (Versioned AI outputs)
- `artifact_id`: Auto-incrementing primary key
- `session_id`: Foreign key to meetings
- `artifact_type`: e.g., "summary"
- `status`, `version`, `payload`: Artifact details (payload is JSON CLOB)
- Unique constraint on (session_id, artifact_type, version)

#### `meeting_files` (File metadata)
- `file_id`: Auto-incrementing primary key
- `session_id`: Foreign key to meetings
- `file_type`, `file_name`, `storage_path`, `file_size_bytes`: File details

#### `meeting_embeddings` (Semantic search, placeholder)
- Stores chunk-level embeddings (currently as JSON CLOB, future VECTOR type)

### Hybrid Storage Model
- **Structured data**: Stored in Oracle tables (meetings, participants, transcripts, etc.)
- **Binary files**: Still stored locally on filesystem (audio.wav, report.pdf), with metadata in Oracle
- **Event log**: Always stored locally as `events.jsonl` regardless of backend

---

## 4. Generation Order & Pipeline Stages

The pipeline processes meetings in the following order:

```
Stage 1: JOINING → ACTIVE
  └─ Bot joins meeting, collectors start
  └─ audio.wav begins recording (background thread)
  └─ participant_timeline builds in memory
  └─ captions build in memory

Stage 2: LEAVING → RECORDING_DONE
  └─ audio.wav finalized (WAV written to disk)
  └─ participant_timeline saved
  └─ captions saved

Stage 3: TRANSCRIBING
  └─ transcript saved

Stage 4: SUMMARIZING
  └─ summary saved
  └─ report.md saved (if summary succeeded)
  └─ report.pdf saved (if summary + Chrome/reportlab succeeded)

Stage 5: COMPLETED / FAILED / CANCELLED (always runs)
  └─ metadata saved LAST (contains final state, participants, timing)
```

**Important**: `metadata` is always written regardless of state. It is the only guaranteed artifact.

---

## 5. Entity Reference

### Meeting Metadata
- **Source**: `MetadataCollector`
- **Model**: `MeetingMetadata`
- **Storage**: 
  - File: `metadata.json`
  - Oracle: `meetings` table + JSON `metadata` column

### Participant Timeline
- **Source**: `ParticipantTracker`
- **Model**: `list[ParticipantEvent]`
- **Storage**:
  - File: `participant_timeline.json`
  - Oracle: `participant_timeline` and `participants` tables

### Captions
- **Source**: `CaptionListener`
- **Model**: `list[CaptionEntry]`
- **Storage**:
  - File: `captions.json`
  - Oracle: `captions` table

### Transcript
- **Source**: `WhisperService` or caption fallback
- **Model**: `Transcript`
- **Storage**:
  - File: `transcript.json` + `transcript.txt`
  - Oracle: `transcripts` table (transcript_text + transcript_json CLOB)

### Summary
- **Source**: `SummaryService` (DeepSeek LLM)
- **Model**: `MeetingSummary`
- **Storage**:
  - File: `summary.json`
  - Oracle: `ai_artifacts` table with `artifact_type='summary'`

### Reports
- **Source**: `report_builder.build_report()` + `ReportService`
- **Format**: Markdown (report.md) and PDF (report.pdf)
- **Storage**:
  - File: Stored directly in meeting directory
  - Oracle: Metadata in `meeting_files` table, binary files stay local

### Audio
- **Source**: `AudioRecorder`
- **Format**: WAV (16-bit PCM, 16kHz, mono)
- **Storage**:
  - File: `audio.wav`
  - Oracle: Metadata in `meeting_files` table, binary file stays local

---

## 6. Data Types Reference

| Concept | Format | Example |
|---------|--------|---------|
| session_id | 12-char lowercase hex string | `"24f3664443dc"` |
| datetime | ISO 8601 with UTC timezone (file) / naive local (Oracle) | `"2026-06-13T07:47:00.896567+00:00"` |
| language code | ISO 639-1 (2-letter) | `"en"`, `"bn"`, `"hi"`, `"fr"` |
| state | Lowercase enum string (file) / uppercase (Oracle) | `"completed"`, `"FAILED"`, etc. |
| action | Lowercase enum string | `"join"`, `"leave"` |
| sentiment | Lowercase enum string or null | `"positive"`, `"neutral"`, `"negative"`, `"mixed"`, `null` |
| duration | Float (seconds) | `61.605634` |
| time offset | Float (seconds from audio start) | `30.1`, `38.1` |

---

## 7. Edge Cases

1. **Failed meetings**: Only metadata exists. All other fields/files are absent. `state = "failed"` with error message.
2. **Empty transcripts**: `segments` is `[]`, `language` is `null`, `duration` is `0.0`. Summary has diagnostic overview.
3. **Caption fallback transcripts**: `start` and `end` are both `0.0`, `speaker` is populated from captions.
4. **Oracle LOB handling**: JSON columns stored as CLOBs with `IS JSON` constraint; code handles both string and dict representations.
5. **Timezone conversion**: Oracle stores naive local time; code converts between UTC and local as needed.
6. **Hybrid storage**: Binary files stay local even when using Oracle backend; only metadata is in database.
