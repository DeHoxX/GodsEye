"""Google Gemini VLM provider adapter using google-genai with low-latency config."""

from __future__ import annotations

import os
import time
from typing import Any

from google import genai
from google.genai import errors as genai_errors
from google.genai import types

from app.config import read_backend_env_values, settings
from app.vlm.base import (
    AI_DISCLAIMER,
    ChatContextItem,
    DetectorSummary,
    ProviderHealth,
    VLMDescriptionResult,
    VLMProvider,
    VLMQueryResult,
    build_qa_prompt,
    build_scene_prompt,
    parse_qa_json_response,
    prepare_vlm_jpeg,
)

DEFAULT_FALLBACK_GEMINI_MODEL = "gemini-3.5-flash-lite"


class GeminiVLMProvider(VLMProvider):
    """Config-driven Gemini multimodal adapter reading key and model from backend/.env."""

    provider_name = "gemini"

    def __init__(self) -> None:
        self._cached_key: str = ""
        self._cached_client: genai.Client | None = None

    def _get_client(self, api_key: str) -> genai.Client:
        if self._cached_client is None or self._cached_key != api_key:
            self._cached_client = genai.Client(api_key=api_key)
            self._cached_key = api_key
        return self._cached_client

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
                key_configured=False,
            )
        return ProviderHealth(
            provider=self.provider_name,
            model=model,
            status="healthy",
            detail="Gemini API key configured",
            key_configured=True,
        )

    async def probe_health(self) -> ProviderHealth:
        api_key, model = self._current_credentials()
        if not api_key:
            return ProviderHealth(
                provider=self.provider_name,
                model=model or "(unset)",
                status="unhealthy",
                detail="GEMINI_API_KEY is empty or missing in backend/.env",
                key_configured=False,
                last_error="GEMINI_API_KEY is empty or missing",
            )
        client = self._get_client(api_key)
        cfg = types.GenerateContentConfig(
            max_output_tokens=1,
            temperature=0.0,
            thinking_config=types.ThinkingConfig(thinking_level=types.ThinkingLevel.MINIMAL),
        )
        try:
            try:
                await client.aio.models.generate_content(
                    model=model,
                    contents="ping",
                    config=cfg,
                )
            except genai_errors.ClientError as exc:
                if "thinking" in str(exc).lower():
                    await client.aio.models.generate_content(
                        model=model,
                        contents="ping",
                        config=types.GenerateContentConfig(max_output_tokens=1, temperature=0.0),
                    )
                else:
                    raise
            return ProviderHealth(
                provider=self.provider_name,
                model=model,
                status="healthy",
                detail="Gemini background 1-token probe succeeded",
                key_configured=True,
            )
        except Exception as exc:
            err = f"{type(exc).__name__}: {exc}"
            return ProviderHealth(
                provider=self.provider_name,
                model=model,
                status="unhealthy",
                detail=f"Gemini probe failed: {err}",
                key_configured=True,
                last_error=err,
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

        compact_jpeg = prepare_vlm_jpeg(frame_jpeg, max_side=768, quality=70)
        prompt = build_scene_prompt(detector_summary, recent_events)
        client = self._get_client(api_key)

        contents = [
            types.Part.from_bytes(data=compact_jpeg, mime_type="image/jpeg"),
            prompt,
        ]
        cfg = types.GenerateContentConfig(
            max_output_tokens=120,
            temperature=0.2,
            media_resolution=types.MediaResolution.MEDIA_RESOLUTION_LOW,
            thinking_config=types.ThinkingConfig(thinking_level=types.ThinkingLevel.MINIMAL),
        )

        # Time strictly the Gemini API network call (excludes image prep and worker sleep).
        t0 = time.perf_counter()
        try:
            response = await client.aio.models.generate_content(
                model=model,
                contents=contents,
                config=cfg,
            )
        except genai_errors.ClientError as exc:
            if "Thinking level" in str(exc) or "thinking" in str(exc).lower() or "media_resolution" in str(exc).lower():
                fallback_cfg = types.GenerateContentConfig(max_output_tokens=120, temperature=0.2)
                t0 = time.perf_counter()
                response = await client.aio.models.generate_content(
                    model=model,
                    contents=contents,
                    config=fallback_cfg,
                )
            else:
                raise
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

    async def answer_query(
        self,
        question: str,
        context_items: list[ChatContextItem],
        *,
        strict_retry: bool = False,
    ) -> VLMQueryResult:
        api_key, model = self._current_credentials()
        if not api_key:
            raise RuntimeError("GEMINI_API_KEY is not configured")

        prompt = build_qa_prompt(question, context_items, strict_retry=strict_retry)
        client = self._get_client(api_key)
        cfg = types.GenerateContentConfig(
            max_output_tokens=512,
            temperature=0.1,
            response_mime_type="application/json",
            thinking_config=types.ThinkingConfig(thinking_level=types.ThinkingLevel.MINIMAL),
        )
        try:
            response = await client.aio.models.generate_content(
                model=model,
                contents=prompt,
                config=cfg,
            )
        except genai_errors.ClientError as exc:
            if "Thinking level" in str(exc) or "thinking" in str(exc).lower():
                fallback_cfg = types.GenerateContentConfig(
                    max_output_tokens=512,
                    temperature=0.1,
                    response_mime_type="application/json",
                )
                response = await client.aio.models.generate_content(
                    model=model,
                    contents=prompt,
                    config=fallback_cfg,
                )
            else:
                raise

        return parse_qa_json_response(getattr(response, "text", None) or "")
