"""Application configuration loaded from environment."""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Config:
    llm_provider: str
    openai_api_key: str
    anthropic_api_key: str
    gemini_api_key: str
    database_url: str
    redis_url: str
    redis_stream_name: str
    llm_logger_queue_path: str
    log_level: str

    @classmethod
    def from_env(cls) -> Config:
        return cls(
            llm_provider=os.getenv("LLM_PROVIDER", "openai").lower(),
            openai_api_key=os.getenv("OPENAI_API_KEY", ""),
            anthropic_api_key=os.getenv("ANTHROPIC_API_KEY", ""),
            gemini_api_key=os.getenv("GEMINI_API_KEY", ""),
            database_url=os.getenv(
                "DATABASE_URL",
                "postgresql://chatbot:chatbot@localhost:5432/chatbot",
            ),
            redis_url=os.getenv("REDIS_URL", "redis://localhost:6379/0"),
            redis_stream_name=os.getenv("REDIS_STREAM_NAME", "llm_inference_logs"),
            llm_logger_queue_path=os.getenv(
                "LLM_LOGGER_QUEUE_PATH", "/tmp/llm_logger_queue"
            ),
            log_level=os.getenv("LOG_LEVEL", "INFO"),
        )
