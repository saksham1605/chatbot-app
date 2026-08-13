"""Redis Stream publisher with disk fallback and background retry."""

from __future__ import annotations

import logging
import threading
import time
from typing import Callable, Optional

import redis

from llm_logger.fallback import DiskQueue
from llm_logger.models import InferenceLogEvent

logger = logging.getLogger(__name__)


class LLMLogger:
    """Non-blocking inference log publisher."""

    def __init__(
        self,
        redis_url: str,
        stream_name: str = "llm_inference_logs",
        queue_path: str = "/tmp/llm_logger_queue",
        max_stream_len: int = 100_000,
    ) -> None:
        self._redis_url = redis_url
        self._stream_name = stream_name
        self._max_stream_len = max_stream_len
        self._disk_queue = DiskQueue(queue_path)
        self._redis: Optional[redis.Redis] = None
        self._retry_thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._publish_lock = threading.Lock()

    def _get_redis(self) -> redis.Redis:
        if self._redis is None:
            self._redis = redis.from_url(
                self._redis_url,
                decode_responses=True,
                socket_connect_timeout=2,
                socket_timeout=2,
            )
        return self._redis

    def _try_publish_redis(self, event: InferenceLogEvent) -> bool:
        try:
            client = self._get_redis()
            client.xadd(
                self._stream_name,
                event.to_stream_fields(),
                maxlen=self._max_stream_len,
                approximate=True,
            )
            return True
        except Exception as exc:
            logger.warning("redis_publish_failed", extra={"error": str(exc)})
            self._redis = None
            return False

    def publish(self, event: InferenceLogEvent) -> None:
        """Publish without raising or blocking the caller."""
        with self._publish_lock:
            if self._try_publish_redis(event):
                return
            try:
                self._disk_queue.enqueue(event)
                logger.info(
                    "event_queued_to_disk",
                    extra={"event_id": event.event_id, "pending": self._disk_queue.pending_count()},
                )
            except Exception as exc:
                logger.error("disk_queue_failed", extra={"error": str(exc), "event_id": event.event_id})

    def start_retry_worker(self, interval_seconds: float = 5.0) -> None:
        if self._retry_thread and self._retry_thread.is_alive():
            return
        self._stop_event.clear()
        self._retry_thread = threading.Thread(
            target=self._retry_loop,
            args=(interval_seconds,),
            daemon=True,
            name="llm-logger-retry",
        )
        self._retry_thread.start()

    def stop_retry_worker(self) -> None:
        self._stop_event.set()
        if self._retry_thread:
            self._retry_thread.join(timeout=5)

    def _retry_loop(self, base_interval: float) -> None:
        backoff = base_interval
        while not self._stop_event.is_set():
            batch = self._disk_queue.dequeue_batch()
            if not batch:
                backoff = base_interval
                self._stop_event.wait(backoff)
                continue

            success_any = False
            for row_id, event, retry_count in batch:
                if self._try_publish_redis(event):
                    self._disk_queue.remove(row_id)
                    success_any = True
                    backoff = base_interval
                else:
                    self._disk_queue.increment_retry(row_id)
                    backoff = min(base_interval * (2 ** min(retry_count, 6)), 300)

            if not success_any:
                self._stop_event.wait(backoff)

    @property
    def pending_disk_count(self) -> int:
        return self._disk_queue.pending_count()
