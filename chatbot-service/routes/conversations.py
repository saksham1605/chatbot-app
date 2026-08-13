"""Conversation and chat API routes."""

from __future__ import annotations

import json
import time
import uuid
from typing import Any, Generator

from flask import Blueprint, Response, current_app, jsonify, request
from sqlalchemy.orm import Session

from llm_logger import LLMLogger
from llm_logger.models import InferenceLogEvent, InferenceStatus
from models.db_models import Conversation, Message
from models.schemas import (
    ChatRequest,
    ConversationCreate,
    ConversationDetailResponse,
    ConversationResponse,
    ErrorResponse,
    MessageResponse,
)
from providers.base import LLMMessage
from providers.factory import get_default_model
from services.stream_registry import StreamRegistry

conversations_bp = Blueprint("conversations", __name__)


def _get_session() -> Session:
    return current_app.extensions["db_session"]()


def _get_logger() -> LLMLogger:
    return current_app.extensions["llm_logger"]


def _get_stream_registry() -> StreamRegistry:
    return current_app.extensions["stream_registry"]


@conversations_bp.post("/conversations")
def create_conversation() -> tuple[Any, int]:
    body = ConversationCreate.model_validate(request.get_json(silent=True) or {})
    session = _get_session()
    try:
        conv = Conversation(title=body.title or "New conversation")
        session.add(conv)
        session.commit()
        session.refresh(conv)
        return jsonify(ConversationResponse.model_validate(conv).model_dump(mode="json")), 201
    finally:
        session.close()


@conversations_bp.get("/conversations")
def list_conversations() -> tuple[Any, int]:
    session = _get_session()
    try:
        convs = (
            session.query(Conversation)
            .order_by(Conversation.created_at.desc())
            .limit(100)
            .all()
        )
        return jsonify(
            [ConversationResponse.model_validate(c).model_dump(mode="json") for c in convs]
        ), 200
    finally:
        session.close()


@conversations_bp.get("/conversations/<uuid:conversation_id>")
def get_conversation(conversation_id: uuid.UUID) -> tuple[Any, int]:
    session = _get_session()
    try:
        conv = session.get(Conversation, conversation_id)
        if not conv:
            return jsonify(ErrorResponse(error="not_found").model_dump()), 404
        detail = ConversationDetailResponse.model_validate(conv)
        detail.messages = [MessageResponse.model_validate(m) for m in conv.messages]
        return jsonify(detail.model_dump(mode="json")), 200
    finally:
        session.close()


@conversations_bp.post("/conversations/<uuid:conversation_id>/cancel")
def cancel_conversation(conversation_id: uuid.UUID) -> tuple[Any, int]:
    session = _get_session()
    registry = _get_stream_registry()
    try:
        conv = session.get(Conversation, conversation_id)
        if not conv:
            return jsonify(ErrorResponse(error="not_found").model_dump()), 404
        conv.status = "cancelled"
        session.commit()
        registry.cancel(conversation_id)
        return jsonify({"status": "cancelled"}), 200
    finally:
        session.close()


@conversations_bp.post("/conversations/<uuid:conversation_id>/chat")
def chat(conversation_id: uuid.UUID) -> Response | tuple[Any, int]:
    body = ChatRequest.model_validate(request.get_json(force=True))
    provider = current_app.extensions["llm_provider"]
    if provider is None:
        return jsonify(ErrorResponse(error="provider_not_configured").model_dump()), 503

    session = _get_session()
    config = current_app.extensions["config"]
    logger = _get_logger()
    registry = _get_stream_registry()
    model = get_default_model(provider.provider_name)

    try:
        conv = session.get(Conversation, conversation_id)
        if not conv:
            return jsonify(ErrorResponse(error="not_found").model_dump()), 404
        if conv.status == "cancelled":
            return jsonify(ErrorResponse(error="conversation_cancelled").model_dump()), 409

        user_msg = Message(
            conversation_id=conversation_id,
            role="user",
            content=body.message,
        )
        session.add(user_msg)
        session.commit()
        session.refresh(user_msg)

        history = [
            LLMMessage(role=m.role, content=m.content)
            for m in conv.messages
        ] + [LLMMessage(role="user", content=body.message)]

        if body.stream:
            return _stream_response(
                session=session,
                conv=conv,
                conversation_id=conversation_id,
                user_msg=user_msg,
                history=history,
                provider=provider,
                model=model,
                logger=logger,
                registry=registry,
            )

        return _sync_response(
            session=session,
            conv=conv,
            conversation_id=conversation_id,
            user_msg=user_msg,
            history=history,
            provider=provider,
            model=model,
            logger=logger,
        )
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def _sync_response(
    session: Session,
    conv: Conversation,
    conversation_id: uuid.UUID,
    user_msg: Message,
    history: list[LLMMessage],
    provider: Any,
    model: str,
    logger: LLMLogger,
) -> tuple[Any, int]:
    start = time.perf_counter()
    status = InferenceStatus.SUCCESS
    error_text = None
    content = ""
    input_tokens = None
    output_tokens = None

    try:
        result = provider.complete(history, model)
        content = result.content
        input_tokens = result.input_tokens
        output_tokens = result.output_tokens
    except Exception as exc:
        status = InferenceStatus.ERROR
        error_text = str(exc)
        latency_ms = (time.perf_counter() - start) * 1000
        _publish_log(
            logger=logger,
            conversation_id=str(conversation_id),
            message_id=str(user_msg.id),
            provider=provider.provider_name,
            model=model,
            latency_ms=latency_ms,
            ttft_ms=None,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            status=status,
            error_text=error_text,
            user_content=user_msg.content,
            assistant_content=None,
        )
        return jsonify(ErrorResponse(error="llm_error", detail=str(exc)).model_dump()), 502

    latency_ms = (time.perf_counter() - start) * 1000
    _publish_log(
        logger=logger,
        conversation_id=str(conversation_id),
        message_id=str(user_msg.id),
        provider=provider.provider_name,
        model=model,
        latency_ms=latency_ms,
        ttft_ms=None,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        status=status,
        error_text=error_text,
        user_content=user_msg.content,
        assistant_content=content,
    )

    assistant_msg = Message(
        conversation_id=conversation_id,
        role="assistant",
        content=content,
    )
    session.add(assistant_msg)
    if not conv.title or conv.title == "New conversation":
        conv.title = body_preview(user_msg.content)
    session.commit()

    return jsonify(
        {
            "message_id": str(assistant_msg.id),
            "content": content,
            "role": "assistant",
        }
    ), 200


def _stream_response(
    session: Session,
    conv: Conversation,
    conversation_id: uuid.UUID,
    user_msg: Message,
    history: list[LLMMessage],
    provider: Any,
    model: str,
    logger: LLMLogger,
    registry: StreamRegistry,
) -> Response:
    cancel_event = registry.register(conversation_id)
    start = time.perf_counter()

    def generate() -> Generator[str, None, None]:
        nonlocal session
        status = InferenceStatus.SUCCESS
        error_text = None
        content = ""
        ttft_ms = None
        input_tokens = None
        output_tokens = None

        try:
            gen = provider.stream(history, model)
            while True:
                if cancel_event.is_set():
                    status = InferenceStatus.CANCELLED
                    break
                try:
                    chunk = next(gen)
                except StopIteration as stop:
                    result = stop.value
                    if result:
                        content = result.content
                        ttft_ms = result.ttft_ms
                        input_tokens = result.input_tokens
                        output_tokens = result.output_tokens
                    break
                if chunk.is_first and ttft_ms is None:
                    ttft_ms = (time.perf_counter() - start) * 1000
                yield f"data: {json.dumps({'text': chunk.text, 'done': False})}\n\n"

            if status != InferenceStatus.CANCELLED and content:
                assistant_msg = Message(
                    conversation_id=conversation_id,
                    role="assistant",
                    content=content,
                )
                session.add(assistant_msg)
                if not conv.title or conv.title == "New conversation":
                    conv.title = body_preview(user_msg.content)
                session.commit()
                yield f"data: {json.dumps({'text': '', 'done': True, 'message_id': str(assistant_msg.id)})}\n\n"
            else:
                yield f"data: {json.dumps({'text': '', 'done': True, 'cancelled': status == InferenceStatus.CANCELLED})}\n\n"
        except Exception as exc:
            status = InferenceStatus.ERROR
            error_text = str(exc)
            yield f"data: {json.dumps({'error': str(exc), 'done': True})}\n\n"
        finally:
            latency_ms = (time.perf_counter() - start) * 1000
            _publish_log(
                logger=logger,
                conversation_id=str(conversation_id),
                message_id=str(user_msg.id),
                provider=provider.provider_name,
                model=model,
                latency_ms=latency_ms,
                ttft_ms=ttft_ms,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                status=status,
                error_text=error_text,
                user_content=user_msg.content,
                assistant_content=content if content else None,
            )
            registry.unregister(conversation_id)

    return Response(
        generate(),
        mimetype="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


def _publish_log(
    logger: LLMLogger,
    conversation_id: str,
    message_id: str,
    provider: str,
    model: str,
    latency_ms: float,
    ttft_ms: float | None,
    input_tokens: int | None,
    output_tokens: int | None,
    status: InferenceStatus,
    error_text: str | None,
    user_content: str,
    assistant_content: str | None,
) -> None:
    event = InferenceLogEvent(
        conversation_id=conversation_id,
        message_id=message_id,
        provider=provider,
        model=model,
        latency_ms=latency_ms,
        ttft_ms=ttft_ms,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        status=status,
        error_text=error_text,
        input_preview=body_preview(user_content),
        output_preview=body_preview(assistant_content) if assistant_content else None,
        user_content=user_content,
        assistant_content=assistant_content,
    )
    logger.publish(event)


def body_preview(text: str | None, max_len: int = 500) -> str | None:
    if text is None:
        return None
    return text[:max_len] + ("..." if len(text) > max_len else "")
