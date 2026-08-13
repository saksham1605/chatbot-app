"""SQLite WAL-backed local queue for failed Redis publishes."""

from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Generator, Iterator

from llm_logger.models import InferenceLogEvent


class DiskQueue:
    """Append-only SQLite queue with WAL mode for durability."""

    def __init__(self, queue_path: str) -> None:
        self._path = Path(queue_path)
        self._path.mkdir(parents=True, exist_ok=True)
        self._db_path = self._path / "queue.db"
        self._lock = threading.Lock()
        self._init_db()

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS pending_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    payload TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    retry_count INTEGER NOT NULL DEFAULT 0
                )
                """
            )
            conn.commit()

    @contextmanager
    def _connect(self) -> Generator[sqlite3.Connection, None, None]:
        conn = sqlite3.connect(self._db_path, timeout=30)
        try:
            yield conn
        finally:
            conn.close()

    def enqueue(self, event: InferenceLogEvent) -> None:
        payload = event.model_dump_json()
        now = datetime.now(timezone.utc).isoformat()
        with self._lock:
            with self._connect() as conn:
                conn.execute(
                    "INSERT INTO pending_events (payload, created_at) VALUES (?, ?)",
                    (payload, now),
                )
                conn.commit()

    def dequeue_batch(self, limit: int = 50) -> list[tuple[int, InferenceLogEvent, int]]:
        with self._lock:
            with self._connect() as conn:
                rows = conn.execute(
                    """
                    SELECT id, payload, retry_count
                    FROM pending_events
                    ORDER BY id ASC
                    LIMIT ?
                    """,
                    (limit,),
                ).fetchall()
        result: list[tuple[int, InferenceLogEvent, int]] = []
        for row_id, payload, retry_count in rows:
            event = InferenceLogEvent.model_validate_json(payload)
            result.append((row_id, event, retry_count))
        return result

    def remove(self, row_id: int) -> None:
        with self._lock:
            with self._connect() as conn:
                conn.execute("DELETE FROM pending_events WHERE id = ?", (row_id,))
                conn.commit()

    def increment_retry(self, row_id: int) -> None:
        with self._lock:
            with self._connect() as conn:
                conn.execute(
                    "UPDATE pending_events SET retry_count = retry_count + 1 WHERE id = ?",
                    (row_id,),
                )
                conn.commit()

    def pending_count(self) -> int:
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) FROM pending_events").fetchone()
            return int(row[0]) if row else 0
