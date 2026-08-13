"""Redis Stream consumer and event processor."""

from __future__ import annotations

import json
import threading
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

import redis
from pydantic import ValidationError
from sqlalchemy.orm import Session

from config import Config
from logging_setup import get_logger
from metrics.prometheus import (
    INGESTION_ERRORS,
    INGESTION_LATENCY,
    TOKEN_THROUGHPUT,
    VALIDATION_FAILURES,
)
from models.db_models import Conversation, FailedEvent, InferenceLog, Message
from pii.redactor import redact_pii

log = get_logger("consumer")


class StreamConsumer:
    """Background consumer reading from Redis Stream consumer group."""

    def __init__(
        self,
        config: Config,
        session_factory,
    ) -> None:
        self._config = config
        self._session_factory = session_factory
        self._redis = redis.from_url(config.redis_url, decode_responses=True)
        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._ensure_consumer_group()

    def _ensure_consumer_group(self) -> None:
        try:
            self._redis.xgroup_create(
                self._config.redis_stream_name,
                self._config.redis_consumer_group,
                id="0",
                mkstream=True,
            )
        except redis.exceptions.ResponseError as exc:
            if "BUSYGROUP" not in str(exc):
                raise

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run, daemon=True, name="stream-consumer")
        self._thread.start()
        log.info("consumer_started", consumer=self._config.consumer_name)

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread:
            self._thread.join(timeout=10)

    def _run(self) -> None:
        while not self._stop_event.is_set():
            try:
                messages = self._redis.xreadgroup(
                    groupname=self._config.redis_consumer_group,
                    consumername=self._config.consumer_name,
                    streams={self._config.redis_stream_name: ">"},
                    count=10,
                    block=2000,
                )
            except Exception as exc:
                log.error("xreadgroup_failed", error=str(exc))
                self._stop_event.wait(5)
                continue

            if not messages:
                continue

            for _stream, entries in messages:
                for entry_id, fields in entries:
                    self._process_entry(entry_id, fields)

    def _process_entry(self, entry_id: str, fields: dict[str, Any]) -> None:
        session: Session = self._session_factory()
        provider = fields.get("provider", "unknown")
        model = fields.get("model", "unknown")
        try:
            with INGESTION_LATENCY.labels(provider=provider, model=model).time():
                event = self._validate_event(fields)
                if event is None:
                    return
                self._persist_event(session, event)
                session.commit()
                if event.get("input_tokens"):
                    TOKEN_THROUGHPUT.labels(
                        provider=provider, model=model, direction="input"
                    ).inc(int(event["input_tokens"]))
                if event.get("output_tokens"):
                    TOKEN_THROUGHPUT.labels(
                        provider=provider, model=model, direction="output"
                    ).inc(int(event["output_tokens"]))
            self._redis.xack(
                self._config.redis_stream_name,
                self._config.redis_consumer_group,
                entry_id,
            )
        except Exception as exc:
            session.rollback()
            log.error("process_entry_failed", entry_id=entry_id, error=str(exc))
            INGESTION_ERRORS.labels(provider=provider, model=model, status="error").inc()
        finally:
            session.close()

    def _validate_event(self, fields: dict[str, Any]) -> dict[str, Any] | None:
        from llm_logger.models import InferenceLogEvent

        try:
            event = InferenceLogEvent.from_stream_fields(fields)
            return event.model_dump()
        except ValidationError as exc:
            VALIDATION_FAILURES.inc()
            session: Session = self._session_factory()
            try:
                failed = FailedEvent(
                    raw_payload=json.dumps(fields),
                    error=str(exc),
                )
                session.add(failed)
                session.commit()
                log.warning("validation_failed", error=str(exc))
            finally:
                session.close()
            return None

    def _persist_event(self, session: Session, event: dict[str, Any]) -> None:
        conv_id = uuid.UUID(event["conversation_id"])
        conv = session.get(Conversation, conv_id)
        if not conv:
            conv = Conversation(
                id=conv_id,
                created_at=datetime.now(timezone.utc),
                status="active",
            )
            session.add(conv)

        message_id = event.get("message_id")
        if message_id and event.get("user_content"):
            msg_uuid = uuid.UUID(message_id)
            existing = session.get(Message, msg_uuid)
            if not existing:
                user_msg = Message(
                    id=msg_uuid,
                    conversation_id=conv_id,
                    role="user",
                    content=event["user_content"],
                    redacted_content=redact_pii(event["user_content"]),
                    created_at=datetime.now(timezone.utc),
                )
                session.add(user_msg)

        if event.get("assistant_content"):
            assistant_msg = Message(
                id=uuid.uuid4(),
                conversation_id=conv_id,
                role="assistant",
                content=event["assistant_content"],
                redacted_content=redact_pii(event["assistant_content"]),
                created_at=datetime.now(timezone.utc),
            )
            session.add(assistant_msg)

        inference = InferenceLog(
            conversation_id=conv_id,
            message_id=uuid.UUID(message_id) if message_id else None,
            provider=event["provider"],
            model=event["model"],
            latency_ms=float(event["latency_ms"]),
            ttft_ms=float(event["ttft_ms"]) if event.get("ttft_ms") else None,
            input_tokens=event.get("input_tokens"),
            output_tokens=event.get("output_tokens"),
            status=event.get("status", "success"),
            error_text=event.get("error_text"),
            input_preview=redact_pii(event.get("input_preview")),
            output_preview=redact_pii(event.get("output_preview")),
        )
        session.add(inference)
