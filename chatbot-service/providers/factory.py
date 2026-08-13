"""Factory for runtime LLM provider selection."""

from __future__ import annotations

from config import Config
from providers.anthropic_provider import AnthropicProvider
from providers.base import LLMProvider
from providers.gemini_provider import GeminiProvider
from providers.openai_provider import OpenAIProvider

DEFAULT_MODELS = {
    "openai": "gpt-4o-mini",
    "anthropic": "claude-3-5-haiku-20241022",
    "gemini": "gemini-1.5-flash",
}


def get_provider(config: Config) -> LLMProvider:
    provider = config.llm_provider
    if provider == "openai":
        if not config.openai_api_key:
            raise ValueError("OPENAI_API_KEY is required when LLM_PROVIDER=openai")
        return OpenAIProvider(config.openai_api_key)
    if provider == "anthropic":
        if not config.anthropic_api_key:
            raise ValueError("ANTHROPIC_API_KEY is required when LLM_PROVIDER=anthropic")
        return AnthropicProvider(config.anthropic_api_key)
    if provider == "gemini":
        if not config.gemini_api_key:
            raise ValueError("GEMINI_API_KEY is required when LLM_PROVIDER=gemini")
        return GeminiProvider(config.gemini_api_key)
    raise ValueError(f"Unsupported LLM provider: {provider}")


def get_default_model(provider_name: str) -> str:
    return DEFAULT_MODELS.get(provider_name, "gpt-4o-mini")
