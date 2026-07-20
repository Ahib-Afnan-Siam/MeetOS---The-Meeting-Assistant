"""Storage backend abstraction.

The whole pipeline persists its artifacts (audio path, transcript, metadata,
participant timeline, summary) through this interface only. Today the
default implementation writes JSON files exactly as described in the project
layout. Tomorrow a RedisBackend or Oracle26aiBackend can be dropped in with
zero changes to sessions, the manager, or the dashboard.

This is the single most important seam for the Oracle 26ai + Redis migration.
"""

from __future__ import annotations

import abc
from datetime import datetime
from typing import Optional

from app.infrastructure.utils.models import (
    CaptionEntry,
    LoginLogEntry,
    MeetingEmbeddingChunk,
    MeetingMetadata,
    MeetingParticipant,
    MeetingSummary,
    MeetingInsights,
    ParticipantEvent,
    ScheduledMeeting,
    Transcript,
)
from app.auth.models import UserSignup, UserResponse


class StorageBackend(abc.ABC):
    """Contract every persistence implementation must satisfy."""

    @abc.abstractmethod
    async def save_metadata(self, session_id: str, metadata: MeetingMetadata, user_id: Optional[int] = None) -> None: ...

    @abc.abstractmethod
    async def save_participants(
        self, session_id: str, events: list[ParticipantEvent]
    ) -> None: ...

    @abc.abstractmethod
    async def save_captions(self, session_id: str, captions: list[CaptionEntry]) -> None: ...

    @abc.abstractmethod
    async def save_transcript(self, session_id: str, transcript: Transcript) -> None: ...

    @abc.abstractmethod
    async def save_summary(self, session_id: str, summary: MeetingSummary) -> None: ...

    @abc.abstractmethod
    async def save_quick_summary(self, session_id: str, summary: MeetingSummary) -> None: ...

    @abc.abstractmethod
    async def save_insights(self, session_id: str, insights: MeetingInsights) -> None: ...

    @abc.abstractmethod
    async def load_insights(self, session_id: str) -> Optional[MeetingInsights]: ...

    @abc.abstractmethod
    async def list_sessions(self, user_id: Optional[int] = None) -> list[str]: ...

    @abc.abstractmethod
    async def load_metadata(self, session_id: str) -> Optional[MeetingMetadata]: ...

    @abc.abstractmethod
    async def load_transcript(self, session_id: str) -> Optional[Transcript]: ...

    @abc.abstractmethod
    async def load_summary(self, session_id: str) -> Optional[MeetingSummary]: ...

    @abc.abstractmethod
    async def load_quick_summary(self, session_id: str) -> Optional[MeetingSummary]: ...

    @abc.abstractmethod
    async def load_captions(self, session_id: str) -> list[CaptionEntry]: ...

    @abc.abstractmethod
    async def load_participant_events(self, session_id: str) -> list[ParticipantEvent]: ...

    @abc.abstractmethod
    async def load_participants(self, session_id: str) -> list[MeetingParticipant]: ...

    @abc.abstractmethod
    async def load_embeddings(self, session_id: str) -> list[MeetingEmbeddingChunk]: ...

    @abc.abstractmethod
    async def load_events(self, session_id: str) -> list[dict]:
        """Load the persistent session event log (events.jsonl)."""
        ...

    @abc.abstractmethod
    async def save_session_event(
        self,
        session_id: str,
        event_type: str,
        payload: dict,
        *,
        stage: Optional[str] = None,
        event_time: Optional[datetime] = None,
    ) -> None:
        """Persist one session lifecycle event."""
        ...

    @abc.abstractmethod
    async def save_scheduled_meeting(self, meeting: ScheduledMeeting) -> None:
        """Persist one upcoming scheduled meeting."""
        ...

    @abc.abstractmethod
    async def load_scheduled_meetings(self) -> list[ScheduledMeeting]:
        """Load all persisted upcoming scheduled meetings."""
        ...

    @abc.abstractmethod
    async def delete_scheduled_meeting(self, session_id: str) -> None:
        """Remove one persisted scheduled meeting."""
        ...
        
    @abc.abstractmethod
    async def delete_meeting(self, session_id: str) -> None:
        """Delete all data for a meeting session."""
        ...
        
    @abc.abstractmethod
    async def create_user(self, user_data: UserSignup) -> Optional[UserResponse]:
        """Create a new user."""
        ...
        
    @abc.abstractmethod
    async def get_user_by_employee_id(self, employee_id: str) -> Optional[UserResponse]:
        """Get a user by employee ID."""
        ...
        
    @abc.abstractmethod
    async def get_user_by_email(self, email: str) -> Optional[UserResponse]:
        """Get a user by email."""
        ...
        
    @abc.abstractmethod
    async def log_login_attempt(self, employee_id: str, success: bool, ip_address: Optional[str] = None) -> None:
        """Log a login attempt."""
        ...

    @abc.abstractmethod
    async def load_login_logs(
        self,
        employee_id: Optional[str] = None,
        *,
        limit: int = 50,
    ) -> list[LoginLogEntry]:
        """Load login attempts, optionally filtered by employee ID."""
        ...


def build_storage_backend(backend: str) -> StorageBackend:
    """Factory that returns the configured storage backend implementation."""
    if backend == "file":
        from app.infrastructure.storage.file_storage import FileStorageBackend

        return FileStorageBackend()
    if backend == "redis":
        from app.infrastructure.storage.redis_storage import RedisStorageBackend

        return RedisStorageBackend()
    if backend == "oracle":
        from app.infrastructure.storage.oracle_storage import Oracle26aiStorageBackend

        return Oracle26aiStorageBackend()
    raise ValueError(f"Unknown storage backend: {backend!r}")
