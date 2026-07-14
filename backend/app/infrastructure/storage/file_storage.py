"""Default file-based storage backend.

Writes one directory per meeting under <storage_root>/meeting_<session_id>/
containing exactly the artifacts described in the project layout:

    audio.wav
    transcript.txt
    transcript.json
    metadata.json
    participant_timeline.json
    summary.json
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from app.infrastructure.config import get_settings
from app.infrastructure.storage.base import StorageBackend
from app.core.sessions.event_log import SessionEventLog
from app.infrastructure.utils.helpers import read_json, run_blocking, write_json, write_text
from app.infrastructure.utils.models import (
    CaptionEntry,
    MeetingMetadata,
    MeetingSummary,
    MeetingInsights,
    ParticipantEvent,
    Transcript,
)
from app.auth.models import UserSignup, UserResponse
from datetime import datetime, timezone
import json


class FileStorageBackend(StorageBackend):
    """Persists artifacts as JSON/TXT files on the local filesystem."""

    def __init__(self) -> None:
        self._settings = get_settings()
        self._root: Path = self._settings.storage_root
        self._root.mkdir(parents=True, exist_ok=True)

    def _dir(self, session_id: str) -> Path:
        return self._settings.session_dir(session_id)

    async def save_metadata(self, session_id: str, metadata: MeetingMetadata, user_id: Optional[int] = None) -> None:
        await run_blocking(write_json, self._dir(session_id) / "metadata.json", metadata)
        if user_id is not None:
            # Track session owners in meetings/session_owners.json
            session_owners_path = self._root / "session_owners.json"
            session_owners = {}
            if session_owners_path.exists():
                session_owners = read_json(session_owners_path)
            session_owners[session_id] = user_id
            write_json(session_owners_path, session_owners)

    async def save_participants(
        self, session_id: str, events: list[ParticipantEvent]
    ) -> None:
        await run_blocking(
            write_json,
            self._dir(session_id) / "participant_timeline.json",
            [e.model_dump() for e in events],
        )

    async def save_captions(self, session_id: str, captions: list[CaptionEntry]) -> None:
        await run_blocking(
            write_json,
            self._dir(session_id) / "captions.json",
            [c.model_dump() for c in captions],
        )

    async def save_transcript(self, session_id: str, transcript: Transcript) -> None:
        d = self._dir(session_id)
        await run_blocking(write_json, d / "transcript.json", transcript)
        await run_blocking(write_text, d / "transcript.txt", transcript.full_text)

    async def save_summary(self, session_id: str, summary: MeetingSummary) -> None:
        await run_blocking(write_json, self._dir(session_id) / "summary.json", summary)

    async def save_insights(self, session_id: str, insights: MeetingInsights) -> None:
        await run_blocking(write_json, self._dir(session_id) / "insights.json", insights)

    async def load_insights(self, session_id: str) -> Optional[MeetingInsights]:
        path = self._dir(session_id) / "insights.json"
        if not path.exists():
            return None
        return MeetingInsights(**read_json(path))

    async def list_sessions(self, user_id: Optional[int] = None) -> list[str]:
        if not self._root.exists():
            return []
        ids = [
            p.name.removeprefix("meeting_")
            for p in self._root.iterdir()
            if p.is_dir() and p.name.startswith("meeting_")
        ]
        
        if user_id is not None:
            # Filter sessions by owner
            session_owners_path = self._root / "session_owners.json"
            session_owners = {}
            if session_owners_path.exists():
                session_owners = read_json(session_owners_path)
            ids = [
                session_id
                for session_id in ids
                if session_owners.get(session_id) == user_id
            ]
            
        return sorted(ids)

    async def load_metadata(self, session_id: str) -> Optional[MeetingMetadata]:
        path = self._dir(session_id) / "metadata.json"
        if not path.exists():
            return None
        return MeetingMetadata(**read_json(path))

    async def load_transcript(self, session_id: str) -> Optional[Transcript]:
        path = self._dir(session_id) / "transcript.json"
        if not path.exists():
            return None
        return Transcript(**read_json(path))

    async def load_summary(self, session_id: str) -> Optional[MeetingSummary]:
        path = self._dir(session_id) / "summary.json"
        if not path.exists():
            return None
        return MeetingSummary(**read_json(path))

    async def load_captions(self, session_id: str) -> list[CaptionEntry]:
        path = self._dir(session_id) / "captions.json"
        if not path.exists():
            return []
        return [CaptionEntry(**c) for c in read_json(path)]

    async def load_events(self, session_id: str) -> list[dict]:
        """Load the persistent session event log (events.jsonl)."""
        event_log = SessionEventLog(self._dir(session_id))
        if not event_log.path.exists():
            return []
        return [e.model_dump(mode="json") for e in event_log.read_all()]
        
    async def delete_meeting(self, session_id: str) -> None:
        """Delete the entire meeting directory from local filesystem."""
        import shutil
        session_dir = self._dir(session_id)
        if session_dir.exists():
            await run_blocking(shutil.rmtree, session_dir)
            
    def _get_users_file(self) -> Path:
        return self._root / "users.json"
        
    def _get_login_logs_file(self) -> Path:
        return self._root / "login_logs.json"
        
    async def create_user(self, user_data: UserSignup) -> Optional[UserResponse]:
        def _sync():
            users_file = self._get_users_file()
            users = []
            if users_file.exists():
                users = read_json(users_file)
            
            # Check if user already exists
            for user in users:
                if user.get("employee_id") == user_data.employee_id:
                    return None
                if user.get("email") == user_data.email:
                    return None
            
            new_user = {
                "user_id": len(users) + 1,
                "full_name": user_data.full_name,
                "employee_id": user_data.employee_id,
                "email": user_data.email,
                "department": user_data.department,
                "designation": user_data.designation,
                "created_at": datetime.now(timezone.utc).isoformat()
            }
            users.append(new_user)
            write_json(users_file, users)
            
            return UserResponse(
                user_id=new_user["user_id"],
                full_name=new_user["full_name"],
                employee_id=new_user["employee_id"],
                email=new_user["email"],
                department=new_user["department"],
                designation=new_user["designation"],
                created_at=datetime.fromisoformat(new_user["created_at"]).replace(tzinfo=timezone.utc)
            )
        
        return await run_blocking(_sync)
        
    async def get_user_by_employee_id(self, employee_id: str) -> Optional[UserResponse]:
        def _sync():
            users_file = self._get_users_file()
            if not users_file.exists():
                return None
            users = read_json(users_file)
            for user in users:
                if str(user.get("employee_id")) == str(employee_id):
                    return UserResponse(
                        user_id=user["user_id"],
                        full_name=user["full_name"],
                        employee_id=user["employee_id"],
                        email=user["email"],
                        department=user["department"],
                        designation=user["designation"],
                        created_at=datetime.fromisoformat(user["created_at"]).replace(tzinfo=timezone.utc)
                    )
            return None
        
        return await run_blocking(_sync)
        
    async def get_user_by_email(self, email: str) -> Optional[UserResponse]:
        def _sync():
            users_file = self._get_users_file()
            if not users_file.exists():
                return None
            users = read_json(users_file)
            for user in users:
                if user.get("email") == email:
                    return UserResponse(
                        user_id=user["user_id"],
                        full_name=user["full_name"],
                        employee_id=user["employee_id"],
                        email=user["email"],
                        department=user["department"],
                        designation=user["designation"],
                        created_at=datetime.fromisoformat(user["created_at"]).replace(tzinfo=timezone.utc)
                    )
            return None
        
        return await run_blocking(_sync)
        
    async def log_login_attempt(self, employee_id: str, success: bool, ip_address: Optional[str] = None) -> None:
        def _sync():
            logs_file = self._get_login_logs_file()
            logs = []
            if logs_file.exists():
                logs = read_json(logs_file)
            logs.append({
                "employee_id": employee_id,
                "success": success,
                "ip_address": ip_address,
                "timestamp": datetime.now(timezone.utc).isoformat()
            })
            write_json(logs_file, logs)
        
        await run_blocking(_sync)