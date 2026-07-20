"""Meeting Scheduler.

Holds the queue of upcoming meetings and hands each one to the MeetingManager
at its scheduled start time. A simple, dependency-light async loop checks the
queue every few seconds and fires due meetings; this is easy to reason about
and trivially future-proof (swap the in-memory queue for a Redis sorted set
or an Oracle table without touching the manager or sessions).

Meetings can also be added on the fly via add_meeting(), and the dashboard
can trigger an immediate (ad-hoc) meeting through the manager directly.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Optional

from app.core.manager.meeting_manager import MeetingManager
from app.infrastructure.utils.logger import get_logger
from app.infrastructure.utils.models import ScheduledMeeting

log = get_logger(__name__)


class MeetingScheduler:
    """Fires scheduled meetings at their start time into the manager.

    The queue is mirrored to a JSON file on disk so that meetings scheduled
    for the future survive a backend restart. The file lives next to the
    per-meeting data directories and is rewritten whenever the queue changes.
    """

    CHECK_INTERVAL_SECONDS = 5

    def __init__(self, manager: MeetingManager) -> None:
        self.manager = manager
        self._queue: dict[str, ScheduledMeeting] = {}
        self._fired: set[str] = set()
        self._task: Optional[asyncio.Task] = None
        self._storage_tasks: set[asyncio.Task] = set()
        self._stop = asyncio.Event()
        self._restored = False

    # ------------------------------------------------------------------ #
    # Persistence
    # ------------------------------------------------------------------ #
    async def _restore_from_storage(self) -> None:
        """Restore persisted upcoming meetings into the in-memory queue."""
        if self._restored:
            return
        self._restored = True
        try:
            stored = await self.manager.storage.load_scheduled_meetings()
        except Exception as exc:
            log.warning("Could not restore scheduled meetings: %s", exc)
            return

        now = datetime.now(timezone.utc)
        restored = 0
        for meeting in stored:
            if meeting.id in self._queue:
                continue
            start = meeting.start_time
            if start.tzinfo is None:
                start = start.replace(tzinfo=timezone.utc)
            self._queue[meeting.id] = meeting
            if start <= now:
                # Already due while we were down; do not fire retroactively.
                self._fired.add(meeting.id)
            else:
                restored += 1
        if restored:
            log.info("Restored %d upcoming scheduled meeting(s) from storage", restored)

    def _track_storage_task(self, coro, name: str) -> None:
        try:
            task = asyncio.create_task(coro, name=name)
        except RuntimeError:
            return
        self._storage_tasks.add(task)
        task.add_done_callback(self._storage_tasks.discard)

    def add_meeting(self, meeting: ScheduledMeeting) -> None:
        """Register an upcoming meeting."""
        self._queue[meeting.id] = meeting
        self._track_storage_task(
            self.manager.storage.save_scheduled_meeting(meeting),
            f"scheduler-save-{meeting.id}",
        )
        log.info(
            "Scheduled meeting %s (%s) at %s",
            meeting.id, meeting.title, meeting.start_time.isoformat(),
        )

    def add_meetings(self, meetings: list[ScheduledMeeting]) -> None:
        for m in meetings:
            self.add_meeting(m)

    def cancel_meeting(self, meeting_id: str) -> bool:
        removed = self._queue.pop(meeting_id, None) is not None
        if removed:
            self._track_storage_task(
                self.manager.storage.delete_scheduled_meeting(meeting_id),
                f"scheduler-delete-{meeting_id}",
            )
        return removed

    @property
    def upcoming(self) -> list[ScheduledMeeting]:
        return [m for m in self._queue.values() if m.id not in self._fired]

    def start(self) -> None:
        self._task = asyncio.create_task(self._run(), name="scheduler")
        log.info("Scheduler started")

    async def stop(self) -> None:
        self._stop.set()
        if self._task:
            await asyncio.gather(self._task, return_exceptions=True)
        if self._storage_tasks:
            await asyncio.gather(*list(self._storage_tasks), return_exceptions=True)
        log.info("Scheduler stopped")

    async def _run(self) -> None:
        await self._restore_from_storage()
        while not self._stop.is_set():
            try:
                await self._fire_due_meetings()
            except Exception as exc:
                log.error("Scheduler tick failed: %s", exc)
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=self.CHECK_INTERVAL_SECONDS)
            except asyncio.TimeoutError:
                pass

    async def _fire_due_meetings(self) -> None:
        now = datetime.now(timezone.utc)
        for meeting in list(self._queue.values()):
            if meeting.id in self._fired or not meeting.enabled:
                continue
            start = meeting.start_time
            if start.tzinfo is None:
                start = start.replace(tzinfo=timezone.utc)
            if start <= now:
                self._fired.add(meeting.id)
                log.info("Firing scheduled meeting %s", meeting.id)
                await self.manager.start_session(meeting, user_id=meeting.user_id)
