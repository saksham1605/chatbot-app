"""Tests for ingestion validation and dead-letter handling."""

from __future__ import annotations

import uuid
from unittest.mock import MagicMock

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from ingestion_service_compat import Base, FailedEvent, InferenceLog, Message, StreamConsumer


@pytest.fixture
def session_factory():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)


@pytest.fixture
def consumer(session_factory):
    config = MagicMock()
    config.redis_url = "redis://localhost:6379/0"
    config.redis_stream_name = "test-stream"
    config.redis_consumer_group = "test-group"
    config.consumer_name = "test-consumer"

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(
            "consumer.stream_consumer.StreamConsumer._ensure_consumer_group",
            lambda self: None,
        )
        instance = StreamConsumer(config, session_factory)
    instance._redis = MagicMock()
    return instance


def test_invalid_event_goes_to_failed_events(consumer, session_factory) -> None:
    fields = {"provider": "openai", "model": "gpt-4o-mini", "latency_ms": "not-a-number"}
    consumer._process_entry("1-0", fields)

    session = session_factory()
    failed = session.query(FailedEvent).all()
    session.close()
    assert len(failed) == 1


def test_valid_event_persists_inference_log(consumer, session_factory) -> None:
    conv_id = str(uuid.uuid4())
    msg_id = str(uuid.uuid4())
    fields = {
        "event_id": str(uuid.uuid4()),
        "conversation_id": conv_id,
        "message_id": msg_id,
        "provider": "openai",
        "model": "gpt-4o-mini",
        "latency_ms": "150.5",
        "ttft_ms": "45.2",
        "input_tokens": "10",
        "output_tokens": "20",
        "status": "success",
        "error_text": "",
        "input_preview": "hello",
        "output_preview": "world",
        "user_content": "hello",
        "assistant_content": "world",
        "created_at": "2026-01-01T00:00:00+00:00",
    }

    consumer._process_entry("1-0", fields)
    consumer._redis.xack.assert_called_once()

    session = session_factory()
    logs = session.query(InferenceLog).all()
    messages = session.query(Message).all()
    session.close()
    assert len(logs) == 1
    assert logs[0].provider == "openai"
    assert len(messages) >= 1
