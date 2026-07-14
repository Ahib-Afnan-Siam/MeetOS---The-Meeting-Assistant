"""Dashboard API (v2 — single-user / CEO workflow).

FastAPI application exposing the complete workflow the CEO needs:

  CREATE   POST /meetings                     one meeting (link + name)
           POST /meetings/bulk                several meetings at once
  MONITOR  GET  /sessions/live                what is running right now
           POST /sessions/{id}/stop           leave a meeting early
  BROWSE   GET  /meetings                     list with title/date/state
           GET  /meetings/search              by name and/or date range
  READ     GET  /meetings/{id}                everything about one meeting
           GET  /meetings/{id}/metadata
           GET  /meetings/{id}/transcript
           GET  /meetings/{id}/summary
           GET  /meetings/{id}/report.pdf     management PDF (auto-built)

All persistence goes through the storage backend, so every endpoint keeps
working unchanged after the Oracle 26ai migration — only the backend class
changes.
"""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, model_validator

from app.infrastructure.config import get_settings
from app.core.manager.meeting_manager import MeetingManager
from app.core.scheduler.meeting_scheduler import MeetingScheduler
from app.core.sessions.event_log import SessionEventLog
from app.infrastructure.utils.helpers import new_session_id, read_json, run_blocking, write_json
from app.infrastructure.utils.language import LANGUAGE_NAMES, resolve_report_language
from app.infrastructure.utils.logger import get_logger
from app.infrastructure.utils.models import (
    MeetingMetadata,
    MeetingSummary,
    MeetingInsights,
    ScheduledMeeting,
    SessionState,
    Transcript,
    TranscriptSegment,
)
from app.api.events import event_bus
from app.auth.auth_router import router as auth_router, get_current_user

log = get_logger(__name__)


from typing import Literal

# Language choices for a meeting. "auto" (default) lets Whisper detect the
# language and the report follows the transcript's language. The UI dropdown
# should be built from GET /config/languages so it never goes out of sync.
MeetingLanguage = Literal["auto", "bn", "en", "mixed"]

# Report-language dropdown: the user picks the language of the generated
# summary/report independently of the language actually spoken in the
# meeting. "auto" keeps the old behaviour (follow the meeting's language).
# Every other option is any language SummaryService/language.py knows how to
# write in.
_REPORT_LANGUAGE_LABELS: dict[str, str] = {
    "bn": "বাংলা", "en": "English", "hi": "हिन्दी", "ur": "اردو",
    "ar": "العربية", "es": "Español", "fr": "Français", "zh": "中文",
    "ja": "日本語",
}

_LANGUAGE_OPTIONS = [
    {"code": "auto", "label": "Auto-detect / Same as meeting", "label_bn": "স্বয়ংক্রিয় (মিটিং-এর ভাষা)"},
] + [
    {"code": code, "label": name, "label_bn": _REPORT_LANGUAGE_LABELS.get(code, name)}
    for code, name in sorted(LANGUAGE_NAMES.items(), key=lambda kv: kv[1])
]

SpokenLanguage = Literal["bn", "en"]
TranscriptSource = Literal["captions_first", "whisper_first", "captions_only"]
# Any language code SummaryService knows about, plus "auto" (= follow the
# meeting's own language). Kept as a plain str (validated below) instead of
# a Literal so new languages only need to be added to language.py, not here.
ReportLanguage = str

class CreateMeetingRequest(BaseModel):
    title: str
    meet_url: str
    start_time: datetime | None = None  # None / past => start immediately
    duration_minutes: int = 60
    spoken_language: SpokenLanguage = "bn"
    transcript_source: TranscriptSource = "captions_first"
    report_language: ReportLanguage = "auto"

    @model_validator(mode="before")
    @classmethod
    def validate_report_language(cls, values):
        if isinstance(values, dict) and values.get("report_language") is not None:
            v = str(values["report_language"]).strip().lower()
            if v and v != "auto" and v not in LANGUAGE_NAMES:
                raise ValueError(
                    f"Unsupported report_language '{v}'. Use 'auto' or one of: "
                    f"{', '.join(sorted(LANGUAGE_NAMES))}"
                )
            values["report_language"] = v or "auto"
        return values

    @model_validator(mode="before")
    @classmethod
    def clean_url(cls, values):
        if isinstance(values, dict) and "meet_url" in values:
            url = values["meet_url"]
            if isinstance(url, str):
                # Super strict cleaning: remove all quotes, all whitespace
                cleaned = url
                # Remove every possible quote character
                cleaned = cleaned.replace('`', '')
                cleaned = cleaned.replace("'", '')
                cleaned = cleaned.replace('"', '')
                cleaned = cleaned.replace('‘', '')  # Left single quote
                cleaned = cleaned.replace('’', '')  # Right single quote
                cleaned = cleaned.replace('“', '')  # Left double quote
                cleaned = cleaned.replace('”', '')  # Right double quote
                cleaned = cleaned.replace('«', '')  # Left-pointing double angle quote
                cleaned = cleaned.replace('»', '')  # Right-pointing double angle quote
                # Remove ALL whitespace characters
                cleaned = ''.join([c for c in cleaned if not c.isspace()])
                values["meet_url"] = cleaned
        return values


class BulkCreateRequest(BaseModel):
    meetings: list[CreateMeetingRequest]


def _meeting_row(meta: MeetingMetadata) -> dict:
    """Compact row for list/search responses (what a meeting list UI needs)."""
    return {
        "session_id": meta.session_id,
        "title": meta.title,
        "meet_url": meta.meet_url,
        "date": meta.actual_start or meta.scheduled_start,
        "duration_seconds": meta.duration_seconds,
        "participants": meta.unique_participants,
        "state": meta.state.value,
        "error": meta.error,
    }


def create_app(manager: MeetingManager, scheduler: MeetingScheduler) -> FastAPI:
    app = FastAPI(title="Meeting AI Assistant", version="2.0.0")
    settings = get_settings()

    # Allow the separate dashboard frontend (e.g. http://localhost:3000) to
    # call this API from the browser. Without this, the browser's preflight
    # OPTIONS request is rejected with 405 and every fetch fails with
    # "Failed to fetch". allow_origins="*" is fine for a local/single-user
    # setup; tighten it to the real dashboard origin in production.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Include auth router
    app.include_router(auth_router)

    # ------------------------------------------------------------------ #
    # Helpers
    # ------------------------------------------------------------------ #
    def _get_scheduled_meeting(session_id: str, user_id: Optional[int] = None) -> Optional[ScheduledMeeting]:
        """Get a scheduled meeting if it exists and belongs to the user."""
        for m in scheduler.upcoming:
            if m.id == session_id and (user_id is None or m.user_id == user_id):
                return m
        return None
    
      # ── Attendance Excel report ──────────────────────────────
    from app.api.attendance_api import register_attendance_routes
    register_attendance_routes(app, manager, settings, get_current_user, _get_scheduled_meeting)

    async def _load_all_metadata(user_id: Optional[int] = None) -> list[MeetingMetadata]:
        session_ids = await manager.storage.list_sessions(user_id=user_id)
        metas = await asyncio.gather(
            *(manager.storage.load_metadata(sid) for sid in session_ids)
        )
        return [m for m in metas if m is not None]

    async def _schedule_or_start(req: CreateMeetingRequest, user_id: Optional[int] = None) -> dict:
        # Clean the meet URL by removing only whitespace and control/invisible
        # characters, preserving every meaningful URL character. Teams meeting
        # links carry a passcode in the query string (e.g. "?p=ABC123") which
        # must be kept intact; the previous character-whitelist dropped "?",
        # "=" and "&", breaking Teams links. Google Meet links (no query
        # string) are unaffected.
        import unicodedata

        raw = (req.meet_url or "").strip()
        clean_meet_url = "".join(
            c
            for c in raw
            if not c.isspace()
            and not unicodedata.category(c).startswith("C")
            and not unicodedata.category(c).startswith("Z")
        )
        meeting = ScheduledMeeting(
            id=new_session_id(),
            title=req.title,
            meet_url=clean_meet_url,
            start_time=req.start_time or datetime.now(timezone.utc),
            duration_minutes=req.duration_minutes,
            spoken_language=req.spoken_language,
            transcript_source=req.transcript_source,
            report_language=req.report_language,
            caption_translation_language=None,
            user_id=user_id,
        )
        start = meeting.start_time
        if start.tzinfo is None:
            start = start.replace(tzinfo=timezone.utc)
        # Backend validation: reject meetings scheduled in the past
        if req.start_time is not None and start <= datetime.now(timezone.utc):
            raise HTTPException(status_code=400, detail="Meeting must be scheduled in the future")
        if start <= datetime.now(timezone.utc):
            await manager.start_session(meeting, user_id=user_id)
            mode = "started"
        else:
            scheduler.add_meeting(meeting)
            mode = "scheduled"
        return {"session_id": meeting.id, "title": meeting.title, "mode": mode}

    # ------------------------------------------------------------------ #
    # Health / live
    # ------------------------------------------------------------------ #
    @app.get("/health")
    async def health() -> dict:
        return {"status": "ok", "active_sessions": manager.active_count}

    @app.get("/config/languages")
    async def language_options() -> dict:
        """Options for the UI's language dropdown (default first)."""
        return {"languages": _LANGUAGE_OPTIONS, "default": "auto"}

    @app.get("/sessions/live")
    async def live_sessions(_=Depends(get_current_user)) -> dict:
        return {"sessions": manager.live_snapshots()}

    @app.post("/sessions/{session_id}/stop")
    async def stop_session(session_id: str, _=Depends(get_current_user)) -> dict:
        ok = await manager.stop_session(session_id)
        if not ok:
            raise HTTPException(status_code=404, detail="Session not running")
        return {"session_id": session_id, "stopping": True}

    # ------------------------------------------------------------------ #
    # Create
    # ------------------------------------------------------------------ #
    @app.post("/meetings")
    async def create_meeting(req: CreateMeetingRequest, current_user=Depends(get_current_user)) -> dict:
        return await _schedule_or_start(req, user_id=current_user.get("user_id"))

    @app.post("/meetings/bulk")
    async def create_meetings_bulk(req: BulkCreateRequest, current_user=Depends(get_current_user)) -> dict:
        """Start/schedule several meetings in one request.

        The manager's MAX_CONCURRENT_SESSIONS guard still applies; extra
        meetings simply wait their turn.
        """
        results = [await _schedule_or_start(m, user_id=current_user.get("user_id")) for m in req.meetings]
        return {"created": results, "count": len(results)}

    @app.get("/meetings/upcoming")
    async def upcoming(current_user=Depends(get_current_user)) -> dict:
        user_id = current_user.get("user_id")
        user_upcoming = [m for m in scheduler.upcoming if m.user_id == user_id]
        return {"meetings": [m.model_dump() for m in user_upcoming]}

    # ------------------------------------------------------------------ #
    # Browse / search
    # ------------------------------------------------------------------ #
    @app.get("/meetings")
    async def list_meetings(current_user=Depends(get_current_user)) -> dict:
        """All meetings, newest first, with the fields a list UI needs."""
        metas = await _load_all_metadata(user_id=current_user.get("user_id"))
        metas.sort(
            key=lambda m: (m.actual_start or m.scheduled_start or datetime.min.replace(tzinfo=timezone.utc)),
            reverse=True,
        )
        return {"meetings": [_meeting_row(m) for m in metas], "count": len(metas)}

    @app.get("/meetings/search")
    async def search_meetings(
        name: str | None = Query(default=None, description="Match in meeting title (case-insensitive)"),
        date_from: datetime | None = Query(default=None, description="Meetings on/after this date"),
        date_to: datetime | None = Query(default=None, description="Meetings on/before this date"),
        current_user=Depends(get_current_user),
    ) -> dict:
        """Search by meeting name and/or date range. All filters combine."""
        metas = await _load_all_metadata(user_id=current_user.get("user_id"))
        results: list[MeetingMetadata] = []
        for m in metas:
            if name and name.lower() not in (m.title or "").lower():
                continue
            when = m.actual_start or m.scheduled_start
            if date_from is not None:
                df = date_from if date_from.tzinfo else date_from.replace(tzinfo=timezone.utc)
                if when is None or when < df:
                    continue
            if date_to is not None:
                dt_ = date_to if date_to.tzinfo else date_to.replace(tzinfo=timezone.utc)
                if when is None or when > dt_:
                    continue
            results.append(m)
        results.sort(
            key=lambda m: (m.actual_start or m.scheduled_start or datetime.min.replace(tzinfo=timezone.utc)),
            reverse=True,
        )
        return {"meetings": [_meeting_row(m) for m in results], "count": len(results)}

    # ------------------------------------------------------------------ #
    # Read one meeting
    # ------------------------------------------------------------------ #
    @app.get("/meetings/{session_id}")
    async def get_meeting(session_id: str, current_user=Depends(get_current_user)) -> dict:
        """Everything about one meeting in a single call (for a detail page).

        metadata.json is only written once the meeting ends, so while a meeting
        is still running we synthesise a metadata view from the live session.
        This lets the detail page (and its live-captions tab) open mid-meeting.
        """
        user_id = current_user.get("user_id")
        # Check if session belongs to current user in storage
        user_session_ids = await manager.storage.list_sessions(user_id=user_id)
        if session_id not in user_session_ids:
            # Check if it's a live session started by the user
            live_session_ids = [s["session_id"] for s in manager.live_snapshots()]
            if session_id not in live_session_ids:
                # Check if it's a scheduled meeting
                scheduled = _get_scheduled_meeting(session_id, user_id)
                if scheduled is not None:
                    return {
                        "metadata": {
                            "session_id": session_id,
                            "title": scheduled.title,
                            "meet_url": scheduled.meet_url,
                            "language": scheduled.spoken_language,
                            "scheduled_start": scheduled.start_time,
                            "actual_start": None,
                            "actual_end": None,
                            "duration_seconds": scheduled.duration_minutes * 60.0,
                            "unique_participants": [],
                            "peak_participant_count": 0,
                            "state": "scheduled",
                            "error": None,
                        },
                        "summary": None,
                        "live": False,
                        "scheduled": True,
                        "file_urls": {}
                    }
                raise HTTPException(status_code=404, detail="Meeting not found")
        meta = await manager.storage.load_metadata(session_id)
        if meta is None:
            live = manager.get_session(session_id)
            if live is not None:
                snap = live.snapshot()
                return {
                    "metadata": {
                        "session_id": session_id,
                        "title": snap["title"],
                        "meet_url": live.meeting.meet_url,
                        "language": None,
                        "scheduled_start": None,
                        "actual_start": None,
                        "actual_end": None,
                        "duration_seconds": 0.0,
                        "unique_participants": snap["participants"],
                        "peak_participant_count": snap["peak_participants"],
                        "state": snap["state"],
                        "error": snap["error"],
                    },
                    "summary": None,
                    "live": True,
                    "file_urls": {}
                }
            # If not live, check again for scheduled
            scheduled = _get_scheduled_meeting(session_id, user_id)
            if scheduled is not None:
                return {
                    "metadata": {
                        "session_id": session_id,
                        "title": scheduled.title,
                        "meet_url": scheduled.meet_url,
                        "language": scheduled.spoken_language,
                        "scheduled_start": scheduled.start_time,
                        "actual_start": None,
                        "actual_end": None,
                        "duration_seconds": scheduled.duration_minutes * 60.0,
                        "unique_participants": [],
                        "peak_participant_count": 0,
                        "state": "scheduled",
                        "error": None,
                    },
                    "summary": None,
                    "live": False,
                    "scheduled": True,
                    "file_urls": {}
                }
            raise HTTPException(status_code=404, detail="Meeting not found")
        summary = await manager.storage.load_summary(session_id)
        
        # Get file URLs if storage supports it
        file_urls = {}
        if hasattr(manager.storage, "get_file_download_url"):
            file_urls["audio_url"] = await manager.storage.get_file_download_url(session_id, file_type="audio")
            file_urls["pdf_url"] = await manager.storage.get_file_download_url(session_id, file_type="report_pdf")
            file_urls["markdown_url"] = await manager.storage.get_file_download_url(session_id, file_type="report_md")
        
        return {
            "metadata": meta.model_dump(),
            "summary": summary.model_dump() if summary else None,
            "live": False,
            "file_urls": file_urls
        }

    @app.get("/meetings/{session_id}/audio")
    async def get_audio(session_id: str, current_user=Depends(get_current_user)):
        """Download the meeting audio file."""
        user_id = current_user.get("user_id")
        # Check if it's a scheduled meeting first
        scheduled = _get_scheduled_meeting(session_id, user_id)
        if scheduled is not None:
            raise HTTPException(status_code=404, detail="Audio not available for scheduled meeting")
        # Check if session belongs to current user
        user_session_ids = await manager.storage.list_sessions(user_id=user_id)
        if session_id not in user_session_ids:
            # Check if it's a live session started by the user
            live_session_ids = [s["session_id"] for s in manager.live_snapshots()]
            if session_id not in live_session_ids:
                raise HTTPException(status_code=404, detail="Meeting not found")
        
        if hasattr(manager.storage, "get_file_download_url"):
            download_url = await manager.storage.get_file_download_url(session_id, file_type="audio")
            if download_url:
                from fastapi.responses import RedirectResponse
                return RedirectResponse(download_url)
        
        # Fall back to local file
        audio_path = settings.session_dir(session_id) / "audio.wav"
        if not audio_path.exists():
            raise HTTPException(status_code=404, detail="Audio file not found")
        
        return FileResponse(
            path=str(audio_path),
            media_type="audio/wav",
            filename=f"meeting-audio-{session_id}.wav"
        )

    @app.get("/meetings/{session_id}/report-md")
    async def get_report_markdown(session_id: str, current_user=Depends(get_current_user)):
        """Download the meeting report in markdown format."""
        user_id = current_user.get("user_id")
        # Check if it's a scheduled meeting first
        scheduled = _get_scheduled_meeting(session_id, user_id)
        if scheduled is not None:
            raise HTTPException(status_code=404, detail="Report not available for scheduled meeting")
        # Check if session belongs to current user
        user_session_ids = await manager.storage.list_sessions(user_id=user_id)
        if session_id not in user_session_ids:
            # Check if it's a live session started by the user
            live_session_ids = [s["session_id"] for s in manager.live_snapshots()]
            if session_id not in live_session_ids:
                raise HTTPException(status_code=404, detail="Meeting not found")
        
        if hasattr(manager.storage, "get_file_download_url"):
            download_url = await manager.storage.get_file_download_url(session_id, file_type="report_md")
            if download_url:
                from fastapi.responses import RedirectResponse
                return RedirectResponse(download_url)
        
        # Fall back to local file
        md_path = settings.session_dir(session_id) / "report.md"
        if not md_path.exists():
            raise HTTPException(status_code=404, detail="Markdown report not found")
        
        return FileResponse(
            path=str(md_path),
            media_type="text/markdown",
            filename=f"meeting-report-{session_id}.md"
        )

    @app.delete("/meetings/{session_id}")
    async def delete_meeting(session_id: str, current_user=Depends(get_current_user)) -> dict:
        """Delete all data for a meeting session, or cancel a scheduled meeting."""
        user_id = current_user.get("user_id")
        # Check if it's a scheduled meeting first
        scheduled = _get_scheduled_meeting(session_id, user_id)
        if scheduled is not None:
            scheduler.cancel_meeting(session_id)
            return {"session_id": session_id, "deleted": True, "cancelled": True}
        
        # Check if session belongs to current user
        user_session_ids = await manager.storage.list_sessions(user_id=user_id)
        if session_id not in user_session_ids:
            # Check if it's a live session started by the user
            live_session_ids = [s["session_id"] for s in manager.live_snapshots()]
            if session_id not in live_session_ids:
                raise HTTPException(status_code=404, detail="Meeting not found")
        
        # First check if meeting exists
        meta = await manager.storage.load_metadata(session_id)
        if not meta:
            raise HTTPException(status_code=404, detail="Meeting not found")
        
        # Delete the meeting
        await manager.storage.delete_meeting(session_id)
        
        return {"session_id": session_id, "deleted": True}

    @app.get("/meetings/{session_id}/metadata")
    async def get_metadata(session_id: str, current_user=Depends(get_current_user)) -> dict:
        user_id = current_user.get("user_id")
        # Check if it's a scheduled meeting first
        scheduled = _get_scheduled_meeting(session_id, user_id)
        if scheduled is not None:
            return {
                "session_id": session_id,
                "title": scheduled.title,
                "meet_url": scheduled.meet_url,
                "language": scheduled.spoken_language,
                "scheduled_start": scheduled.start_time,
                "actual_start": None,
                "actual_end": None,
                "duration_seconds": scheduled.duration_minutes * 60.0,
                "unique_participants": [],
                "peak_participant_count": 0,
                "state": "scheduled",
                "error": None,
            }
        
        # Check if session belongs to current user
        user_session_ids = await manager.storage.list_sessions(user_id=user_id)
        if session_id not in user_session_ids:
            # Check if it's a live session started by the user
            live_session_ids = [s["session_id"] for s in manager.live_snapshots()]
            if session_id not in live_session_ids:
                raise HTTPException(status_code=404, detail="Meeting not found")
        
        data = await manager.storage.load_metadata(session_id)
        if data is None:
            # If live, check live session
            live = manager.get_session(session_id)
            if live is not None:
                snap = live.snapshot()
                return {
                    "session_id": session_id,
                    "title": snap["title"],
                    "meet_url": live.meeting.meet_url,
                    "language": None,
                    "scheduled_start": None,
                    "actual_start": None,
                    "actual_end": None,
                    "duration_seconds": 0.0,
                    "unique_participants": snap["participants"],
                    "peak_participant_count": snap["peak_participants"],
                    "state": snap["state"],
                    "error": snap["error"],
                }
            raise HTTPException(status_code=404, detail="Metadata not found")
        return data.model_dump()

    @app.get("/meetings/{session_id}/transcript")
    async def get_transcript(session_id: str, current_user=Depends(get_current_user)) -> dict:
        user_id = current_user.get("user_id")
        # Check if it's a scheduled meeting first
        scheduled = _get_scheduled_meeting(session_id, user_id)
        if scheduled is not None:
            raise HTTPException(status_code=404, detail="Transcript not available for scheduled meeting")
        
        # Check if session belongs to current user
        user_session_ids = await manager.storage.list_sessions(user_id=user_id)
        if session_id not in user_session_ids:
            # Check if it's a live session started by the user
            live_session_ids = [s["session_id"] for s in manager.live_snapshots()]
            if session_id not in live_session_ids:
                raise HTTPException(status_code=404, detail="Meeting not found")
        
        data = await manager.storage.load_transcript(session_id)
        if data is None:
            raise HTTPException(status_code=404, detail="Transcript not found")
        return data.model_dump()

    @app.get("/meetings/{session_id}/captions")
    async def get_captions(session_id: str, current_user=Depends(get_current_user)) -> dict:
        """Live captions while the meeting is running (read from the active
        session in memory), or the saved captions.json once it has ended.

        `live` is True while the meeting is still in progress, so the UI knows
        to keep polling; the Whisper transcript replaces these afterwards.
        """
        user_id = current_user.get("user_id")
        # Check if session belongs to current user
        user_session_ids = await manager.storage.list_sessions(user_id=user_id)
        if session_id not in user_session_ids:
            # Check if it's a live session started by the user
            live_session_ids = [s["session_id"] for s in manager.live_snapshots()]
            if session_id not in live_session_ids:
                # Check if it's a scheduled meeting
                scheduled = _get_scheduled_meeting(session_id, user_id)
                if scheduled is not None:
                    return {"captions": [], "live": False, "scheduled": True}
                raise HTTPException(status_code=404, detail="Meeting not found")

        live = manager.get_session(session_id)
        if live is not None:
            caps = live.caption_entries()
            return {"captions": [c.model_dump() for c in caps], "live": True}
        saved = await manager.storage.load_captions(session_id)
        return {"captions": [c.model_dump() for c in saved], "live": False}

    @app.get("/meetings/{session_id}/insights")
    async def get_insights(session_id: str, current_user=Depends(get_current_user)) -> dict:
        """Get pre-generated MeetingInsights for a meeting."""
        user_id = current_user.get("user_id")
        # Check if it's a scheduled meeting first
        scheduled = _get_scheduled_meeting(session_id, user_id)
        if scheduled is not None:
            raise HTTPException(status_code=404, detail="Insights not available for scheduled meeting")
        # Check if session belongs to current user
        user_session_ids = await manager.storage.list_sessions(user_id=user_id)
        if session_id not in user_session_ids:
            # Check if it's a live session started by the user
            live_session_ids = [s["session_id"] for s in manager.live_snapshots()]
            if session_id not in live_session_ids:
                raise HTTPException(status_code=404, detail="Meeting not found")
        
        data = await manager.storage.load_insights(session_id)
        if data is None:
            # If no pre-generated insights, generate them on the fly
            live = manager.get_session(session_id)
            if live is not None:
                caps = live.caption_entries()
            else:
                caps = await manager.storage.load_captions(session_id)
            if not caps:
                raise HTTPException(status_code=404, detail="No insights available for this meeting")
            from app.services.insights.insights_service import InsightsService
            data = InsightsService(session_id).generate(caps)
        return data.model_dump()

    @app.get("/meetings/{session_id}/caption-insights")
    async def get_caption_insights(session_id: str, current_user=Depends(get_current_user)) -> dict:
        """Get caption-based insights for a meeting: speaker stats,
        participation distribution, and other analytics."""
        from collections import defaultdict

        user_id = current_user.get("user_id")
        # Check if it's a scheduled meeting first
        scheduled = _get_scheduled_meeting(session_id, user_id)
        if scheduled is not None:
            raise HTTPException(status_code=404, detail="Caption insights not available for scheduled meeting")
        # Check if session belongs to current user
        user_session_ids = await manager.storage.list_sessions(user_id=user_id)
        if session_id not in user_session_ids:
            # Check if it's a live session started by the user
            live_session_ids = [s["session_id"] for s in manager.live_snapshots()]
            if session_id not in live_session_ids:
                raise HTTPException(status_code=404, detail="Meeting not found")

        # Get captions
        live = manager.get_session(session_id)
        if live is not None:
            caps = live.caption_entries()
        else:
            caps = await manager.storage.load_captions(session_id)

        if not caps:
            raise HTTPException(status_code=404, detail="No captions available for this meeting")

        # Speaker statistics
        speaker_stats = defaultdict(lambda: {
            "name": "",
            "text_length": 0,
            "caption_count": 0,
            "captions": []
        })
        total_captions = len(caps)
        total_text_length = 0

        for cap in caps:
            speaker = cap.speaker or "Unknown"
            speaker_stats[speaker]["name"] = speaker
            speaker_stats[speaker]["text_length"] += len(cap.text)
            speaker_stats[speaker]["caption_count"] += 1
            speaker_stats[speaker]["captions"].append({
                "text": cap.text,
                "timestamp": cap.timestamp.isoformat() if cap.timestamp else None
            })
            total_text_length += len(cap.text)

        # Convert to sorted list
        speakers_list = list(speaker_stats.values())
        speakers_list.sort(key=lambda x: x["text_length"], reverse=True)

        # Calculate percentages
        for s in speakers_list:
            s["text_percentage"] = round((s["text_length"] / total_text_length) * 100, 1) if total_text_length > 0 else 0
            s["caption_percentage"] = round((s["caption_count"] / total_captions) * 100, 1) if total_captions > 0 else 0
            # Don't send all captions in list, just first 5 as preview
            s["caption_preview"] = s["captions"][:5]
            del s["captions"]

        # Distribution data for charts
        distribution = []
        for s in speakers_list[:8]:
            distribution.append({
                "name": s["name"],
                "text_length": s["text_length"],
                "caption_count": s["caption_count"],
                "percentage": s["text_percentage"]
            })
        # Add "Others" if needed
        if len(speakers_list) > 8:
            others_text = sum(s["text_length"] for s in speakers_list[8:])
            others_count = sum(s["caption_count"] for s in speakers_list[8:])
            distribution.append({
                "name": "Others",
                "text_length": others_text,
                "caption_count": others_count,
                "percentage": round((others_text / total_text_length) * 100, 1) if total_text_length > 0 else 0
            })

        return {
            "session_id": session_id,
            "total_captions": total_captions,
            "total_text_length": total_text_length,
            "speakers": speakers_list,
            "distribution": distribution,
            "top_speaker": speakers_list[0] if speakers_list else None
        }

    @app.get("/meetings/{session_id}/summary")
    async def get_summary(session_id: str, current_user=Depends(get_current_user)) -> dict:
        user_id = current_user.get("user_id")
        # Check if it's a scheduled meeting first
        scheduled = _get_scheduled_meeting(session_id, user_id)
        if scheduled is not None:
            raise HTTPException(status_code=404, detail="Summary not available for scheduled meeting")
        # Check if session belongs to current user
        user_session_ids = await manager.storage.list_sessions(user_id=user_id)
        if session_id not in user_session_ids:
            # Check if it's a live session started by the user
            live_session_ids = [s["session_id"] for s in manager.live_snapshots()]
            if session_id not in live_session_ids:
                raise HTTPException(status_code=404, detail="Meeting not found")
        
        data = await manager.storage.load_summary(session_id)
        if data is None:
            raise HTTPException(status_code=404, detail="Summary not found")
        return data.model_dump()

    @app.post("/meetings/{session_id}/quick-summary")
    async def make_quick_summary(session_id: str, current_user=Depends(get_current_user)) -> dict:
        """Generate an on-demand summary from the captions captured so far.

        This is the fast "urgent" preview: it uses the live (or saved) Meet
        captions instead of waiting for the full Whisper transcript. The result
        is saved separately as quick_summary.json so it never overwrites the
        final transcript-based summary.json.
        """
        user_id = current_user.get("user_id")
        # Check if it's a scheduled meeting first
        scheduled = _get_scheduled_meeting(session_id, user_id)
        if scheduled is not None:
            raise HTTPException(status_code=404, detail="Quick summary not available for scheduled meeting")
        # Check if session belongs to current user
        user_session_ids = await manager.storage.list_sessions(user_id=user_id)
        if session_id not in user_session_ids:
            # Check if it's a live session started by the user
            live_session_ids = [s["session_id"] for s in manager.live_snapshots()]
            if session_id not in live_session_ids:
                raise HTTPException(status_code=404, detail="Meeting not found")
        
        live = manager.get_session(session_id)
        if live is not None:
            caps = live.caption_entries()
            requested_lang = live.meeting.report_language
            spoken_lang = live.meeting.spoken_language
        else:
            caps = await manager.storage.load_captions(session_id)
            requested_lang = None
            spoken_lang = None
            # The session has ended, so there's no in-memory `meeting` object
            # to read report_language/spoken_language from. Fall back to what
            # was persisted in metadata at session end.
            meta = await manager.storage.load_metadata(session_id)
            if meta is not None:
                requested_lang = meta.report_language
                spoken_lang = meta.spoken_language
        caps = [c for c in caps if c.text and c.text.strip()]
        if not caps:
            raise HTTPException(
                status_code=404,
                detail="No captions captured yet (are Meet captions ON?)",
            )

        transcript = Transcript(
            segments=[
                TranscriptSegment(start=0.0, end=0.0, text=c.text, speaker=c.speaker)
                for c in caps
            ]
        )
        # Captions never carry a detected language (transcript.language is
        # always None here), so fall back to the meeting's configured spoken
        # language — otherwise "auto" would silently default to English.
        report_language = resolve_report_language(
            requested_lang, transcript.language or spoken_lang
        )
        from app.services.summary.summary_service import SummaryService

        summary = await SummaryService(
            session_id, language=report_language
        ).summarize(transcript)
        await run_blocking(
            write_json,
            settings.session_dir(session_id) / "quick_summary.json",
            summary,
        )
        # If the final summary is missing or just a degenerate placeholder
        # ("No usable speech..."), promote this fresh caption-based summary
        # to summary.json so the Summary tab shows it too.
        try:
            existing = await manager.storage.load_summary(session_id)
            existing_overview = (existing.overview or "").strip().lower() if existing else ""
            is_placeholder = (
                existing is None
                or not existing_overview
                or existing_overview.startswith("no usable speech")
                or existing_overview.startswith("no speech was captured")
                or existing_overview.startswith("summary unavailable")
            )
            if is_placeholder and (summary.overview or "").strip():
                await manager.storage.save_summary(session_id, summary)
        except Exception:
            pass

        return {
            "summary": summary.model_dump(),
            "source": "captions",
            "caption_lines": len(caps),
        }

    @app.get("/meetings/{session_id}/quick-summary")
    async def get_quick_summary(session_id: str, current_user=Depends(get_current_user)) -> dict:
        """Return the previously generated caption-based quick summary, if any."""
        user_id = current_user.get("user_id")
        # Check if it's a scheduled meeting first
        scheduled = _get_scheduled_meeting(session_id, user_id)
        if scheduled is not None:
            raise HTTPException(status_code=404, detail="Quick summary not available for scheduled meeting")
        # Check if session belongs to current user
        user_session_ids = await manager.storage.list_sessions(user_id=user_id)
        if session_id not in user_session_ids:
            # Check if it's a live session started by the user
            live_session_ids = [s["session_id"] for s in manager.live_snapshots()]
            if session_id not in live_session_ids:
                raise HTTPException(status_code=404, detail="Meeting not found")
        
        path = settings.session_dir(session_id) / "quick_summary.json"
        if not path.exists():
            raise HTTPException(status_code=404, detail="No quick summary yet")
        return MeetingSummary(**read_json(path)).model_dump()

    @app.get("/meetings/{session_id}/report.pdf")
    async def get_report_pdf(session_id: str, current_user=Depends(get_current_user)):
        """Download the management PDF report; built on demand if missing."""
        user_id = current_user.get("user_id")
        # Check if it's a scheduled meeting first
        scheduled = _get_scheduled_meeting(session_id, user_id)
        if scheduled is not None:
            raise HTTPException(status_code=404, detail="Report not available for scheduled meeting")
        # Check if session belongs to current user
        user_session_ids = await manager.storage.list_sessions(user_id=user_id)
        if session_id not in user_session_ids:
            # Check if it's a live session started by the user
            live_session_ids = [s["session_id"] for s in manager.live_snapshots()]
            if session_id not in live_session_ids:
                raise HTTPException(status_code=404, detail="Meeting not found")
        
        # First try to get a pre-signed URL from object storage
        if hasattr(manager.storage, "get_file_download_url"):
            download_url = await manager.storage.get_file_download_url(session_id, file_type="report_pdf")
            if download_url:
                from fastapi.responses import RedirectResponse
                return RedirectResponse(download_url)
        
        # Fall back to local file if object storage URL not available
        pdf_path = settings.session_dir(session_id) / "report.pdf"
        if not pdf_path.exists():
            meta = await manager.storage.load_metadata(session_id)
            summary = await manager.storage.load_summary(session_id)
            if meta is None or summary is None:
                raise HTTPException(
                    status_code=404,
                    detail="Report not ready (metadata or summary missing)",
                )
            from app.services.report.report_service import ReportService

            await ReportService().build(meta, summary, pdf_path)
            
            # If we just built it and storage supports save_file, save it to object storage
            if hasattr(manager.storage, "save_file"):
                await manager.storage.save_file(session_id, pdf_path, "report_pdf")
                
        safe_title = "meeting-report"
        return FileResponse(
            path=str(pdf_path),
            media_type="application/pdf",
            filename=f"{safe_title}-{session_id}.pdf",
        )

    # ------------------------------------------------------------------ #
    # Session event log (Phase 5A — persistent truth stream)           #
    # ------------------------------------------------------------------ #
    @app.get("/meetings/{session_id}/events-log")
    async def get_session_event_log(session_id: str, current_user=Depends(get_current_user)) -> dict:
        """Return the persistent event log (events.jsonl) for a session.

        This is the durable truth stream: every state transition, stage
        progress event, watchdog alert, and error — persisted even after
        the process restarts.
        """
        user_id = current_user.get("user_id")
        # Check if it's a scheduled meeting first
        scheduled = _get_scheduled_meeting(session_id, user_id)
        if scheduled is not None:
            raise HTTPException(status_code=404, detail="Event log not available for scheduled meeting")
        # Check if session belongs to current user
        user_session_ids = await manager.storage.list_sessions(user_id=user_id)
        if session_id not in user_session_ids:
            # Check if it's a live session started by the user
            live_session_ids = [s["session_id"] for s in manager.live_snapshots()]
            if session_id not in live_session_ids:
                raise HTTPException(status_code=404, detail="Meeting not found")
        
        event_log = SessionEventLog(settings.session_dir(session_id))
        if not event_log.path.exists():
            raise HTTPException(status_code=404, detail="No event log for this session")
        events = event_log.read_all()
        return {
            "session_id": session_id,
            "events": [e.model_dump(mode="json") for e in events],
            "count": len(events),
        }

    # ------------------------------------------------------------------ #
    # SSE event streaming
    # ------------------------------------------------------------------ #

    _last_states: dict[str, str] = {}  # session_id -> last known state

    async def _session_event_stream(session_id: str):
        """Yield SSE events for a single session until it reaches a terminal state."""
        sub_id, queue = await event_bus.subscribe(session_id)
        try:
            while True:
                # Poll snapshot for state changes
                sess = manager.get_session(session_id)
                if sess is not None:
                    snap = sess.snapshot()
                    prev = _last_states.get(session_id)
                    cur = snap["state"]
                    if prev is not None and prev != cur:
                        await event_bus.publish(session_id, "state_change",
                                                {"from": prev, "to": cur})
                    _last_states[session_id] = cur
                    # Publish heartbeat with current counts
                    await event_bus.publish(session_id, "heartbeat", {
                        "state": cur,
                        "participants": snap.get("participants", []),
                        "peak_participants": snap.get("peak_participants", 0),
                        "captions": snap.get("captions", 0),
                        # Phase 5A: stage timing from enhanced snapshot
                        "stage_started_at": snap.get("stage_started_at"),
                        "last_progress_at": snap.get("last_progress_at"),
                        "stage_durations": snap.get("stage_durations", {}),
                    })
                else:
                    # Session ended – send final state from storage
                    meta = await manager.storage.load_metadata(session_id)
                    if meta is not None:
                        final = meta.state if hasattr(meta, "state") else "completed"
                        prev = _last_states.get(session_id)
                        if prev != final:
                            await event_bus.publish(session_id, "state_change",
                                                    {"from": prev or "unknown", "to": final})
                        _last_states.pop(session_id, None)

                # Drain queued events to the client
                try:
                    msg = await asyncio.wait_for(queue.get(), timeout=1.0)
                    yield f"data: {json.dumps(msg)}\n\n"
                except asyncio.TimeoutError:
                    yield f": keepalive\n\n"  # SSE comment to keep connection alive

                # Stop streaming after terminal state
                if session_id not in _last_states:
                    break
        finally:
            await event_bus.unsubscribe(sub_id)

    @app.get("/sessions/{session_id}/events")
    async def session_events(session_id: str, current_user=Depends(get_current_user)):
        """SSE stream for a single session's real-time events."""
        user_id = current_user.get("user_id")
        # Check if it's a scheduled meeting first
        scheduled = _get_scheduled_meeting(session_id, user_id)
        if scheduled is not None:
            raise HTTPException(status_code=404, detail="Event stream not available for scheduled meeting")
        # Check if session belongs to current user
        user_session_ids = await manager.storage.list_sessions(user_id=user_id)
        if session_id not in user_session_ids:
            # Check if it's a live session started by the user
            live_session_ids = [s["session_id"] for s in manager.live_snapshots()]
            if session_id not in live_session_ids:
                raise HTTPException(status_code=404, detail="Meeting not found")
        
        return StreamingResponse(
            _session_event_stream(session_id),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    async def _all_sessions_event_stream():
        """Yield SSE events for all live sessions."""
        sub_id, queue = await event_bus.subscribe("__all__")
        try:
            while True:
                # Check all live sessions for state changes
                for snap in manager.live_snapshots():
                    sid = snap["session_id"]
                    prev = _last_states.get(sid)
                    cur = snap["state"]
                    if prev is not None and prev != cur:
                        await event_bus.publish(sid, "state_change",
                                                {"from": prev, "to": cur})
                    _last_states[sid] = cur

                try:
                    msg = await asyncio.wait_for(queue.get(), timeout=2.0)
                    yield f"data: {json.dumps(msg)}\n\n"
                except asyncio.TimeoutError:
                    yield f": keepalive\n\n"
        finally:
            await event_bus.unsubscribe(sub_id)

    @app.get("/sessions/events")
    async def all_sessions_events(_=Depends(get_current_user)):
        """SSE stream for all live session events."""
        return StreamingResponse(
            _all_sessions_event_stream(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    # ------------------------------------------------------------------ #
    # Dashboard endpoints (Phase 1 v2)
    # ------------------------------------------------------------------ #

    @app.get("/dashboard/stats")
    async def dashboard_stats(current_user=Depends(get_current_user)) -> dict:
        """Aggregate KPI stats for the dashboard hero section."""
        from datetime import timedelta

        metas = await _load_all_metadata(user_id=current_user.get("user_id"))
        now = datetime.now(timezone.utc)
        today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        week_ago = now - timedelta(days=7)

        meetings_today = 0
        hours_recorded = 0.0
        summaries_count = 0
        action_items_total = 0
        completed_count = 0
        failed_count = 0
        completed_this_week = 0
        sentiments: list[str] = []

        for m in metas:
            start = m.actual_start or m.scheduled_start
            # Meetings today
            if start and start >= today_start:
                meetings_today += 1

            # Hours recorded (completed meetings)
            if m.state == SessionState.COMPLETED:
                hours_recorded += m.duration_seconds / 3600.0
                completed_count += 1
                if start and start >= week_ago:
                    completed_this_week += 1

            if m.state == SessionState.FAILED:
                failed_count += 1

            # Load summary for sentiment + action items
            summary = await manager.storage.load_summary(m.session_id)
            if summary is not None:
                summaries_count += 1
                action_items_total += len(summary.action_items)
                if summary.sentiment:
                    sentiments.append(summary.sentiment)

        # Most common sentiment
        avg_sentiment = None
        if sentiments:
            from collections import Counter
            avg_sentiment = Counter(sentiments).most_common(1)[0][0]

        # Success rate
        total_terminal = completed_count + failed_count
        success_rate = (completed_count / total_terminal * 100) if total_terminal > 0 else 0.0

        # Scheduled today (upcoming)
        user_id = current_user.get("user_id")
        user_upcoming = [m for m in scheduler.upcoming if m.user_id == user_id]
        scheduled_today = len([
            m for m in user_upcoming
            if m.start_time.date() == now.date()
        ])

        return {
            "meetings_today": meetings_today,
            "hours_recorded": round(hours_recorded, 2),
            "summaries_generated": summaries_count,
            "action_items_pending": action_items_total,
            "active_now": manager.active_count,
            "scheduled_today": scheduled_today,
            "completed_this_week": completed_this_week,
            "avg_sentiment": avg_sentiment,
            "success_rate": round(success_rate, 1),
        }

    @app.get("/dashboard/activity")
    async def dashboard_activity(current_user=Depends(get_current_user)) -> dict:
        """Recent activity events across all meetings (last 20)."""
        metas = await _load_all_metadata(user_id=current_user.get("user_id"))
        events: list[dict] = []

        for m in metas:
            start = m.actual_start or m.scheduled_start
            state = m.state.value if hasattr(m.state, 'value') else str(m.state)

            # Generate events from metadata timestamps
            if m.actual_start:
                events.append({
                    "session_id": m.session_id,
                    "title": m.title,
                    "event": "meeting_started",
                    "timestamp": m.actual_start.isoformat(),
                    "state": state,
                })
            if m.actual_end:
                events.append({
                    "session_id": m.session_id,
                    "title": m.title,
                    "event": "completed" if state == "completed" else "meeting_ended",
                    "timestamp": m.actual_end.isoformat(),
                    "state": state,
                })

            # Check for summary
            summary = await manager.storage.load_summary(m.session_id)
            if summary:
                events.append({
                    "session_id": m.session_id,
                    "title": m.title,
                    "event": "summary_generated",
                    "timestamp": summary.generated_at.isoformat(),
                    "state": state,
                })

        # Sort by timestamp desc, take last 20
        events.sort(key=lambda e: e["timestamp"], reverse=True)
        return {"events": events[:20]}

    @app.get("/dashboard/recent-reports")
    async def dashboard_recent_reports(current_user=Depends(get_current_user)) -> dict:
        """Last 5 completed meetings with summary previews."""
        metas = await _load_all_metadata(user_id=current_user.get("user_id"))
        completed = [
            m for m in metas
            if (m.state == SessionState.COMPLETED or m.state == SessionState.SUMMARIZING
                or m.state == SessionState.TRANSCRIBING)
        ]
        # Sort newest first
        completed.sort(
            key=lambda m: (m.actual_start or m.scheduled_start or datetime.min.replace(tzinfo=timezone.utc)),
            reverse=True,
        )

        reports: list[dict] = []
        for m in completed[:5]:
            summary = await manager.storage.load_summary(m.session_id)
            overview_preview = ""
            sentiment = None
            if summary:
                overview_preview = summary.overview[:150] if summary.overview else ""
                sentiment = summary.sentiment
            reports.append({
                "session_id": m.session_id,
                "title": m.title,
                "date": (m.actual_start or m.scheduled_start or ""),
                "sentiment": sentiment,
                "overview_preview": overview_preview,
            })

        # Convert date to ISO string
        for r in reports:
            if isinstance(r["date"], datetime):
                r["date"] = r["date"].isoformat()
            elif not r["date"]:
                r["date"] = None

        return {"reports": reports}

    # ------------------------------------------------------------------ #
    # Analytics endpoints (Phase 2)
    # ------------------------------------------------------------------ #

    @app.get("/analytics/overview")
    async def analytics_overview(current_user=Depends(get_current_user)) -> dict:
        """Aggregated analytics for the last 6 months."""
        from datetime import timedelta
        from collections import Counter, defaultdict

        metas = await _load_all_metadata(user_id=current_user.get("user_id"))
        now = datetime.now(timezone.utc)
        six_months_ago = now - timedelta(days=180)

        # Filter to last 6 months
        recent = []
        for m in metas:
            start = m.actual_start or m.scheduled_start
            if start and start >= six_months_ago:
                recent.append(m)
            elif start is None:
                recent.append(m)  # include undated

        total_meetings = len(recent)
        completed = sum(1 for m in recent if m.state == SessionState.COMPLETED)
        failed = sum(1 for m in recent if m.state == SessionState.FAILED)
        total_hours = sum(m.duration_seconds / 3600 for m in recent if m.state == SessionState.COMPLETED)
        durations = [m.duration_seconds for m in recent if m.duration_seconds > 0]
        avg_duration_min = (sum(durations) / len(durations) / 60) if durations else 0
        participants = [len(m.unique_participants) for m in recent]
        avg_participants = (sum(participants) / len(participants)) if participants else 0

        # Meetings by state
        state_counts: dict[str, int] = {}
        for m in recent:
            s = m.state.value if hasattr(m.state, 'value') else str(m.state)
            state_counts[s] = state_counts.get(s, 0) + 1

        # Monthly trend (last 6 months)
        monthly: dict[str, dict] = {}
        for i in range(6):
            d = now - timedelta(days=30 * (5 - i))
            key = d.strftime("%Y-%m")
            monthly[key] = {"month": key, "count": 0, "hours": 0.0}
        for m in recent:
            start = m.actual_start or m.scheduled_start
            if start:
                key = start.strftime("%Y-%m")
                if key in monthly:
                    monthly[key]["count"] += 1
                    if m.state == SessionState.COMPLETED:
                        monthly[key]["hours"] += m.duration_seconds / 3600
        monthly_trend = [monthly[k] for k in sorted(monthly.keys())]
        for entry in monthly_trend:
            entry["hours"] = round(entry["hours"], 1)

        # Sentiment distribution
        sentiment_dist: dict[str, int] = {"positive": 0, "negative": 0, "neutral": 0, "mixed": 0}
        for m in recent:
            summary = await manager.storage.load_summary(m.session_id)
            if summary and summary.sentiment:
                s = summary.sentiment
                if s in sentiment_dist:
                    sentiment_dist[s] += 1

        # Top participants
        name_counter: Counter = Counter()
        for m in recent:
            for name in m.unique_participants:
                name_counter[name] += 1
        top_participants = [
            {"name": name, "appearances": count}
            for name, count in name_counter.most_common(10)
        ]

        return {
            "period": {"from": six_months_ago.isoformat(), "to": now.isoformat()},
            "total_meetings": total_meetings,
            "completed": completed,
            "failed": failed,
            "total_hours": round(total_hours, 2),
            "avg_duration_minutes": round(avg_duration_min, 1),
            "avg_participants": round(avg_participants, 1),
            "meetings_by_state": state_counts,
            "monthly_trend": monthly_trend,
            "sentiment_distribution": sentiment_dist,
            "top_participants": top_participants,
        }

    @app.get("/analytics/sentiment-trend")
    async def analytics_sentiment_trend(current_user=Depends(get_current_user)) -> dict:
        """Sentiment counts grouped by month for the last 6 months."""
        from datetime import timedelta

        metas = await _load_all_metadata(user_id=current_user.get("user_id"))
        now = datetime.now(timezone.utc)
        six_months_ago = now - timedelta(days=180)

        # Build month buckets
        monthly: dict[str, dict] = {}
        for i in range(6):
            d = now - timedelta(days=30 * (5 - i))
            key = d.strftime("%Y-%m")
            monthly[key] = {"month": key, "positive": 0, "negative": 0, "neutral": 0, "mixed": 0}

        for m in metas:
            start = m.actual_start or m.scheduled_start
            if not start or start < six_months_ago:
                continue
            summary = await manager.storage.load_summary(m.session_id)
            if summary and summary.sentiment:
                key = start.strftime("%Y-%m")
                if key in monthly and summary.sentiment in monthly[key]:
                    monthly[key][summary.sentiment] += 1

        trend = [monthly[k] for k in sorted(monthly.keys())]
        return {"trend": trend}

    # ------------------------------------------------------------------ #
    # Action Items endpoints (Phase 2)
    # ------------------------------------------------------------------ #

    @app.get("/action-items")
    async def list_action_items(current_user=Depends(get_current_user)) -> dict:
        """Aggregate action items from all summaries."""
        metas = await _load_all_metadata(user_id=current_user.get("user_id"))
        items: list[dict] = []
        pending = 0
        done = 0

        for m in metas:
            summary = await manager.storage.load_summary(m.session_id)
            if not summary:
                continue
            start = m.actual_start or m.scheduled_start
            for idx, ai in enumerate(summary.action_items):
                status = getattr(ai, 'status', None) or 'pending'
                if status == 'done':
                    done += 1
                else:
                    pending += 1
                items.append({
                    "session_id": m.session_id,
                    "meeting_title": m.title,
                    "meeting_date": start.isoformat() if start else None,
                    "index": idx,
                    "description": ai.description,
                    "owner": ai.owner,
                    "due": ai.due,
                    "status": status,
                })

        # Sort: pending first, then by due date
        items.sort(key=lambda x: (
            0 if x["status"] == "pending" else 1,
            x["due"] or "9999",
            x["meeting_date"] or "9999",
        ))

        return {
            "items": items,
            "total": len(items),
            "pending": pending,
            "done": done,
        }

    @app.patch("/action-items/{session_id}/{index}")
    async def update_action_item(session_id: str, index: int, body: dict, current_user=Depends(get_current_user)) -> dict:
        """Update the status of a specific action item in a summary."""
        # Check if session belongs to current user
        user_session_ids = await manager.storage.list_sessions(user_id=current_user.get("user_id"))
        if session_id not in user_session_ids:
            raise HTTPException(status_code=404, detail="Meeting not found")
        
        summary = await manager.storage.load_summary(session_id)
        if summary is None:
            raise HTTPException(status_code=404, detail="Summary not found")
        if index < 0 or index >= len(summary.action_items):
            raise HTTPException(status_code=404, detail="Action item index out of range")

        new_status = body.get("status", "pending")
        if new_status not in ("pending", "done"):
            raise HTTPException(status_code=400, detail="Status must be 'pending' or 'done'")

        summary.action_items[index].status = new_status
        await manager.storage.save_summary(session_id, summary)

        ai = summary.action_items[index]
        return {
            "session_id": session_id,
            "index": index,
            "description": ai.description,
            "status": new_status,
        }

    # ------------------------------------------------------------------ #
    # Reports Center endpoint (Phase 2)
    # ------------------------------------------------------------------ #

    @app.get("/reports")
    async def list_reports(current_user=Depends(get_current_user)) -> dict:
        """List all meetings that have at least one artifact."""
        metas = await _load_all_metadata(user_id=current_user.get("user_id"))
        reports: list[dict] = []

        for m in metas:
            summary = await manager.storage.load_summary(m.session_id)
            transcript = await manager.storage.load_transcript(m.session_id)
            pdf_path = settings.session_dir(m.session_id) / "report.pdf"
            has_report = pdf_path.exists()

            has_summary = summary is not None
            has_transcript = transcript is not None

            if not (has_summary or has_transcript or has_report):
                continue

            overview_preview = ""
            sentiment = None
            if summary:
                overview_preview = summary.overview[:150] if summary.overview else ""
                sentiment = summary.sentiment

            start = m.actual_start or m.scheduled_start
            reports.append({
                "session_id": m.session_id,
                "title": m.title,
                "date": start.isoformat() if isinstance(start, datetime) else (start or None),
                "state": m.state.value if hasattr(m.state, 'value') else str(m.state),
                "has_summary": has_summary,
                "has_transcript": has_transcript,
                "has_report": has_report,
                "overview_preview": overview_preview,
                "sentiment": sentiment,
            })

        # Sort newest first
        reports.sort(key=lambda r: r["date"] or "", reverse=True)
        return {"reports": reports, "count": len(reports)}

    # ------------------------------------------------------------------ #
    # AI Insights endpoints (Phase 3)                                    #
    # ------------------------------------------------------------------ #

    @app.get("/insights")
    async def list_insights(current_user=Depends(get_current_user)) -> dict:
        """Aggregate AI insights from all meeting data: recurring risks,
        overdue action items, meeting trends, and detected patterns."""
        from datetime import timedelta
        from collections import Counter

        metas = await _load_all_metadata(user_id=current_user.get("user_id"))
        now = datetime.now(timezone.utc)
        insights: list[dict] = []

        # Collect data from all summaries
        all_risks: list[dict] = []
        all_action_items: list[dict] = []
        monthly_counts: dict[str, int] = {}
        sentiment_counts: dict[str, int] = {}
        blocker_keywords = Counter()
        risk_keywords = Counter()

        for m in metas:
            start = m.actual_start or m.scheduled_start
            month_key = start.strftime("%Y-%m") if start else None
            if month_key:
                monthly_counts[month_key] = monthly_counts.get(month_key, 0) + 1

            summary = await manager.storage.load_summary(m.session_id)
            if not summary:
                continue

            if summary.sentiment:
                sentiment_counts[summary.sentiment] = sentiment_counts.get(summary.sentiment, 0) + 1

            # Collect risks with meeting ref
            for risk in summary.risks:
                all_risks.append({"risk": risk, "session_id": m.session_id, "title": m.title, "date": start})
                risk_keywords[risk.lower()] = risk_keywords.get(risk.lower(), 0) + 1

            # Collect action items
            for ai in summary.action_items:
                status = getattr(ai, 'status', None) or 'pending'
                all_action_items.append({
                    "item": ai, "session_id": m.session_id, "title": m.title,
                    "due": ai.due, "status": status, "date": start,
                })

        # 1. Overdue action items
        overdue_count = 0
        overdue_meetings: list[str] = []
        today_str = now.strftime("%Y-%m-%d")
        for entry in all_action_items:
            due = entry["due"]
            if due and entry["status"] == "pending":
                # Normalise ISO date comparison
                due_str = due[:10] if len(due) >= 10 else due
                if due_str < today_str:
                    overdue_count += 1
                    if entry["title"] not in overdue_meetings:
                        overdue_meetings.append(entry["title"])

        if overdue_count > 0:
            insights.append({
                "category": "overdue",
                "title": f"{overdue_count} Overdue Action Item{'' if overdue_count == 1 else 's'}",
                "description": (
                    f"{overdue_count} action item{'s' if overdue_count > 1 else ''} "
                    f"{'are' if overdue_count > 1 else 'is'} past their due date. "
                    f"Affected meetings: {', '.join(overdue_meetings[:5])}."
                ),
                "severity": "warning",
                "meeting_refs": [e["session_id"] for e in all_action_items if e["status"] == "pending" and e["due"] and e["due"][:10] < today_str][:10],
                "date": now.isoformat(),
            })

        # 2. Recurring risks (same risk text appearing in multiple meetings)
        risk_text_counts: Counter = Counter()
        risk_meeting_ids: dict[str, list[str]] = {}
        for r in all_risks:
            text = r["risk"][:80]  # normalise to first 80 chars
            risk_text_counts[text] += 1
            if text not in risk_meeting_ids:
                risk_meeting_ids[text] = []
            risk_meeting_ids[text].append(r["session_id"])

        for text, count in risk_text_counts.most_common(5):
            if count >= 2:
                full_text = next(r["risk"] for r in all_risks if r["risk"][:80] == text)
                insights.append({
                    "category": "risk",
                    "title": f"Recurring Risk Detected ({count}x)",
                    "description": (
                        f"The risk \"{full_text}\" has been flagged in {count} meetings. "
                        f"This may indicate a systemic issue that needs attention."
                    ),
                    "severity": "critical" if count >= 3 else "warning",
                    "meeting_refs": risk_meeting_ids[text][:10],
                    "date": now.isoformat(),
                })

        # 3. Meeting volume trend insight
        sorted_months = sorted(monthly_counts.keys())
        if len(sorted_months) >= 2:
            last_month = sorted_months[-1]
            prev_month = sorted_months[-2]
            last_count = monthly_counts[last_month]
            prev_count = monthly_counts[prev_month]
            if prev_count > 0:
                change_pct = ((last_count - prev_count) / prev_count) * 100
                if abs(change_pct) >= 20:
                    direction = "increased" if change_pct > 0 else "decreased"
                    insights.append({
                        "category": "trend",
                        "title": f"Meeting Volume {direction.capitalize()} by {abs(change_pct):.0f}%",
                        "description": (
                            f"Meeting volume has {direction} from {prev_count} "
                            f"({prev_month}) to {last_count} ({last_month}). "
                            f"{'Consider reviewing meeting necessity.' if change_pct > 0 else 'This may indicate fewer touchpoints.'}"
                        ),
                        "severity": "info",
                        "meeting_refs": [],
                        "date": now.isoformat(),
                    })

        # 4. Negative sentiment clustering
        neg_count = sentiment_counts.get("negative", 0)
        total_sentiment = sum(sentiment_counts.values())
        if total_sentiment > 0 and neg_count > 0:
            neg_pct = (neg_count / total_sentiment) * 100
            if neg_pct >= 20:
                insights.append({
                    "category": "pattern",
                    "title": f"{neg_pct:.0f}% of Meetings Show Negative Sentiment",
                    "description": (
                        f"{neg_count} out of {total_sentiment} meetings with sentiment data "
                        f"were rated negative. Review these meetings for common friction points."
                    ),
                    "severity": "warning" if neg_pct >= 40 else "info",
                    "meeting_refs": [],
                    "date": now.isoformat(),
                })

        # 5. Pending action item volume
        pending_count = sum(1 for e in all_action_items if e["status"] == "pending")
        total_items = len(all_action_items)
        if total_items > 0 and pending_count > 5:
            insights.append({
                "category": "blocker",
                "title": f"{pending_count} Pending Action Items",
                "description": (
                    f"There are {pending_count} action items still pending out of {total_items} total. "
                    f"High pending counts may indicate unresolved blockers across teams."
                ),
                "severity": "warning" if pending_count > 10 else "info",
                "meeting_refs": [e["session_id"] for e in all_action_items if e["status"] == "pending"][:10],
                "date": now.isoformat(),
            })

        # 6. Total risks detected
        if all_risks:
            insights.append({
                "category": "risk",
                "title": f"{len(all_risks)} Risks Detected Across All Meetings",
                "description": (
                    f"A total of {len(all_risks)} risks have been identified across "
                    f"{len(set(r['session_id'] for r in all_risks))} meetings. "
                    f"Review the Reports page for details."
                ),
                "severity": "critical" if len(all_risks) > 10 else "warning" if len(all_risks) > 3 else "info",
                "meeting_refs": list(set(r["session_id"] for r in all_risks))[:10],
                "date": now.isoformat(),
            })

        # Sort: critical > warning > info
        severity_order = {"critical": 0, "warning": 1, "info": 2}
        insights.sort(key=lambda x: severity_order.get(x["severity"], 9))

        # Summary text
        summary_text = (
            f"Analyzed {len(metas)} meetings. Found {len(insights)} insight(s): "
            f"{sum(1 for i in insights if i['severity'] == 'critical')} critical, "
            f"{sum(1 for i in insights if i['severity'] == 'warning')} warnings, "
            f"{sum(1 for i in insights if i['severity'] == 'info')} informational."
        )

        return {
            "insights": insights,
            "generated_at": now.isoformat(),
            "summary": summary_text,
            "total_meetings_analyzed": len(metas),
        }

    @app.get("/insights/generate")
    async def generate_insight_summary() -> dict:
        """Use the LLM to generate a natural-language insight summary from recent
        meeting data. Falls back to a rule-based summary if LLM is unavailable."""
        from datetime import timedelta

        metas = await _load_all_metadata()
        now = datetime.now(timezone.utc)
        thirty_days_ago = now - timedelta(days=30)

        # Get recent summaries for LLM context
        context_parts: list[str] = []
        for m in metas:
            start = m.actual_start or m.scheduled_start
            if start and start >= thirty_days_ago:
                summary = await manager.storage.load_summary(m.session_id)
                if summary and summary.overview:
                    context_parts.append(
                        f"Meeting: {m.title}\n"
                        f"Overview: {summary.overview[:300]}\n"
                        f"Risks: {', '.join(summary.risks) if summary.risks else 'None'}\n"
                        f"Sentiment: {summary.sentiment or 'N/A'}"
                    )

        if not context_parts:
            return {
                "generated_summary": "Not enough meeting data in the last 30 days to generate insights.",
                "meetings_analyzed": 0,
                "source": "none",
            }

        # Try LLM generation
        try:
            from app.services.llm.llm_service import LLMService
            prompt = (
                "You are a meeting intelligence analyst. Analyze the following meeting summaries "
                "from the last 30 days and provide 3-5 concise, actionable insights. Focus on:\n"
                "- Recurring themes or topics\n"
                "- Potential risks or blockers\n"
                "- Positive trends worth highlighting\n"
                "- Recommendations for improvement\n\n"
                "Format each insight as a short paragraph. Be specific with data when possible.\n\n"
                "---\n\n" + "\n\n".join(context_parts[:15])
            )
            llm = LLMService()
            result = await run_blocking(llm.generate, prompt)
            return {
                "generated_summary": result.strip(),
                "meetings_analyzed": len(context_parts),
                "source": "llm",
            }
        except Exception:
            # Fallback: rule-based summary
            return {
                "generated_summary": (
                    f"In the last 30 days, {len(context_parts)} meeting(s) were analyzed. "
                    f"Review the Analytics page for volume trends and the Action Items page "
                    f"for pending tasks."
                ),
                "meetings_analyzed": len(context_parts),
                "source": "rule_based",
            }

    # ------------------------------------------------------------------ #
    # Speaker Analytics endpoint (Phase 3)                               #
    # ------------------------------------------------------------------ #

    @app.get("/speakers/analytics")
    async def speaker_analytics() -> dict:
        """Aggregate per-speaker metrics from all transcripts:
        speaking time, appearances, sentiment, and meeting list."""
        from collections import defaultdict

        metas = await _load_all_metadata()

        # Accumulator per speaker
        speaker_data: dict[str, dict] = defaultdict(lambda: {
            "name": "",
            "total_speaking_seconds": 0.0,
            "appearances": 0,
            "meetings": [],
            "sentiments": [],
        })

        for m in metas:
            transcript = await manager.storage.load_transcript(m.session_id)
            summary = await manager.storage.load_summary(m.session_id)
            start = m.actual_start or m.scheduled_start

            # Track which speakers appear in this meeting
            meeting_speakers: set[str] = set()

            if transcript:
                for seg in transcript.segments:
                    speaker = seg.speaker or seg.text.split(":")[0].strip() if ":" in seg.text else None
                    if not speaker:
                        continue
                    speaker = speaker.strip()
                    if not speaker or len(speaker) > 80:
                        continue

                    duration = max(0.0, seg.end - seg.start)
                    speaker_data[speaker]["total_speaking_seconds"] += duration
                    meeting_speakers.add(speaker)

            # Also check captions if no transcript
            if not transcript:
                caps = await manager.storage.load_captions(m.session_id)
                for cap in caps:
                    speaker = cap.speaker
                    if not speaker or speaker == "Unknown":
                        continue
                    meeting_speakers.add(speaker)
                    # Estimate ~3 seconds per caption line
                    speaker_data[speaker]["total_speaking_seconds"] += 3.0

            # Update appearances and meeting refs for speakers in this meeting
            for speaker in meeting_speakers:
                speaker_data[speaker]["appearances"] += 1
                meeting_title = m.title or m.session_id
                if meeting_title not in speaker_data[speaker]["meetings"]:
                    speaker_data[speaker]["meetings"].append(meeting_title)
                if summary and summary.sentiment:
                    speaker_data[speaker]["sentiments"].append(summary.sentiment)

        # Build final list
        speakers: list[dict] = []
        for name, data in speaker_data.items():
            # Most common sentiment for this speaker
            avg_sentiment = None
            if data["sentiments"]:
                from collections import Counter
                avg_sentiment = Counter(data["sentiments"]).most_common(1)[0][0]

            speakers.append({
                "name": name,
                "total_speaking_seconds": round(data["total_speaking_seconds"], 1),
                "appearances": data["appearances"],
                "avg_sentiment": avg_sentiment,
                "meetings": data["meetings"][:10],
            })

        # Sort by total speaking time desc
        speakers.sort(key=lambda s: s["total_speaking_seconds"], reverse=True)

        # Top speakers (top 10)
        top_speakers = speakers[:10]

        # Distribution for pie chart (top 8 + Others)
        total_time = sum(s["total_speaking_seconds"] for s in speakers)
        distribution: list[dict] = []
        if total_time > 0:
            top8 = speakers[:8]
            others_time = sum(s["total_speaking_seconds"] for s in speakers[8:])
            for s in top8:
                distribution.append({
                    "name": s["name"],
                    "seconds": s["total_speaking_seconds"],
                    "percentage": round((s["total_speaking_seconds"] / total_time) * 100, 1),
                })
            if others_time > 0:
                distribution.append({
                    "name": "Others",
                    "seconds": round(others_time, 1),
                    "percentage": round((others_time / total_time) * 100, 1),
                })

        return {
            "speakers": speakers,
            "top_speakers": top_speakers,
            "distribution": distribution,
            "total_speakers": len(speakers),
            "total_speaking_seconds": round(total_time, 1),
        }

    # ------------------------------------------------------------------ #
    # Team Productivity endpoint (Phase 3)                               #
    # ------------------------------------------------------------------ #

    @app.get("/team/productivity")
    async def team_productivity() -> dict:
        """Compute team-level productivity metrics: completion rate,
        action item rate, meeting frequency, and efficiency score."""
        from datetime import timedelta
        from collections import defaultdict

        metas = await _load_all_metadata()
        now = datetime.now(timezone.utc)

        total = len(metas)
        completed = sum(1 for m in metas if m.state == SessionState.COMPLETED)
        failed = sum(1 for m in metas if m.state == SessionState.FAILED)
        completion_rate = round((completed / total * 100) if total > 0 else 0, 1)

        # Action item stats
        total_action_items = 0
        done_action_items = 0
        monthly_actions: dict[str, dict] = {}

        for m in metas:
            summary = await manager.storage.load_summary(m.session_id)
            start = m.actual_start or m.scheduled_start
            month_key = start.strftime("%Y-%m") if start else None

            if summary:
                for ai in summary.action_items:
                    total_action_items += 1
                    status = getattr(ai, 'status', None) or 'pending'
                    if status == 'done':
                        done_action_items += 1
                    if month_key:
                        if month_key not in monthly_actions:
                            monthly_actions[month_key] = {"month": month_key, "pending": 0, "done": 0}
                        if status == 'done':
                            monthly_actions[month_key]["done"] += 1
                        else:
                            monthly_actions[month_key]["pending"] += 1

        action_completion_rate = round(
            (done_action_items / total_action_items * 100) if total_action_items > 0 else 0, 1
        )

        # Meeting frequency (weekly trend over last 12 weeks)
        weekly_trend: dict[str, dict] = {}
        for i in range(12):
            week_start = now - timedelta(weeks=11 - i)
            week_key = week_start.strftime("%Y-W%W")
            weekly_trend[week_key] = {"week": week_key, "meetings": 0, "completed": 0, "hours": 0.0}

        for m in metas:
            start = m.actual_start or m.scheduled_start
            if not start:
                continue
            week_key = start.strftime("%Y-W%W")
            if week_key in weekly_trend:
                weekly_trend[week_key]["meetings"] += 1
                if m.state == SessionState.COMPLETED:
                    weekly_trend[week_key]["completed"] += 1
                    weekly_trend[week_key]["hours"] += m.duration_seconds / 3600

        weekly_list = [weekly_trend[k] for k in sorted(weekly_trend.keys())]
        for entry in weekly_list:
            entry["hours"] = round(entry["hours"], 1)

        # Average meetings per week (last 12 weeks)
        total_weekly_meetings = sum(w["meetings"] for w in weekly_list)
        meetings_per_week = round(total_weekly_meetings / 12, 1) if weekly_list else 0

        # Average attendees
        participant_counts = [len(m.unique_participants) for m in metas if m.unique_participants]
        avg_attendees = round(sum(participant_counts) / len(participant_counts), 1) if participant_counts else 0

        # Decision velocity: ratio of meetings that have decisions vs total with summaries
        meetings_with_decisions = 0
        meetings_with_summaries = 0
        total_decisions = 0
        total_risks = 0
        for m in metas:
            summary = await manager.storage.load_summary(m.session_id)
            if summary:
                meetings_with_summaries += 1
                if summary.decisions:
                    meetings_with_decisions += 1
                    total_decisions += len(summary.decisions)
                total_risks += len(summary.risks)

        decision_velocity = round(
            (meetings_with_decisions / meetings_with_summaries * 100) if meetings_with_summaries > 0 else 0, 1
        )

        # Team efficiency score (composite 0-100)
        # = completion_rate * 0.3 + action_completion_rate * 0.3 + decision_velocity * 0.2 + sentiment_health * 0.2
        sentiment_health = 50  # default neutral
        sentiment_positive = 0
        sentiment_total = 0
        for m in metas:
            summary = await manager.storage.load_summary(m.session_id)
            if summary and summary.sentiment:
                sentiment_total += 1
                if summary.sentiment == "positive":
                    sentiment_positive += 1
        if sentiment_total > 0:
            sentiment_health = round((sentiment_positive / sentiment_total) * 100, 1)

        efficiency_score = round(
            completion_rate * 0.3 + action_completion_rate * 0.3 +
            decision_velocity * 0.2 + sentiment_health * 0.2, 1
        )

        # Monthly action items sorted
        monthly_action_list = [monthly_actions[k] for k in sorted(monthly_actions.keys())]

        return {
            "completion_rate": completion_rate,
            "action_completion_rate": action_completion_rate,
            "meetings_per_week": meetings_per_week,
            "avg_attendees": avg_attendees,
            "decision_velocity": decision_velocity,
            "total_meetings": total,
            "completed": completed,
            "failed": failed,
            "total_action_items": total_action_items,
            "done_action_items": done_action_items,
            "pending_action_items": total_action_items - done_action_items,
            "total_risks": total_risks,
            "total_decisions": total_decisions,
            "sentiment_health": sentiment_health,
            "efficiency_score": efficiency_score,
            "weekly_trend": weekly_list,
            "monthly_action_items": monthly_action_list,
        }

    return app