"""Persistent session event log (append-only JSONL).

Every significant event during a session's lifecycle — state transitions,
stage completions, watchdog alerts, errors — is written as a single JSON
line to ``{session_dir}/events.jsonl``.  This file is the **durable truth
stream** for a session: it survives process restarts and can be replayed
for debugging, performance profiling, or building a timeline UI later.

The writer is intentionally synchronous (plain file append) so it never
blocks the async pipeline.  Callers in async context wrap it with
``run_blocking()``.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from pydantic import BaseModel, Field


class SessionEvent(BaseModel):
    """A single structured event in the session's lifecycle log."""

    session_id: str
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    stage: Optional[str] = None          # Current SessionState value, or None for system events
    event_type: str = "INFO"             # STATE_CHANGE | STAGE_PROGRESS | WATCHDOG_ALERT | ERROR | INFO
    payload: dict = Field(default_factory=dict)


class SessionEventLog:
    """Append-only JSONL writer for a session's durable event stream."""

    def __init__(self, session_dir: Path) -> None:
        self._path = session_dir / "events.jsonl"

    # ------------------------------------------------------------------ #
    # Write
    # ------------------------------------------------------------------ #
    def emit(self, event: SessionEvent) -> None:
        """Append one event as a JSON line.  Safe to call from any thread."""
        try:
            with open(self._path, "a", encoding="utf-8") as fh:
                fh.write(event.model_dump_json() + "\n")
        except OSError:
            pass  # Event logging must never crash the pipeline

    # ------------------------------------------------------------------ #
    # Read
    # ------------------------------------------------------------------ #
    def read_all(self) -> list[SessionEvent]:
        """Parse and return every event in the log (oldest first)."""
        if not self._path.exists():
            return []
        events: list[SessionEvent] = []
        with open(self._path, "r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    events.append(SessionEvent.model_validate_json(line))
                except Exception:
                    continue  # skip malformed lines
        return events

    @property
    def path(self) -> Path:
        return self._path
