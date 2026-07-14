"""Lightweight in-process event bus for SSE streaming.

Provides a publish/subscribe mechanism so that the API layer can stream
real-time events (state changes, new captions, participant updates) to
connected SSE clients without tight coupling to session internals.
"""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from typing import Any, AsyncGenerator, Dict, Optional


class EventBus:
    """Simple async pub/sub for SSE event streaming."""

    def __init__(self) -> None:
        self._subscribers: Dict[str, asyncio.Queue] = {}

    async def subscribe(self, session_id: str = "__all__") -> tuple[str, asyncio.Queue]:
        """Create a new subscription. Returns (subscription_id, queue)."""
        sub_id = str(uuid.uuid4())
        queue: asyncio.Queue = asyncio.Queue(maxsize=200)
        self._subscribers[sub_id] = queue
        return sub_id, queue

    async def unsubscribe(self, sub_id: str) -> None:
        """Remove a subscription."""
        self._subscribers.pop(sub_id, None)

    async def publish(self, session_id: str, event_type: str, data: dict) -> None:
        """Publish an event to all subscribers."""
        msg = {
            "session_id": session_id,
            "type": event_type,
            "data": data,
            "timestamp": time.time(),
        }
        for q in list(self._subscribers.values()):
            try:
                q.put_nowait(msg)
            except asyncio.QueueFull:
                # Drop oldest message and try again
                try:
                    q.get_nowait()
                    q.put_nowait(msg)
                except Exception:
                    pass


# Module-level singleton shared across the application
event_bus = EventBus()
