"""Tests for SDK disk fallback and retry behavior."""

from __future__ import annotations

import time
from unittest.mock import MagicMock, patch

import pytest

from llm_logger.client import LLMLogger
from llm_logger.fallback import DiskQueue
from llm_logger.models import InferenceLogEvent, InferenceStatus


@pytest.fixture
def sample_event() -> InferenceLogEvent:
    return InferenceLogEvent(
        conversation_id="11111111-1111-1111-1111-111111111111",
        provider="openai",
        model="gpt-4o-mini",
        latency_ms=123.4,
        status=InferenceStatus.SUCCESS,
        input_preview="hello",
    )


def test_disk_queue_enqueue_dequeue(tmp_path, sample_event: InferenceLogEvent) -> None:
    queue = DiskQueue(str(tmp_path / "queue"))
    queue.enqueue(sample_event)
    batch = queue.dequeue_batch()
    assert len(batch) == 1
    row_id, event, retry_count = batch[0]
    assert event.conversation_id == sample_event.conversation_id
    assert retry_count == 0
    queue.remove(row_id)
    assert queue.pending_count() == 0


def test_publish_falls_back_to_disk_when_redis_unavailable(tmp_path, sample_event: InferenceLogEvent) -> None:
    logger = LLMLogger(
        redis_url="redis://invalid:6379/0",
        queue_path=str(tmp_path / "queue"),
    )
    logger.publish(sample_event)
    assert logger.pending_disk_count == 1


def test_retry_worker_drains_disk_queue(tmp_path, sample_event: InferenceLogEvent) -> None:
    logger = LLMLogger(
        redis_url="redis://localhost:6379/0",
        queue_path=str(tmp_path / "queue"),
    )
    logger._disk_queue.enqueue(sample_event)

    with patch.object(logger, "_try_publish_redis", return_value=True) as mock_publish:
        logger.start_retry_worker(interval_seconds=0.1)
        time.sleep(0.5)
        logger.stop_retry_worker()
        mock_publish.assert_called()
        assert logger.pending_disk_count == 0


def test_publish_never_raises(tmp_path, sample_event: InferenceLogEvent) -> None:
    logger = LLMLogger(
        redis_url="redis://invalid:6379/0",
        queue_path=str(tmp_path / "queue"),
    )
    with patch.object(DiskQueue, "enqueue", side_effect=RuntimeError("disk full")):
        logger.publish(sample_event)
