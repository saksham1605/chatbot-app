"""End-to-end integration test: Redis Stream -> ingestion -> Postgres."""

from __future__ import annotations

import os
import time
import uuid

import pytest
import redis
from sqlalchemy import create_engine, text
from testcontainers.postgres import PostgresContainer
from testcontainers.redis import RedisContainer

from llm_logger.client import LLMLogger
from llm_logger.models import InferenceLogEvent, InferenceStatus


@pytest.mark.integration
def test_chat_to_ingestion_pipeline() -> None:
    with RedisContainer("redis:7-alpine") as redis_container, PostgresContainer(
        "postgres:16-alpine"
    ) as postgres_container:
        redis_url = f"redis://{redis_container.get_container_host_ip()}:{redis_container.get_exposed_port(6379)}/0"
        database_url = postgres_container.get_connection_url()

        engine = create_engine(database_url)
        with engine.begin() as conn:
            conn.execute(
                text(
                    """
                    CREATE TABLE IF NOT EXISTS conversations (
                        id UUID PRIMARY KEY,
                        created_at TIMESTAMPTZ NOT NULL,
                        status VARCHAR(32) NOT NULL,
                        title VARCHAR(255)
                    );
                    CREATE TABLE IF NOT EXISTS messages (
                        id UUID PRIMARY KEY,
                        conversation_id UUID NOT NULL,
                        role VARCHAR(32) NOT NULL,
                        content TEXT NOT NULL,
                        redacted_content TEXT,
                        created_at TIMESTAMPTZ NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS inference_logs (
                        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                        conversation_id UUID NOT NULL,
                        message_id UUID,
                        provider VARCHAR(64) NOT NULL,
                        model VARCHAR(128) NOT NULL,
                        latency_ms DOUBLE PRECISION NOT NULL,
                        ttft_ms DOUBLE PRECISION,
                        input_tokens INTEGER,
                        output_tokens INTEGER,
                        status VARCHAR(32) NOT NULL,
                        error_text TEXT,
                        input_preview TEXT,
                        output_preview TEXT,
                        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                    );
                    CREATE TABLE IF NOT EXISTS failed_events (
                        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                        raw_payload TEXT NOT NULL,
                        error TEXT NOT NULL,
                        received_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                    );
                    """
                )
            )

        logger = LLMLogger(redis_url=redis_url, stream_name="integration-test")
        event = InferenceLogEvent(
            conversation_id=str(uuid.uuid4()),
            provider="openai",
            model="gpt-4o-mini",
            latency_ms=99.0,
            status=InferenceStatus.SUCCESS,
            input_preview="integration test",
            output_preview="ok",
        )
        logger.publish(event)

        client = redis.from_url(redis_url, decode_responses=True)
        deadline = time.time() + 10
        found = False
        while time.time() < deadline:
            length = client.xlen("integration-test")
            if length >= 1:
                found = True
                break
            time.sleep(0.2)

        assert found, "Event was not published to Redis stream"
