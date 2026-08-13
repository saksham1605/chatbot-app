"""Anthropic provider adapter."""

from __future__ import annotations

import time
from typing import Generator, Iterable

import anthropic

from providers.base import LLMMessage, LLMProvider, LLMResponse, StreamChunk, StreamResult


class AnthropicProvider(LLMProvider):
    def __init__(self, api_key: str) -> None:
        self._client = anthropic.Anthropic(api_key=api_key)

    @property
    def provider_name(self) -> str:
        return "anthropic"

    def _to_anthropic_messages(
        self, messages: Iterable[LLMMessage]
    ) -> tuple[str | None, list[dict[str, str]]]:
        system_parts: list[str] = []
        conv: list[dict[str, str]] = []
        for msg in messages:
            if msg.role == "system":
                system_parts.append(msg.content)
            else:
                conv.append({"role": msg.role, "content": msg.content})
        system = "\n".join(system_parts) if system_parts else None
        return system, conv

    def complete(self, messages: Iterable[LLMMessage], model: str) -> LLMResponse:
        system, conv = self._to_anthropic_messages(messages)
        kwargs: dict = {"model": model, "max_tokens": 4096, "messages": conv}
        if system:
            kwargs["system"] = system
        response = self._client.messages.create(**kwargs)
        text = "".join(
            block.text for block in response.content if block.type == "text"
        )
        return LLMResponse(
            content=text,
            input_tokens=response.usage.input_tokens,
            output_tokens=response.usage.output_tokens,
            model=model,
        )

    def stream(
        self, messages: Iterable[LLMMessage], model: str
    ) -> Generator[StreamChunk, None, StreamResult]:
        system, conv = self._to_anthropic_messages(messages)
        kwargs: dict = {"model": model, "max_tokens": 4096, "messages": conv}
        if system:
            kwargs["system"] = system

        start = time.perf_counter()
        ttft_ms: float | None = None
        parts: list[str] = []
        input_tokens = None
        output_tokens = None

        with self._client.messages.stream(**kwargs) as stream:
            for text in stream.text_stream:
                if ttft_ms is None:
                    ttft_ms = (time.perf_counter() - start) * 1000
                parts.append(text)
                yield StreamChunk(text=text, is_first=ttft_ms is not None and len(parts) == 1)
            final = stream.get_final_message()
            input_tokens = final.usage.input_tokens
            output_tokens = final.usage.output_tokens

        return StreamResult(
            content="".join(parts),
            ttft_ms=ttft_ms,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            model=model,
        )
