"""Oracle 26ai storage backend implementation.

Uses python-oracledb (synchronous, in thread pool) to persist meeting artifacts
into the JSON-first, vector-ready Oracle schema defined in schema.sql.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional, Dict, Any

import oracledb

from app.infrastructure.config import get_settings
from app.infrastructure.storage.base import StorageBackend
from app.services.file_service import FileService
from app.infrastructure.utils.helpers import run_blocking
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


def utc_to_local(utc_dt: datetime) -> datetime:
    """Convert an aware datetime to naive UTC for Oracle TIMESTAMP columns."""
    if utc_dt.tzinfo:
        return utc_dt.astimezone(timezone.utc).replace(tzinfo=None)
    return utc_dt


def _get_sync_connection(settings):
    """Get a synchronous Oracle connection (avoids async thin driver bugs)."""
    missing = []
    if not getattr(settings, "oracle_user", ""):
        missing.append("ORACLE_USER")
    if not getattr(settings, "oracle_password", ""):
        missing.append("ORACLE_PASSWORD")
    if not getattr(settings, "computed_oracle_dsn", ""):
        missing.append("ORACLE_DSN (or ORACLE_HOST + ORACLE_SERVICE)")
    if missing:
        raise RuntimeError(
            "Oracle storage backend selected but Oracle connection settings are missing: "
            + ", ".join(missing)
        )

    conn = oracledb.connect(
        user=settings.oracle_user,
        password=settings.oracle_password,
        dsn=settings.computed_oracle_dsn,
    )

    cursor = conn.cursor()
    try:
        cursor.execute("ALTER SESSION SET TIME_ZONE = 'UTC'")
    finally:
        cursor.close()
    return conn


class Oracle26aiStorageBackend(StorageBackend):
    def __init__(self):
        self.settings = get_settings()
        self.file_service = FileService()

    async def save_file(
        self,
        session_id: str,
        file_path: Path,
        file_type: Optional[str] = None,
    ) -> None:
        """Upload file to object storage and save metadata to Oracle."""
        # Upload file to object storage
        object_key = await self.file_service.upload_artifact(session_id, file_path, file_type)
        storage_provider = "digitalocean_spaces"
        
        # Get file size
        file_size = file_path.stat().st_size if file_path.exists() else None
        
        def _sync_save():
            conn = _get_sync_connection(self.settings)
            try:
                cursor = conn.cursor()
                cursor.execute(
                    """
                    INSERT INTO meeting_files (
                        session_id, 
                        file_type, 
                        file_name, 
                        object_key, 
                        storage_provider, 
                        file_size_bytes
                    )
                    VALUES (:1, :2, :3, :4, :5, :6)
                    """,
                    [session_id, file_type, file_path.name, object_key, storage_provider, file_size],
                )
                conn.commit()
            finally:
                conn.close()
        
        await run_blocking(_sync_save)
        
        # Delete local file after successful upload
        if file_path.exists():
            file_path.unlink()

    async def get_file_download_url(
        self,
        session_id: str,
        file_name: Optional[str] = None,
        file_type: Optional[str] = None,
    ) -> Optional[str]:
        """Get a pre-signed download URL for a meeting file."""
        def _sync_fetch() -> Optional[Dict[str, Any]]:
            conn = _get_sync_connection(self.settings)
            try:
                cursor = conn.cursor()
                query = "SELECT object_key, storage_provider FROM meeting_files WHERE session_id = :1"
                params = [session_id]
                
                if file_name:
                    query += " AND file_name = :2"
                    params.append(file_name)
                elif file_type:
                    query += " AND file_type = :2"
                    params.append(file_type)
                
                query += " ORDER BY created_at DESC FETCH FIRST 1 ROW ONLY"
                
                cursor.execute(query, params)
                row = cursor.fetchone()
                
                if row:
                    return {
                        "object_key": row[0],
                        "storage_provider": row[1],
                    }
                return None
            finally:
                conn.close()
        
        file_metadata = await run_blocking(_sync_fetch)
        
        if not file_metadata or not file_metadata.get("object_key"):
            return None
        
        # Generate download URL from object storage
        if file_metadata["storage_provider"] == "digitalocean_spaces":
            return await self.file_service.get_download_url(file_metadata["object_key"])
        
        return None
        
    async def get_meeting_file_object_keys(self, session_id: str) -> list[str]:
        """Get all object keys for files associated with a meeting session."""
        def _sync_fetch():
            conn = _get_sync_connection(self.settings)
            try:
                cursor = conn.cursor()
                cursor.execute(
                    "SELECT object_key FROM meeting_files WHERE session_id = :1 AND object_key IS NOT NULL",
                    [session_id]
                )
                rows = cursor.fetchall()
                return [row[0] for row in rows]
            finally:
                conn.close()
        
        return await run_blocking(_sync_fetch)
        
    async def delete_meeting_files(self, session_id: str) -> None:
        """Delete all files for a meeting from object storage and Oracle."""
        # First get all object keys
        object_keys = await self.get_meeting_file_object_keys(session_id)
        
        # Delete from object storage
        if object_keys:
            await self.file_service.delete_meeting_artifacts(session_id, object_keys)
        
        # Delete from Oracle
        def _sync_delete():
            conn = _get_sync_connection(self.settings)
            try:
                cursor = conn.cursor()
                cursor.execute(
                    "DELETE FROM meeting_files WHERE session_id = :1",
                    [session_id]
                )
                conn.commit()
            finally:
                conn.close()
        
        await run_blocking(_sync_delete)
        
    async def delete_meeting(self, session_id: str) -> None:
        """Delete all data for a meeting from Oracle and object storage."""
        # First delete files from object storage and Oracle
        await self.delete_meeting_files(session_id)
        
        # Now delete other records from Oracle (ON DELETE CASCADE will handle most)
        def _sync_delete_meeting():
            conn = _get_sync_connection(self.settings)
            try:
                cursor = conn.cursor()
                cursor.execute(
                    "DELETE FROM meetings WHERE session_id = :1",
                    [session_id]
                )
                conn.commit()
            finally:
                conn.close()
        
        await run_blocking(_sync_delete_meeting)

    async def save_metadata(self, session_id: str, metadata: MeetingMetadata, user_id: Optional[int] = None) -> None:
        def _sync():
            conn = _get_sync_connection(self.settings)
            try:
                cursor = conn.cursor()
                # Check if meeting already exists
                cursor.execute(
                    "SELECT session_id FROM meetings WHERE session_id = :1",
                    [session_id],
                )
                exists = cursor.fetchone()

                metadata_json = {
                    "scheduled_start": metadata.scheduled_start.isoformat() if metadata.scheduled_start else None,
                    "actual_start": metadata.actual_start.isoformat() if metadata.actual_start else None,
                    "actual_end": metadata.actual_end.isoformat() if metadata.actual_end else None,
                    "duration_seconds": metadata.duration_seconds,
                    "unique_participants": metadata.unique_participants,
                    "peak_participant_count": metadata.peak_participant_count,
                    "spoken_language": metadata.spoken_language,
                    "report_language": metadata.report_language,
                    "error": metadata.error,
                    "audio_rms": metadata.audio_rms,
                    "audio_duration": metadata.audio_duration,
                    "audio_is_silent": metadata.audio_is_silent,
                    "transcript_source": metadata.transcript_source,
                }

                if exists:
                    # Update existing meeting
                    cursor.execute(
                        """
                        UPDATE meetings
                        SET title = :1,
                            meet_url = :2,
                            status = :3,
                            scheduled_at = :4,
                            started_at = :5,
                            ended_at = :6,
                            duration_minutes = :7,
                            language_detected = :8,
                            participant_count = :9,
                            updated_at = SYSTIMESTAMP,
                            metadata = :10
                        WHERE session_id = :11
                        """,
                        [
                            metadata.title,
                            metadata.meet_url,
                            metadata.state.value.upper(),
                            utc_to_local(metadata.scheduled_start) if metadata.scheduled_start else None,
                            utc_to_local(metadata.actual_start) if metadata.actual_start else None,
                            utc_to_local(metadata.actual_end) if metadata.actual_end else None,
                            metadata.duration_seconds / 60 if metadata.duration_seconds else None,
                            metadata.language,
                            len(metadata.unique_participants),
                            json.dumps(metadata_json),
                            session_id,
                        ],
                    )
                else:
                    # Insert new meeting
                    if user_id is not None:
                        cursor.execute(
                            """
                            INSERT INTO meetings (
                                session_id, title, meet_url, status, scheduled_at, started_at, ended_at,
                                duration_minutes, language_requested, language_detected,
                                participant_count, metadata, created_by_user_id
                            ) VALUES (:1, :2, :3, :4, :5, :6, :7, :8, :9, :10, :11, :12, :13)
                            """,
                            [
                                session_id,
                                metadata.title,
                                metadata.meet_url,
                                metadata.state.value.upper(),
                                utc_to_local(metadata.scheduled_start) if metadata.scheduled_start else None,
                                utc_to_local(metadata.actual_start) if metadata.actual_start else None,
                                utc_to_local(metadata.actual_end) if metadata.actual_end else None,
                                metadata.duration_seconds / 60 if metadata.duration_seconds else None,
                                metadata.language,
                                metadata.language,
                                len(metadata.unique_participants),
                                json.dumps(metadata_json),
                                user_id,
                            ],
                        )
                    else:
                        cursor.execute(
                            """
                            INSERT INTO meetings (
                                session_id, title, meet_url, status, scheduled_at, started_at, ended_at,
                                duration_minutes, language_requested, language_detected,
                                participant_count, metadata
                            ) VALUES (:1, :2, :3, :4, :5, :6, :7, :8, :9, :10, :11, :12)
                            """,
                            [
                                session_id,
                                metadata.title,
                                metadata.meet_url,
                                metadata.state.value.upper(),
                                utc_to_local(metadata.scheduled_start) if metadata.scheduled_start else None,
                                utc_to_local(metadata.actual_start) if metadata.actual_start else None,
                                utc_to_local(metadata.actual_end) if metadata.actual_end else None,
                                metadata.duration_seconds / 60 if metadata.duration_seconds else None,
                                metadata.language,
                                metadata.language,
                                len(metadata.unique_participants),
                                json.dumps(metadata_json),
                            ],
                        )
                conn.commit()
            finally:
                conn.close()
        await run_blocking(_sync)

    async def save_participants(self, session_id: str, events: list[ParticipantEvent]) -> None:
        def _sync():
            conn = _get_sync_connection(self.settings)
            try:
                cursor = conn.cursor()
                # First clear existing timeline
                cursor.execute(
                    "DELETE FROM participant_timeline WHERE session_id = :1",
                    [session_id],
                )
                # Clear existing participants
                cursor.execute(
                    "DELETE FROM participants WHERE session_id = :1",
                    [session_id],
                )

                # Insert timeline events
                for event in events:
                    cursor.execute(
                        """
                        INSERT INTO participant_timeline (session_id, participant_name, event_type, event_time)
                        VALUES (:1, :2, :3, :4)
                        """,
                        [
                            session_id,
                            event.name,
                            event.action.value,
                            utc_to_local(event.timestamp),
                        ],
                    )

                # Deduplicate and insert final participants
                participants_seen: dict[str, dict] = {}
                for event in events:
                    if event.name not in participants_seen:
                        participants_seen[event.name] = {
                            "first_seen": event.timestamp,
                            "last_seen": event.timestamp,
                        }
                    else:
                        if event.timestamp < participants_seen[event.name]["first_seen"]:
                            participants_seen[event.name]["first_seen"] = event.timestamp
                        if event.timestamp > participants_seen[event.name]["last_seen"]:
                            participants_seen[event.name]["last_seen"] = event.timestamp

                for name, data in participants_seen.items():
                    cursor.execute(
                        """
                        INSERT INTO participants (session_id, participant_name, first_seen, last_seen, source)
                        VALUES (:1, :2, :3, :4, 'captions')
                        """,
                        [
                            session_id,
                            name,
                            utc_to_local(data["first_seen"]),
                            utc_to_local(data["last_seen"]),
                        ],
                    )
                conn.commit()
            finally:
                conn.close()
        await run_blocking(_sync)

    async def save_captions(self, session_id: str, captions: list[CaptionEntry]) -> None:
        def _sync():
            conn = _get_sync_connection(self.settings)
            try:
                cursor = conn.cursor()
                # Clear existing captions
                cursor.execute(
                    "DELETE FROM captions WHERE session_id = :1",
                    [session_id],
                )
                # Insert new captions
                for idx, caption in enumerate(captions):
                    cursor.execute(
                        """
                        INSERT INTO captions (session_id, timestamp_sec, speaker, text)
                        VALUES (:1, :2, :3, :4)
                        """,
                        [
                            session_id,
                            caption.timestamp.timestamp() if caption.timestamp else idx,
                            caption.speaker,
                            caption.text,
                        ],
                    )
                conn.commit()
            finally:
                conn.close()
        await run_blocking(_sync)

    async def save_transcript(self, session_id: str, transcript: Transcript) -> None:
        def _sync():
            conn = _get_sync_connection(self.settings)
            try:
                cursor = conn.cursor()
                transcript_json = {
                    "language": transcript.language,
                    "duration": transcript.duration,
                    "segments": [seg.model_dump() for seg in transcript.segments],
                }
                full_text = transcript.full_text
                word_count = len(full_text.split())

                # Check if transcript already exists
                cursor.execute(
                    "SELECT session_id FROM transcripts WHERE session_id = :1",
                    [session_id],
                )
                exists = cursor.fetchone()

                if exists:
                    cursor.execute(
                        """
                        UPDATE transcripts
                        SET transcript_text = :1,
                            transcript_json = :2,
                            word_count = :3,
                            generated_at = SYSTIMESTAMP
                        WHERE session_id = :4
                        """,
                        [full_text, json.dumps(transcript_json), word_count, session_id],
                    )
                else:
                    cursor.execute(
                        """
                        INSERT INTO transcripts (session_id, transcript_text, transcript_json, word_count, generated_at)
                        VALUES (:1, :2, :3, :4, SYSTIMESTAMP)
                        """,
                        [session_id, full_text, json.dumps(transcript_json), word_count],
                    )

                # Keep the vector-ready table populated even before a true
                # embedding model is introduced in the application layer.
                cursor.execute(
                    "DELETE FROM meeting_embeddings WHERE session_id = :1",
                    [session_id],
                )
                for idx, seg in enumerate(transcript.segments):
                    content_text = (seg.text or "").strip()
                    if not content_text:
                        continue
                    cursor.execute(
                        """
                        INSERT INTO meeting_embeddings (
                            session_id, chunk_index, start_sec, end_sec, token_count,
                            content_type, content_text, model_provider, model_name,
                            embedding_dimension, embedding
                        )
                        VALUES (:1, :2, :3, :4, :5, :6, :7, :8, :9, :10, :11)
                        """,
                        [
                            session_id,
                            idx,
                            seg.start,
                            seg.end,
                            len(content_text.split()),
                            "transcript_segment",
                            content_text,
                            "pending",
                            "pending_embedding",
                            0,
                            json.dumps([]),
                        ],
                    )
                conn.commit()
            finally:
                conn.close()
        await run_blocking(_sync)

    async def save_summary(self, session_id: str, summary: MeetingSummary) -> None:
        def _sync():
            conn = _get_sync_connection(self.settings)
            try:
                cursor = conn.cursor()
                payload_json = summary.model_dump(exclude={"session_id"})
                payload_json["generated_at"] = payload_json["generated_at"].isoformat()

                # Check if summary already exists
                cursor.execute(
                    "SELECT version FROM ai_artifacts WHERE session_id = :1 AND artifact_type = 'summary' ORDER BY version DESC FETCH FIRST 1 ROW ONLY",
                    [session_id],
                )
                latest = cursor.fetchone()
                next_version = (latest[0] + 1) if latest else 1

                cursor.execute(
                    """
                    INSERT INTO ai_artifacts (session_id, artifact_type, status, version, payload)
                    VALUES (:1, 'summary', 'COMPLETED', :2, :3)
                    """,
                    [session_id, next_version, json.dumps(payload_json)],
                )
                conn.commit()
            finally:
                conn.close()
        await run_blocking(_sync)

    async def save_quick_summary(self, session_id: str, summary: MeetingSummary) -> None:
        def _sync():
            conn = _get_sync_connection(self.settings)
            try:
                cursor = conn.cursor()
                payload_json = summary.model_dump(exclude={"session_id"})
                payload_json["generated_at"] = payload_json["generated_at"].isoformat()

                cursor.execute(
                    "SELECT version FROM ai_artifacts WHERE session_id = :1 AND artifact_type = 'quick_summary' ORDER BY version DESC FETCH FIRST 1 ROW ONLY",
                    [session_id],
                )
                latest = cursor.fetchone()
                next_version = (latest[0] + 1) if latest else 1

                cursor.execute(
                    """
                    INSERT INTO ai_artifacts (session_id, artifact_type, status, version, payload)
                    VALUES (:1, 'quick_summary', 'COMPLETED', :2, :3)
                    """,
                    [session_id, next_version, json.dumps(payload_json)],
                )
                conn.commit()
            finally:
                conn.close()
        await run_blocking(_sync)

    async def save_insights(self, session_id: str, insights: MeetingInsights) -> None:
        def _sync():
            conn = _get_sync_connection(self.settings)
            try:
                cursor = conn.cursor()
                payload_json = insights.model_dump(exclude={"session_id"})
                payload_json["generated_at"] = payload_json["generated_at"].isoformat()

                # Check if insights already exists
                cursor.execute(
                    "SELECT version FROM ai_artifacts WHERE session_id = :1 AND artifact_type = 'insights' ORDER BY version DESC FETCH FIRST 1 ROW ONLY",
                    [session_id],
                )
                latest = cursor.fetchone()
                next_version = (latest[0] + 1) if latest else 1

                cursor.execute(
                    """
                    INSERT INTO ai_artifacts (session_id, artifact_type, status, version, payload)
                    VALUES (:1, 'insights', 'COMPLETED', :2, :3)
                    """,
                    [session_id, next_version, json.dumps(payload_json)],
                )
                conn.commit()
            finally:
                conn.close()
        await run_blocking(_sync)

    async def load_insights(self, session_id: str) -> Optional[MeetingInsights]:
        def _sync():
            conn = _get_sync_connection(self.settings)
            try:
                cursor = conn.cursor()
                cursor.execute(
                    "SELECT payload FROM ai_artifacts WHERE session_id = :1 AND artifact_type = 'insights' ORDER BY version DESC FETCH FIRST 1 ROW ONLY",
                    [session_id],
                )
                row = cursor.fetchone()
                if not row or not row[0]:
                    return None

                payload_col = row[0]
                payload_str = payload_col
                if hasattr(payload_col, 'read'):
                    payload_str = payload_col.read()
                
                insights_dict = payload_str if isinstance(payload_str, dict) else (json.loads(payload_str) if payload_str else {})
                insights_dict["session_id"] = session_id
                insights_dict["generated_at"] = datetime.fromisoformat(insights_dict["generated_at"]).replace(tzinfo=timezone.utc)

                from app.infrastructure.utils.models import SpeakerStats

                insights_dict["speaker_stats"] = [SpeakerStats(**ss) for ss in insights_dict.get("speaker_stats", [])]

                return MeetingInsights(**insights_dict)
            finally:
                conn.close()
        return await run_blocking(_sync)

    async def list_sessions(self, user_id: Optional[int] = None) -> list[str]:
        def _sync():
            conn = _get_sync_connection(self.settings)
            try:
                cursor = conn.cursor()
                if user_id is not None:
                    cursor.execute(
                        """
                        SELECT session_id
                        FROM meetings
                        WHERE created_by_user_id = :1
                          AND deleted_at IS NULL
                          AND status <> 'PENDING'
                        ORDER BY created_at DESC
                        """,
                        [user_id],
                    )
                else:
                    cursor.execute(
                        """
                        SELECT session_id
                        FROM meetings
                        WHERE deleted_at IS NULL
                          AND status <> 'PENDING'
                        ORDER BY created_at DESC
                        """,
                    )
                rows = cursor.fetchall()
                return [row[0] for row in rows]
            finally:
                conn.close()
        return await run_blocking(_sync)

    async def load_metadata(self, session_id: str) -> Optional[MeetingMetadata]:
        def _sync():
            conn = _get_sync_connection(self.settings)
            try:
                cursor = conn.cursor()
                cursor.execute(
                    "SELECT title, meet_url, status, scheduled_at, started_at, ended_at, language_detected, metadata FROM meetings WHERE session_id = :1",
                    [session_id],
                )
                row = cursor.fetchone()
                if not row:
                    return None

                title, meet_url, status, scheduled_at, started_at, ended_at, language, metadata_col = row
                
                # Handle LOB objects
                metadata_str = metadata_col
                if hasattr(metadata_col, 'read'):
                    metadata_str = metadata_col.read()
                
                if isinstance(metadata_str, dict):
                    metadata_dict = metadata_str
                elif metadata_str:
                    metadata_dict = json.loads(metadata_str)
                else:
                    metadata_dict = {}

                # Convert status to lowercase for SessionState enum
                state_lower = status.lower() if status else "pending"

                return MeetingMetadata(
                    session_id=session_id,
                    title=title,
                    meet_url=meet_url,
                    state=state_lower,
                    scheduled_start=datetime.fromisoformat(metadata_dict["scheduled_start"]).replace(tzinfo=timezone.utc) if metadata_dict.get("scheduled_start") else None,
                    actual_start=datetime.fromisoformat(metadata_dict["actual_start"]).replace(tzinfo=timezone.utc) if metadata_dict.get("actual_start") else None,
                    actual_end=datetime.fromisoformat(metadata_dict["actual_end"]).replace(tzinfo=timezone.utc) if metadata_dict.get("actual_end") else None,
                    duration_seconds=metadata_dict.get("duration_seconds", 0.0),
                    language=language,
                    spoken_language=metadata_dict.get("spoken_language"),
                    report_language=metadata_dict.get("report_language"),
                    unique_participants=metadata_dict.get("unique_participants", []),
                    peak_participant_count=metadata_dict.get("peak_participant_count", 0),
                    error=metadata_dict.get("error"),
                    audio_rms=metadata_dict.get("audio_rms"),
                    audio_duration=metadata_dict.get("audio_duration"),
                    audio_is_silent=metadata_dict.get("audio_is_silent"),
                    transcript_source=metadata_dict.get("transcript_source"),
                )
            finally:
                conn.close()
        return await run_blocking(_sync)

    async def load_transcript(self, session_id: str) -> Optional[Transcript]:
        def _sync():
            conn = _get_sync_connection(self.settings)
            try:
                cursor = conn.cursor()
                cursor.execute(
                    "SELECT transcript_json FROM transcripts WHERE session_id = :1",
                    [session_id],
                )
                row = cursor.fetchone()
                if not row or not row[0]:
                    return None

                transcript_col = row[0]
                transcript_str = transcript_col
                if hasattr(transcript_col, 'read'):
                    transcript_str = transcript_col.read()
                
                transcript_dict = transcript_str if isinstance(transcript_str, dict) else (json.loads(transcript_str) if transcript_str else {})
                from app.infrastructure.utils.models import TranscriptSegment

                return Transcript(
                    language=transcript_dict.get("language"),
                    duration=transcript_dict.get("duration", 0.0),
                    segments=[TranscriptSegment(**seg) for seg in transcript_dict.get("segments", [])],
                )
            finally:
                conn.close()
        return await run_blocking(_sync)

    async def load_summary(self, session_id: str) -> Optional[MeetingSummary]:
        def _sync():
            conn = _get_sync_connection(self.settings)
            try:
                cursor = conn.cursor()
                cursor.execute(
                    "SELECT payload FROM ai_artifacts WHERE session_id = :1 AND artifact_type = 'summary' ORDER BY version DESC FETCH FIRST 1 ROW ONLY",
                    [session_id],
                )
                row = cursor.fetchone()
                if not row or not row[0]:
                    return None

                payload_col = row[0]
                payload_str = payload_col
                if hasattr(payload_col, 'read'):
                    payload_str = payload_col.read()
                
                summary_dict = payload_str if isinstance(payload_str, dict) else (json.loads(payload_str) if payload_str else {})
                summary_dict["session_id"] = session_id
                summary_dict["generated_at"] = datetime.fromisoformat(summary_dict["generated_at"]).replace(tzinfo=timezone.utc)

                from app.infrastructure.utils.models import ActionItem

                summary_dict["action_items"] = [ActionItem(**ai) for ai in summary_dict.get("action_items", [])]

                return MeetingSummary(**summary_dict)
            finally:
                conn.close()
        return await run_blocking(_sync)

    async def load_quick_summary(self, session_id: str) -> Optional[MeetingSummary]:
        def _sync():
            conn = _get_sync_connection(self.settings)
            try:
                cursor = conn.cursor()
                cursor.execute(
                    "SELECT payload FROM ai_artifacts WHERE session_id = :1 AND artifact_type = 'quick_summary' ORDER BY version DESC FETCH FIRST 1 ROW ONLY",
                    [session_id],
                )
                row = cursor.fetchone()
                if not row or not row[0]:
                    return None

                payload_col = row[0]
                payload_str = payload_col.read() if hasattr(payload_col, "read") else payload_col
                summary_dict = payload_str if isinstance(payload_str, dict) else (json.loads(payload_str) if payload_str else {})
                summary_dict["session_id"] = session_id
                summary_dict["generated_at"] = datetime.fromisoformat(summary_dict["generated_at"]).replace(tzinfo=timezone.utc)

                from app.infrastructure.utils.models import ActionItem

                summary_dict["action_items"] = [ActionItem(**ai) for ai in summary_dict.get("action_items", [])]
                return MeetingSummary(**summary_dict)
            finally:
                conn.close()
        return await run_blocking(_sync)

    async def load_captions(self, session_id: str) -> list[CaptionEntry]:
        def _sync():
            conn = _get_sync_connection(self.settings)
            try:
                cursor = conn.cursor()
                cursor.execute(
                    "SELECT timestamp_sec, speaker, text FROM captions WHERE session_id = :1 ORDER BY caption_id",
                    [session_id],
                )
                rows = cursor.fetchall()
                captions = []
                for timestamp_sec, speaker, text in rows:
                    timestamp = (
                        datetime.fromtimestamp(float(timestamp_sec), tz=timezone.utc)
                        if timestamp_sec is not None else datetime.now(timezone.utc)
                    )
                    captions.append(
                        CaptionEntry(
                            speaker=speaker or "Unknown",
                            text=text,
                            timestamp=timestamp,
                        )
                    )
                return captions
            finally:
                conn.close()
        return await run_blocking(_sync)

    async def load_participant_events(self, session_id: str) -> list[ParticipantEvent]:
        def _sync():
            conn = _get_sync_connection(self.settings)
            try:
                cursor = conn.cursor()
                cursor.execute(
                    """
                    SELECT participant_name, event_type, event_time
                    FROM participant_timeline
                    WHERE session_id = :1
                    ORDER BY event_time
                    """,
                    [session_id],
                )
                rows = cursor.fetchall()
                events: list[ParticipantEvent] = []
                for participant_name, event_type, event_time in rows:
                    ts = event_time.replace(tzinfo=timezone.utc) if event_time and event_time.tzinfo is None else event_time
                    events.append(
                        ParticipantEvent(
                            name=participant_name,
                            action=event_type.lower(),
                            timestamp=ts or datetime.now(timezone.utc),
                        )
                    )
                return events
            finally:
                conn.close()
        return await run_blocking(_sync)

    async def load_participants(self, session_id: str) -> list[MeetingParticipant]:
        def _sync():
            conn = _get_sync_connection(self.settings)
            try:
                cursor = conn.cursor()
                cursor.execute(
                    """
                    SELECT participant_name, first_seen, last_seen, source
                    FROM participants
                    WHERE session_id = :1
                    ORDER BY first_seen, participant_name
                    """,
                    [session_id],
                )
                rows = cursor.fetchall()
                participants = []
                for participant_name, first_seen, last_seen, source in rows:
                    first = first_seen.replace(tzinfo=timezone.utc) if first_seen and first_seen.tzinfo is None else first_seen
                    last = last_seen.replace(tzinfo=timezone.utc) if last_seen and last_seen.tzinfo is None else last_seen
                    participants.append(
                        MeetingParticipant(
                            name=participant_name,
                            first_seen=first,
                            last_seen=last,
                            source=source,
                        )
                    )
                return participants
            finally:
                conn.close()
        return await run_blocking(_sync)

    async def load_embeddings(self, session_id: str) -> list[MeetingEmbeddingChunk]:
        def _sync():
            conn = _get_sync_connection(self.settings)
            try:
                cursor = conn.cursor()
                cursor.execute(
                    """
                    SELECT chunk_index, start_sec, end_sec, token_count, content_type,
                           content_text, model_provider, model_name, embedding_dimension,
                           embedding, created_at
                    FROM meeting_embeddings
                    WHERE session_id = :1
                    ORDER BY chunk_index
                    """,
                    [session_id],
                )
                rows = cursor.fetchall()
                chunks = []
                for row in rows:
                    (
                        chunk_index,
                        start_sec,
                        end_sec,
                        token_count,
                        content_type,
                        content_text,
                        model_provider,
                        model_name,
                        embedding_dimension,
                        embedding_col,
                        created_at,
                    ) = row
                    embedding_str = embedding_col.read() if hasattr(embedding_col, "read") else embedding_col
                    embedding = embedding_str if isinstance(embedding_str, list) else (json.loads(embedding_str) if embedding_str else [])
                    created = created_at.replace(tzinfo=timezone.utc) if created_at and created_at.tzinfo is None else created_at
                    chunks.append(
                        MeetingEmbeddingChunk(
                            chunk_index=chunk_index,
                            start_sec=float(start_sec) if start_sec is not None else None,
                            end_sec=float(end_sec) if end_sec is not None else None,
                            token_count=int(token_count) if token_count is not None else None,
                            content_type=content_type,
                            content_text=content_text.read() if hasattr(content_text, "read") else (content_text or ""),
                            model_provider=model_provider,
                            model_name=model_name,
                            embedding_dimension=int(embedding_dimension) if embedding_dimension is not None else None,
                            embedding=[float(value) for value in embedding],
                            created_at=created,
                        )
                    )
                return chunks
            finally:
                conn.close()
        return await run_blocking(_sync)

    async def load_events(self, session_id: str) -> list[dict]:
        """Load the persistent session event log from Oracle."""
        def _sync():
            conn = _get_sync_connection(self.settings)
            try:
                cursor = conn.cursor()
                cursor.execute(
                    """
                    SELECT event_time, event_type, details
                    FROM session_events
                    WHERE session_id = :1
                    ORDER BY event_time, event_id
                    """,
                    [session_id],
                )
                rows = cursor.fetchall()
                events = []
                for event_time, event_type, details_col in rows:
                    details_str = details_col.read() if hasattr(details_col, "read") else details_col
                    details = details_str if isinstance(details_str, dict) else (json.loads(details_str) if details_str else {})
                    ts = event_time.replace(tzinfo=timezone.utc) if event_time and event_time.tzinfo is None else event_time
                    events.append(
                        {
                            "session_id": session_id,
                            "timestamp": (ts or datetime.now(timezone.utc)).isoformat(),
                            "stage": details.get("stage"),
                            "event_type": event_type,
                            "payload": details.get("payload", {}),
                        }
                    )
                return events
            finally:
                conn.close()
        return await run_blocking(_sync)

    async def save_session_event(
        self,
        session_id: str,
        event_type: str,
        payload: dict,
        *,
        stage: Optional[str] = None,
        event_time: Optional[datetime] = None,
    ) -> None:
        def _sync():
            conn = _get_sync_connection(self.settings)
            try:
                cursor = conn.cursor()
                cursor.execute(
                    """
                    INSERT INTO session_events (session_id, event_time, event_type, details)
                    VALUES (:1, :2, :3, :4)
                    """,
                    [
                        session_id,
                        utc_to_local(event_time or datetime.now(timezone.utc)),
                        event_type,
                        json.dumps({"stage": stage, "payload": payload}),
                    ],
                )
                conn.commit()
            finally:
                conn.close()
        await run_blocking(_sync)

    async def save_scheduled_meeting(self, meeting: ScheduledMeeting) -> None:
        def _sync():
            conn = _get_sync_connection(self.settings)
            try:
                cursor = conn.cursor()
                metadata_json = {
                    "scheduled_start": meeting.start_time.isoformat(),
                    "duration_minutes": meeting.duration_minutes,
                    "spoken_language": meeting.spoken_language,
                    "report_language": meeting.report_language,
                    "transcript_source": meeting.transcript_source,
                    "caption_translation_language": meeting.caption_translation_language,
                    "enabled": meeting.enabled,
                }

                cursor.execute(
                    "SELECT session_id FROM meetings WHERE session_id = :1",
                    [meeting.id],
                )
                exists = cursor.fetchone()

                values = [
                    meeting.title,
                    meeting.meet_url,
                    utc_to_local(meeting.start_time),
                    meeting.spoken_language,
                    json.dumps(metadata_json),
                    meeting.user_id,
                    meeting.id,
                ]

                if exists:
                    cursor.execute(
                        """
                        UPDATE meetings
                        SET title = :1,
                            meet_url = :2,
                            status = 'PENDING',
                            scheduled_at = :3,
                            language_requested = :4,
                            metadata = :5,
                            created_by_user_id = :6,
                            deleted_at = NULL,
                            updated_at = SYSTIMESTAMP
                        WHERE session_id = :7
                        """,
                        values,
                    )
                else:
                    cursor.execute(
                        """
                        INSERT INTO meetings (
                            session_id, title, meet_url, status, scheduled_at,
                            language_requested, metadata, created_by_user_id
                        ) VALUES (:1, :2, :3, 'PENDING', :4, :5, :6, :7)
                        """,
                        [
                            meeting.id,
                            meeting.title,
                            meeting.meet_url,
                            utc_to_local(meeting.start_time),
                            meeting.spoken_language,
                            json.dumps(metadata_json),
                            meeting.user_id,
                        ],
                    )
                conn.commit()
            finally:
                conn.close()
        await run_blocking(_sync)

    async def load_scheduled_meetings(self) -> list[ScheduledMeeting]:
        def _sync():
            conn = _get_sync_connection(self.settings)
            try:
                cursor = conn.cursor()
                cursor.execute(
                    """
                    SELECT session_id, title, meet_url, scheduled_at, metadata, created_by_user_id
                    FROM meetings
                    WHERE status = 'PENDING' AND deleted_at IS NULL
                    ORDER BY scheduled_at
                    """
                )
                rows = cursor.fetchall()
                meetings = []
                for session_id, title, meet_url, scheduled_at, metadata_col, user_id in rows:
                    metadata_str = metadata_col.read() if hasattr(metadata_col, "read") else metadata_col
                    metadata_dict = metadata_str if isinstance(metadata_str, dict) else (json.loads(metadata_str) if metadata_str else {})
                    start_time = scheduled_at.replace(tzinfo=timezone.utc) if scheduled_at and scheduled_at.tzinfo is None else scheduled_at
                    if start_time is None and metadata_dict.get("scheduled_start"):
                        start_time = datetime.fromisoformat(metadata_dict["scheduled_start"]).replace(tzinfo=timezone.utc)
                    if start_time is None:
                        continue
                    meetings.append(
                        ScheduledMeeting(
                            id=session_id,
                            title=title,
                            meet_url=meet_url,
                            start_time=start_time,
                            duration_minutes=int(metadata_dict.get("duration_minutes") or 60),
                            spoken_language=metadata_dict.get("spoken_language"),
                            transcript_source=metadata_dict.get("transcript_source") or "captions_first",
                            report_language=metadata_dict.get("report_language") or "auto",
                            caption_translation_language=metadata_dict.get("caption_translation_language"),
                            enabled=bool(metadata_dict.get("enabled", True)),
                            user_id=user_id,
                        )
                    )
                return meetings
            finally:
                conn.close()
        return await run_blocking(_sync)

    async def delete_scheduled_meeting(self, session_id: str) -> None:
        def _sync():
            conn = _get_sync_connection(self.settings)
            try:
                cursor = conn.cursor()
                cursor.execute(
                    """
                    UPDATE meetings
                    SET status = 'CANCELLED',
                        deleted_at = SYSTIMESTAMP,
                        updated_at = SYSTIMESTAMP
                    WHERE session_id = :1 AND status = 'PENDING'
                    """,
                    [session_id],
                )
                conn.commit()
            finally:
                conn.close()
        await run_blocking(_sync)
    
    async def create_user(self, user_data: UserSignup) -> Optional[UserResponse]:
        """Create a new user in the database."""
        def _sync():
            conn = _get_sync_connection(self.settings)
            try:
                cursor = conn.cursor()
                cursor.execute(
                    """
                    INSERT INTO app_users (full_name, employee_id, email, department, designation)
                    VALUES (:1, :2, :3, :4, :5)
                    """,
                    [
                        user_data.full_name,
                        user_data.employee_id,
                        user_data.email,
                        user_data.department,
                        user_data.designation,
                    ],
                )
                # Get the inserted user
                cursor.execute(
                    """
                    SELECT user_id, full_name, employee_id, email, department, designation, created_at
                    FROM app_users
                    WHERE employee_id = :1
                    """,
                    [user_data.employee_id],
                )
                row = cursor.fetchone()
                conn.commit()
                if row:
                    user_id, full_name, emp_id, email, dept, desig, created_at = row
                    return UserResponse(
                        user_id=user_id,
                        full_name=full_name,
                        employee_id=emp_id,
                        email=email,
                        department=dept,
                        designation=desig,
                        created_at=created_at.replace(tzinfo=timezone.utc) if created_at.tzinfo is None else created_at
                    )
                else:
                    return None
            except oracledb.IntegrityError:
                # Unique constraint violation
                return None
            finally:
                conn.close()
        
        return await run_blocking(_sync)
    
    async def get_user_by_employee_id(self, employee_id: str) -> Optional[UserResponse]:
        """Get a user by employee ID."""
        def _sync():
            conn = _get_sync_connection(self.settings)
            try:
                cursor = conn.cursor()
                cursor.execute(
                    """
                    SELECT user_id, full_name, employee_id, email, department, designation, created_at
                    FROM app_users
                    WHERE employee_id = :1
                    """,
                    [employee_id],
                )
                row = cursor.fetchone()
                if not row:
                    return None
                
                user_id, full_name, emp_id, email, dept, desig, created_at = row
                return UserResponse(
                    user_id=user_id,
                    full_name=full_name,
                    employee_id=emp_id,
                    email=email,
                    department=dept,
                    designation=desig,
                    created_at=created_at.replace(tzinfo=timezone.utc) if created_at.tzinfo is None else created_at
                )
            finally:
                conn.close()
        
        return await run_blocking(_sync)
    
    async def get_user_by_email(self, email: str) -> Optional[UserResponse]:
        """Get a user by email."""
        def _sync():
            conn = _get_sync_connection(self.settings)
            try:
                cursor = conn.cursor()
                cursor.execute(
                    """
                    SELECT user_id, full_name, employee_id, email, department, designation, created_at
                    FROM app_users
                    WHERE email = :1
                    """,
                    [email],
                )
                row = cursor.fetchone()
                if not row:
                    return None
                
                user_id, full_name, emp_id, email_addr, dept, desig, created_at = row
                return UserResponse(
                    user_id=user_id,
                    full_name=full_name,
                    employee_id=emp_id,
                    email=email_addr,
                    department=dept,
                    designation=desig,
                    created_at=created_at.replace(tzinfo=timezone.utc) if created_at.tzinfo is None else created_at
                )
            finally:
                conn.close()
        
        return await run_blocking(_sync)
    
    async def log_login_attempt(self, employee_id: str, success: bool, ip_address: Optional[str] = None) -> None:
        """Log a login attempt."""
        def _sync():
            conn = _get_sync_connection(self.settings)
            try:
                cursor = conn.cursor()
                cursor.execute(
                    """
                    INSERT INTO login_logs (employee_id, status, ip_address)
                    VALUES (:1, :2, :3)
                    """,
                    [
                        employee_id,
                        "SUCCESS" if success else "FAILED",
                        ip_address
                    ],
                )
                conn.commit()
            finally:
                conn.close()
        
        await run_blocking(_sync)

    async def load_login_logs(
        self,
        employee_id: Optional[str] = None,
        *,
        limit: int = 50,
    ) -> list[LoginLogEntry]:
        def _sync():
            conn = _get_sync_connection(self.settings)
            try:
                cursor = conn.cursor()
                if employee_id is not None:
                    cursor.execute(
                        """
                        SELECT employee_id, status, login_time, ip_address
                        FROM login_logs
                        WHERE employee_id = :1
                        ORDER BY login_time DESC
                        """,
                        [employee_id],
                    )
                else:
                    cursor.execute(
                        """
                        SELECT employee_id, status, login_time, ip_address
                        FROM login_logs
                        ORDER BY login_time DESC
                        """
                    )
                rows = cursor.fetchall()
                logs = []
                for emp_id, status, login_time, ip_address in rows[: max(limit, 0)]:
                    ts = login_time.replace(tzinfo=timezone.utc) if login_time and login_time.tzinfo is None else login_time
                    logs.append(
                        LoginLogEntry(
                            employee_id=emp_id,
                            status=status,
                            login_time=ts or datetime.now(timezone.utc),
                            ip_address=ip_address,
                        )
                    )
                return logs
            finally:
                conn.close()
        return await run_blocking(_sync)
