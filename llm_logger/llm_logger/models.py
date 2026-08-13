"""Pydantic models for inference log events."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Optional
from uuid import uuid4

from pydantic import BaseModel, Field


class InferenceStatus(str, Enum):
    SUCCESS = "success"
    ERROR = "error"
    CANCELLED = "cancelled"


class InferenceLogEvent(BaseModel):
    """Schema for events published to the Redis Stream."""

    event_id: str = Field(default_factory=lambda: str(uuid4()))
    conversation_id: str
    message_id: Optional[str] = None
    provider: str
    model: str
    latency_ms: float
    ttft_ms: Optional[float] = None
    input_tokens: Optional[int] = None
    output_tokens: Optional[int] = None
    status: InferenceStatus = InferenceStatus.SUCCESS
    error_text: Optional[str] = None
    input_preview: Optional[str] = None
    output_preview: Optional[str] = None
    user_role: Optional[str] = None
    user_content: Optional[str] = None
    assistant_content: Optional[str] = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    def to_stream_fields(self) -> dict[str, str]:
        """Serialize to flat string dict for Redis XADD."""
        data = self.model_dump(mode="json")
        return {k: str(v) if v is not None else "" for k, v in data.items()}

    @classmethod
    def from_stream_fields(cls, fields: dict[str, Any]) -> InferenceLogEvent:
        """Deserialize from Redis stream entry fields."""
        cleaned: dict[str, Any] = {}
        for key, value in fields.items():
            if isinstance(value, bytes):
                value = value.decode("utf-8")
            cleaned[key] = None if value == "" else value
        return cls.model_validate(cleaned)
