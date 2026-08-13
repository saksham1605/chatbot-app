"""Google Gemini provider adapter."""

from __future__ import annotations

import time
from typing import Generator, Iterable

import google.generativeai as genai

from providers.base import LLMMessage, LLMProvider, LLMResponse, StreamChunk, StreamResult


class GeminiProvider(LLMProvider):
    def __init__(self, api_key: str) -> None:
        genai.configure(api_key=api_key)
        self._genai = genai

    @property
    def provider_name(self) -> str:
        return "gemini"

    def _to_gemini_history(self, messages: Iterable[LLMMessage]) -> list[dict[str, str]]:
        history: list[dict[str, str]] = []
        for msg in messages:
            role = "user" if msg.role == "user" else "model"
            if msg.role == "system":
                role = "user"
            history.append({"role": role, "parts": [msg.content]})
        return history

    def complete(self, messages: Iterable[LLMMessage], model: str) -> LLMResponse:
        msg_list = list(messages)
        if not msg_list:
            return LLMResponse(content="", model=model)
        model_obj = self._genai.GenerativeModel(model)
        if len(msg_list) == 1:
            response = model_obj.generate_content(msg_list[-1].content)
        else:
            chat = model_obj.start_chat(history=self._to_gemini_history(msg_list[:-1]))
            response = chat.send_message(msg_list[-1].content)
        text = response.text or ""
        usage = getattr(response, "usage_metadata", None)
        return LLMResponse(
            content=text,
            input_tokens=getattr(usage, "prompt_token_count", None) if usage else None,
            output_tokens=getattr(usage, "candidates_token_count", None) if usage else None,
            model=model,
        )

    def stream(
        self, messages: Iterable[LLMMessage], model: str
    ) -> Generator[StreamChunk, None, StreamResult]:
        msg_list = list(messages)
        model_obj = self._genai.GenerativeModel(model)
        start = time.perf_counter()
        ttft_ms: float | None = None
        parts: list[str] = []

        if len(msg_list) == 1:
            response = model_obj.generate_content(msg_list[-1].content, stream=True)
        else:
            chat = model_obj.start_chat(history=self._to_gemini_history(msg_list[:-1]))
            response = chat.send_message(msg_list[-1].content, stream=True)

        for chunk in response:
            text = chunk.text or ""
            if text:
                if ttft_ms is None:
                    ttft_ms = (time.perf_counter() - start) * 1000
                parts.append(text)
                yield StreamChunk(text=text, is_first=ttft_ms is not None and len(parts) == 1)

        return StreamResult(content="".join(parts), ttft_ms=ttft_ms, model=model)
