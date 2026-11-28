"""Local Qwen2.5-VL adapter via Ollama / OpenAI-compatible HTTP endpoint."""

from __future__ import annotations

import base64
import os
import time
from typing import Any

import httpx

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


class QwenLocalVLMProvider(VLMProvider):
    """Local Qwen2.5-VL adapter talking to an OpenAI-compatible vision endpoint."""

    provider_name = "qwen_local"

    def _current_config(self) -> tuple[str, str]:
        env_vals = read_backend_env_values()
        base_url = (
            env_vals.get("GODSEYE_QWEN_BASE_URL")
            or os.getenv("GODSEYE_QWEN_BASE_URL")
            or settings.qwen_base_url
        ).rstrip("/")
        model = (
            env_vals.get("GODSEYE_QWEN_MODEL")
            or os.getenv("GODSEYE_QWEN_MODEL")
            or settings.qwen_model
        ).strip()
        return base_url, model

    async def health_check(self) -> ProviderHealth:
        base_url, model = self._current_config()
        try:
            async with httpx.AsyncClient(timeout=2.0) as client:
                resp = await client.get(f"{base_url}/models")
                if resp.status_code < 400:
                    return ProviderHealth(
                        provider=self.provider_name,
                        model=model,
                        status="healthy",
                        detail=f"Local VLM reachable at {base_url}",
                    )
                return ProviderHealth(
                    provider=self.provider_name,
                    model=model,
                    status="unhealthy",
                    detail=f"Local VLM returned HTTP {resp.status_code}",
                )
        except Exception as exc:
            return ProviderHealth(
                provider=self.provider_name,
                model=model,
                status="unhealthy",
                detail=f"Local VLM unreachable: {type(exc).__name__}",
            )

    async def describe_scene(
        self,
        frame_jpeg: bytes,
        detector_summary: DetectorSummary,
        recent_events: list[dict[str, Any]],
    ) -> VLMDescriptionResult:
        base_url, model = self._current_config()
        compact_jpeg = prepare_vlm_jpeg(frame_jpeg, max_side=768, quality=70)
        prompt = build_scene_prompt(detector_summary, recent_events)
        b64_img = base64.b64encode(compact_jpeg).decode("ascii")
        payload = {
            "model": model,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:image/jpeg;base64,{b64_img}"},
                        },
                    ],
                }
            ],
            "max_tokens": 120,
        }

        t0 = time.perf_counter()
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(f"{base_url}/chat/completions", json=payload)
            resp.raise_for_status()
            data = resp.json()
        latency_ms = int(round((time.perf_counter() - t0) * 1000))

        summary = (
            data.get("choices", [{}])[0]
            .get("message", {})
            .get("content", "")
            .strip()
        )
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
        base_url, model = self._current_config()
        prompt = build_qa_prompt(question, context_items, strict_retry=strict_retry)
        payload = {
            "model": model,
            "messages": [{"role": "user", "content": prompt}],
            "max_tokens": 512,
        }
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(f"{base_url}/chat/completions", json=payload)
            resp.raise_for_status()
            data = resp.json()
        raw_text = (
            data.get("choices", [{}])[0]
            .get("message", {})
            .get("content", "")
            .strip()
        )
        return parse_qa_json_response(raw_text)
