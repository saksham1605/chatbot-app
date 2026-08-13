"""Decorator and context manager for one-line LLM instrumentation."""

from __future__ import annotations

import functools
import time
from contextlib import contextmanager
from typing import Any, Callable, Generator, Optional, TypeVar

from llm_logger.client import LLMLogger
from llm_logger.models import InferenceLogEvent, InferenceStatus

F = TypeVar("F", bound=Callable[..., Any])


class InferenceContext:
    """Context manager capturing timing and result metadata for logging."""

    def __init__(
        self,
        logger: LLMLogger,
        conversation_id: str,
        provider: str,
        model: str,
        message_id: Optional[str] = None,
        input_preview: Optional[str] = None,
    ) -> None:
        self._logger = logger
        self._conversation_id = conversation_id
        self._message_id = message_id
        self._provider = provider
        self._model = model
        self._input_preview = input_preview
        self._start = 0.0
        self._ttft_ms: Optional[float] = None
        self._first_token_recorded = False
        self.status = InferenceStatus.SUCCESS
        self.error_text: Optional[str] = None
        self.output_preview: Optional[str] = None
        self.input_tokens: Optional[int] = None
        self.output_tokens: Optional[int] = None
        self.assistant_content: Optional[str] = None

    def __enter__(self) -> InferenceContext:
        self._start = time.perf_counter()
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        if exc_type is not None:
            self.status = InferenceStatus.ERROR
            self.error_text = str(exc)
        latency_ms = (time.perf_counter() - self._start) * 1000
        event = InferenceLogEvent(
            conversation_id=self._conversation_id,
            message_id=self._message_id,
            provider=self._provider,
            model=self._model,
            latency_ms=latency_ms,
            ttft_ms=self._ttft_ms,
            input_tokens=self.input_tokens,
            output_tokens=self.output_tokens,
            status=self.status,
            error_text=self.error_text,
            input_preview=self._input_preview,
            output_preview=self.output_preview,
            assistant_content=self.assistant_content,
        )
        self._logger.publish(event)
        return False

    def record_first_token(self) -> None:
        if not self._first_token_recorded:
            self._ttft_ms = (time.perf_counter() - self._start) * 1000
            self._first_token_recorded = True

    def set_result(
        self,
        content: str,
        input_tokens: Optional[int] = None,
        output_tokens: Optional[int] = None,
    ) -> None:
        self.assistant_content = content
        self.output_preview = content[:500] + ("..." if len(content) > 500 else "")
        self.input_tokens = input_tokens
        self.output_tokens = output_tokens


def log_inference(
    logger: LLMLogger,
    conversation_id: str,
    provider: str,
    model: str,
    message_id: Optional[str] = None,
    input_preview: Optional[str] = None,
) -> Callable[[F], F]:
    """Decorator wrapping an LLM call with automatic inference logging."""

    def decorator(fn: F) -> F:
        @functools.wraps(fn)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            with InferenceContext(
                logger=logger,
                conversation_id=conversation_id,
                provider=provider,
                model=model,
                message_id=message_id,
                input_preview=input_preview,
            ) as ctx:
                result = fn(*args, **kwargs)
                if hasattr(result, "content"):
                    ctx.set_result(
                        result.content,
                        getattr(result, "input_tokens", None),
                        getattr(result, "output_tokens", None),
                    )
                elif isinstance(result, str):
                    ctx.set_result(result)
                return result

        return wrapper  # type: ignore[return-value]

    return decorator


@contextmanager
def inference_context(
    logger: LLMLogger,
    conversation_id: str,
    provider: str,
    model: str,
    message_id: Optional[str] = None,
    input_preview: Optional[str] = None,
) -> Generator[InferenceContext, None, None]:
    with InferenceContext(
        logger=logger,
        conversation_id=conversation_id,
        provider=provider,
        model=model,
        message_id=message_id,
        input_preview=input_preview,
    ) as ctx:
        yield ctx
