"""Application configuration for ingestion-service."""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Config:
    database_url: str
    redis_url: str
    redis_stream_name: str
    redis_consumer_group: str
    consumer_name: str
    log_level: str

    @classmethod
    def from_env(cls) -> Config:
        import socket

        hostname = socket.gethostname()
        return cls(
            database_url=os.getenv(
                "DATABASE_URL",
                "postgresql://chatbot:chatbot@localhost:5432/chatbot",
            ),
            redis_url=os.getenv("REDIS_URL", "redis://localhost:6379/0"),
            redis_stream_name=os.getenv("REDIS_STREAM_NAME", "llm_inference_logs"),
            redis_consumer_group=os.getenv("REDIS_CONSUMER_GROUP", "ingestion-workers"),
            consumer_name=os.getenv("CONSUMER_NAME", f"worker-{hostname}"),
            log_level=os.getenv("LOG_LEVEL", "INFO"),
        )
