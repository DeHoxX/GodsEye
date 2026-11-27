"""Google Gemini VLM provider adapter using google-genai."""

from __future__ import annotations

import os
import time
from typing import Any

from google import genai
from google.genai import types

from app.config import read_backend_env_values, settings
from app.vlm.base import (
    AI_DISCLAIMER,
    DetectorSummary,
    ProviderHealth,
    VLMDescriptionResult,
    VLMProvider,
    build_scene_prompt,
)

DEFAULT_FALLBACK_GEMINI_MODEL = "gemini-2.5-flash"


class GeminiVLMProvider(VLMProvider):
    """Config-driven Gemini multimodal adapter reading key and model from backend/.env."""

    provider_name = "gemini"

    def _current_credentials(self) -> tuple[str, str]:
        env_vals = read_backend_env_values()
        api_key = (
            env_vals.get("GEMINI_API_KEY")
            or os.getenv("GEMINI_API_KEY")
            or settings.gemini_api_key
            or ""
        ).strip()
        model = (
            env_vals.get("GEMINI_MODEL")
            or os.getenv("GEMINI_MODEL")
            or settings.gemini_model
            or DEFAULT_FALLBACK_GEMINI_MODEL
        ).strip()
        return api_key, model

    async def health_check(self) -> ProviderHealth:
        api_key, model = self._current_credentials()
        if not api_key:
            return ProviderHealth(
                provider=self.provider_name,
                model=model or "(unset)",
                status="unhealthy",
                detail="GEMINI_API_KEY is empty or missing in backend/.env",
            )
        return ProviderHealth(
            provider=self.provider_name,
            model=model,
            status="healthy",
            detail="Gemini API key configured",
        )

    async def describe_scene(
        self,
        frame_jpeg: bytes,
        detector_summary: DetectorSummary,
        recent_events: list[dict[str, Any]],
    ) -> VLMDescriptionResult:
        api_key, model = self._current_credentials()
        if not api_key:
            raise RuntimeError("GEMINI_API_KEY is not configured")

        prompt = build_scene_prompt(detector_summary, recent_events)
        t0 = time.perf_counter()
        client = genai.Client(api_key=api_key)
        response = await client.aio.models.generate_content(
            model=model,
            contents=[
                types.Part.from_bytes(data=frame_jpeg, mime_type="image/jpeg"),
                prompt,
            ],
        )
        latency_ms = int(round((time.perf_counter() - t0) * 1000))
        text = (getattr(response, "text", None) or "").strip()
        if not text:
            text = "Scene could not be described clearly from the current frame."

        return VLMDescriptionResult(
            summary=text,
            provider=self.provider_name,
            model=model,
            confidence=None,
            tags=list(detector_summary.class_counts.keys()),
            latency_ms=latency_ms,
            is_ai_generated=True,
            disclaimer=AI_DISCLAIMER,
        )
