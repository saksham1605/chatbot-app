"""Pydantic request/response schemas for chatbot API."""

from __future__ import annotations

from datetime import datetime
from typing import Literal, Optional
from uuid import UUID

from pydantic import BaseModel, Field


class ConversationCreate(BaseModel):
    title: Optional[str] = None


class ConversationResponse(BaseModel):
    id: UUID
    created_at: datetime
    status: str
    title: Optional[str] = None

    model_config = {"from_attributes": True}


class MessageResponse(BaseModel):
    id: UUID
    conversation_id: UUID
    role: str
    content: str
    redacted_content: Optional[str] = None
    created_at: datetime

    model_config = {"from_attributes": True}


class ConversationDetailResponse(ConversationResponse):
    messages: list[MessageResponse] = Field(default_factory=list)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=32000)
    stream: bool = True


class ChatResponse(BaseModel):
    message_id: UUID
    content: str
    role: Literal["assistant"] = "assistant"


class ErrorResponse(BaseModel):
    error: str
    detail: Optional[str] = None
