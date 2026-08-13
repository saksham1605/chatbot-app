"""In-flight stream cancellation registry."""

from __future__ import annotations

import threading
from typing import Dict
from uuid import UUID


class StreamRegistry:
    """Tracks active streaming requests so they can be cancelled."""

    def __init__(self) -> None:
        self._cancel_events: Dict[UUID, threading.Event] = {}
        self._lock = threading.Lock()

    def register(self, conversation_id: UUID) -> threading.Event:
        event = threading.Event()
        with self._lock:
            self._cancel_events[conversation_id] = event
        return event

    def unregister(self, conversation_id: UUID) -> None:
        with self._lock:
            self._cancel_events.pop(conversation_id, None)

    def cancel(self, conversation_id: UUID) -> bool:
        with self._lock:
            event = self._cancel_events.get(conversation_id)
        if event:
            event.set()
            return True
        return False

    def is_cancelled(self, event: threading.Event) -> bool:
        return event.is_set()
