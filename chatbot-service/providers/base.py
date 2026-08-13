"""Abstract LLM provider interface and shared types."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Generator, Iterable, Optional


@dataclass
class LLMMessage:
    role: str
    content: str


@dataclass
class LLMResponse:
    content: str
    input_tokens: Optional[int] = None
    output_tokens: Optional[int] = None
    model: str = ""


@dataclass
class StreamChunk:
    text: str
    is_first: bool = False


@dataclass
class StreamResult:
    content: str
    ttft_ms: Optional[float] = None
    input_tokens: Optional[int] = None
    output_tokens: Optional[int] = None
    model: str = ""


class LLMProvider(ABC):
    """Abstract base for multi-provider LLM adapters."""

    @property
    @abstractmethod
    def provider_name(self) -> str:
        ...

    @abstractmethod
    def complete(self, messages: Iterable[LLMMessage], model: str) -> LLMResponse:
        ...

    @abstractmethod
    def stream(
        self, messages: Iterable[LLMMessage], model: str
    ) -> Generator[StreamChunk, None, StreamResult]:
        ...
