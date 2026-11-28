"""Anthropic Claude VLM provider adapter."""

from __future__ import annotations

import base64
import os
import time
from typing import Any

from anthropic import AsyncAnthropic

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


class ClaudeVLMProvider(VLMProvider):
    """Anthropic Claude multimodal adapter implementing VLMProvider."""

    provider_name = "claude"

    def _current_credentials(self) -> tuple[str, str]:
        env_vals = read_backend_env_values()
        api_key = (
            env_vals.get("ANTHROPIC_API_KEY")
            or os.getenv("ANTHROPIC_API_KEY")
            or settings.anthropic_api_key
            or ""
        ).strip()
        model = (
            env_vals.get("GODSEYE_ANTHROPIC_MODEL")
            or os.getenv("GODSEYE_ANTHROPIC_MODEL")
            or settings.anthropic_model
        ).strip()
        return api_key, model

    async def health_check(self) -> ProviderHealth:
        api_key, model = self._current_credentials()
        if not api_key:
            return ProviderHealth(
                provider=self.provider_name,
                model=model,
                status="unhealthy",
                detail="ANTHROPIC_API_KEY is not configured",
            )
        return ProviderHealth(
            provider=self.provider_name,
            model=model,
            status="healthy",
            detail="Anthropic API key configured",
        )

    async def describe_scene(
        self,
        frame_jpeg: bytes,
        detector_summary: DetectorSummary,
        recent_events: list[dict[str, Any]],
    ) -> VLMDescriptionResult:
        api_key, model = self._current_credentials()
        if not api_key:
            raise RuntimeError("ANTHROPIC_API_KEY is not configured")

        compact_jpeg = prepare_vlm_jpeg(frame_jpeg, max_side=768, quality=70)
        prompt = build_scene_prompt(detector_summary, recent_events)
        b64_img = base64.b64encode(compact_jpeg).decode("ascii")
        client = AsyncAnthropic(api_key=api_key)
        t0 = time.perf_counter()
        message = await client.messages.create(
            model=model,
            max_tokens=120,
            messages=[
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "image",
                            "source": {
                                "type": "base64",
                                "media_type": "image/jpeg",
                                "data": b64_img,
                            },
                        },
                        {"type": "text", "text": prompt},
                    ],
                }
            ],
        )
        latency_ms = int(round((time.perf_counter() - t0) * 1000))
        text_parts = [
            getattr(block, "text", "")
            for block in getattr(message, "content", [])
            if getattr(block, "type", "") == "text"
        ]
        summary = " ".join(part.strip() for part in text_parts if part.strip()).strip()
        if not summary:
            summary = "Scene could not be described clearly from the current frame."

        return VLMDescriptionResult(
            summary=summary,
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
            raise RuntimeError("ANTHROPIC_API_KEY is not configured")

        prompt = build_qa_prompt(question, context_items, strict_retry=strict_retry)
        client = AsyncAnthropic(api_key=api_key)
        message = await client.messages.create(
            model=model,
            max_tokens=512,
            messages=[{"role": "user", "content": prompt}],
        )
        text_parts = [
            getattr(block, "text", "")
            for block in getattr(message, "content", [])
            if getattr(block, "type", "") == "text"
        ]
        return parse_qa_json_response(" ".join(text_parts))
