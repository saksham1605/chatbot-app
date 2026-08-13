"""OpenAI provider adapter."""

from __future__ import annotations

import time
from typing import Generator, Iterable

from openai import OpenAI

from providers.base import LLMMessage, LLMProvider, LLMResponse, StreamChunk, StreamResult


class OpenAIProvider(LLMProvider):
    def __init__(self, api_key: str) -> None:
        self._client = OpenAI(api_key=api_key)

    @property
    def provider_name(self) -> str:
        return "openai"

    def _to_openai_messages(self, messages: Iterable[LLMMessage]) -> list[dict[str, str]]:
        return [{"role": m.role, "content": m.content} for m in messages]

    def complete(self, messages: Iterable[LLMMessage], model: str) -> LLMResponse:
        response = self._client.chat.completions.create(
            model=model,
            messages=self._to_openai_messages(messages),
        )
        choice = response.choices[0]
        usage = response.usage
        return LLMResponse(
            content=choice.message.content or "",
            input_tokens=usage.prompt_tokens if usage else None,
            output_tokens=usage.completion_tokens if usage else None,
            model=model,
        )

    def stream(
        self, messages: Iterable[LLMMessage], model: str
    ) -> Generator[StreamChunk, None, StreamResult]:
        start = time.perf_counter()
        ttft_ms: float | None = None
        parts: list[str] = []
        first = True

        stream = self._client.chat.completions.create(
            model=model,
            messages=self._to_openai_messages(messages),
            stream=True,
            stream_options={"include_usage": True},
        )

        usage = None
        for chunk in stream:
            if chunk.usage:
                usage = chunk.usage
            if not chunk.choices:
                continue
            delta = chunk.choices[0].delta.content
            if delta:
                if first:
                    ttft_ms = (time.perf_counter() - start) * 1000
                    first = False
                parts.append(delta)
                yield StreamChunk(text=delta, is_first=ttft_ms is not None and len(parts) == 1)

        return StreamResult(
            content="".join(parts),
            ttft_ms=ttft_ms,
            input_tokens=usage.prompt_tokens if usage else None,
            output_tokens=usage.completion_tokens if usage else None,
            model=model,
        )
