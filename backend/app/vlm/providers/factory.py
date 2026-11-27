"""Factory to resolve the configured VLMProvider."""

from __future__ import annotations

from app.config import settings
from app.vlm.base import VLMProvider
from app.vlm.providers.claude import ClaudeVLMProvider
from app.vlm.providers.gemini import GeminiVLMProvider
from app.vlm.providers.qwen_local import QwenLocalVLMProvider


def create_vlm_provider(provider_name: str | None = None) -> VLMProvider:
    """Instantiate a VLMProvider by config name (gemini, claude, or qwen_local)."""
    selected = (provider_name or settings.vlm_provider or "gemini").strip().lower()
    if selected == "gemini":
        return GeminiVLMProvider()
    if selected == "claude":
        return ClaudeVLMProvider()
    if selected in {"qwen", "qwen_local", "qwen2.5-vl", "ollama"}:
        return QwenLocalVLMProvider()
    raise ValueError(f"Unsupported VLM provider: {selected!r}")
