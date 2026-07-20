"""Shared domain models and enums.

These pydantic models are the contract between every component in the
pipeline (tracker, captions, transcriber, summary, storage, dashboard).
Centralising them keeps serialization consistent and makes the eventual
Redis/Oracle migration a matter of reading/writing these same shapes.
"""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field, model_validator


def utcnow() -> datetime:
    """Timezone-aware UTC now (avoids naive-datetime bugs)."""
    return datetime.now(timezone.utc)


class SessionState(str, Enum):
    """Lifecycle states for a single meeting session."""

    PENDING = "pending"
    JOINING = "joining"
    ACTIVE = "active"
    LEAVING = "leaving"
    RECORDING_DONE = "recording_done"
    TRANSCRIBING = "transcribing"
    SUMMARIZING = "summarizing"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class ParticipantAction(str, Enum):
    JOIN = "join"
    LEAVE = "leave"


class ScheduledMeeting(BaseModel):
    """A meeting the scheduler is expected to run."""

    id: str
    title: str
    meet_url: str
    start_time: datetime
    duration_minutes: int = 60
    spoken_language: Optional[str] = None
    transcript_source: Optional[str] = "captions_first"
    report_language: Optional[str] = "auto"
    caption_translation_language: Optional[str] = None
    enabled: bool = True
    user_id: Optional[int] = None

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


class ParticipantEvent(BaseModel):
    """A single join/leave event in the participant timeline."""

    name: str
    action: ParticipantAction
    timestamp: datetime = Field(default_factory=utcnow)


class CaptionEntry(BaseModel):
    """A finalised live-caption line captured from the Meet UI."""

    speaker: str = "Unknown"
    text: str
    timestamp: datetime = Field(default_factory=utcnow)


class TranscriptSegment(BaseModel):
    """A time-aligned segment produced by Whisper."""

    start: float
    end: float
    text: str
    speaker: Optional[str] = None


class Transcript(BaseModel):
    """Full transcription result for one meeting."""

    language: Optional[str] = None
    duration: float = 0.0
    segments: list[TranscriptSegment] = Field(default_factory=list)

    @property
    def full_text(self) -> str:
        return "\n".join(seg.text.strip() for seg in self.segments if seg.text.strip())


class MeetingParticipant(BaseModel):
    """Final participant roster entry for a meeting."""

    name: str
    first_seen: Optional[datetime] = None
    last_seen: Optional[datetime] = None
    source: Optional[str] = None


class MeetingEmbeddingChunk(BaseModel):
    """One persisted chunk row from the vector-ready meeting_embeddings table."""

    chunk_index: int
    start_sec: Optional[float] = None
    end_sec: Optional[float] = None
    token_count: Optional[int] = None
    content_type: Optional[str] = None
    content_text: str = ""
    model_provider: Optional[str] = None
    model_name: Optional[str] = None
    embedding_dimension: Optional[int] = None
    embedding: list[float] = Field(default_factory=list)
    created_at: Optional[datetime] = None


class LoginLogEntry(BaseModel):
    """One login attempt persisted in login_logs."""

    employee_id: Optional[str] = None
    status: str
    login_time: datetime
    ip_address: Optional[str] = None


class MeetingMetadata(BaseModel):
    """Descriptive metadata about a single meeting run."""

    session_id: str
    title: str
    meet_url: str
    # Language Whisper detected for the meeting audio (ISO 639-1 code, e.g.
    # "en"/"bn"), or None if detection was unavailable. Drives report language.
    language: Optional[str] = None
    # The meeting's original configuration, persisted so report language can
    # be resolved correctly even after the session has ended (e.g. when
    # regenerating a summary later): what language the user told us would be
    # spoken (used as a fallback when there is no detected language, which is
    # always the case for caption-only transcripts), and what report
    # language the user explicitly asked for ("auto" or a language code).
    spoken_language: Optional[str] = None
    report_language: Optional[str] = None
    scheduled_start: Optional[datetime] = None
    actual_start: Optional[datetime] = None
    actual_end: Optional[datetime] = None
    duration_seconds: float = 0.0
    unique_participants: list[str] = Field(default_factory=list)
    peak_participant_count: int = 0
    state: SessionState = SessionState.PENDING
    error: Optional[str] = None
    # Audio validation metadata
    audio_rms: Optional[float] = None
    audio_duration: Optional[float] = None
    audio_is_silent: Optional[bool] = None
    # Transcript provenance: "captions", "whisper", or "hybrid" (later)
    transcript_source: Optional[str] = None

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


class ActionItem(BaseModel):
    description: str
    owner: Optional[str] = None
    due: Optional[str] = None
    status: Optional[str] = "pending"  # "pending" | "done"


class SpeakerStats(BaseModel):
    speaker: str
    total_characters: int
    caption_count: int
    participation_percentage: float


class MeetingInsights(BaseModel):
    """Captions-based analytics and insights for a meeting."""
    session_id: str
    speaker_stats: list[SpeakerStats]
    top_speaker: Optional[str]
    total_captions: int
    total_characters: int
    generated_at: datetime = Field(default_factory=utcnow)


class MeetingSummary(BaseModel):
    """LLM-generated summary of a meeting."""

    session_id: str
    overview: str = ""
    meeting_objective: str = ""
    key_points: list[str] = Field(default_factory=list)
    decisions: list[str] = Field(default_factory=list)
    action_items: list[ActionItem] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    next_steps: list[str] = Field(default_factory=list)
    sentiment: Optional[str] = None
    generated_at: datetime = Field(default_factory=utcnow)
