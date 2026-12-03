"""Pytest default Gemini fake: prevent accidental real Gemini API calls in tests."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Iterator

import pytest

from app import main as app_main
from app.api import routes_settings
from app.config import settings
from app.vlm.base import (
    AI_DISCLAIMER,
    ChatContextItem,
    DetectorSummary,
    ProviderHealth,
    VLMDescriptionResult,
    VLMProvider,
    VLMQueryResult,
)
from app.vlm.providers import factory as vlm_factory
from app.vlm.providers.gemini import GeminiVLMProvider
from app.vlm.worker import VLMWorker

_ORIG_FACTORY_CREATE = vlm_factory.create_vlm_provider
_ORIG_GEMINI_HEALTH_CHECK = GeminiVLMProvider.health_check
_ORIG_GEMINI_PROBE_HEALTH = GeminiVLMProvider.probe_health
_ORIG_GEMINI_DESCRIBE_SCENE = GeminiVLMProvider.describe_scene
_ORIG_GEMINI_ANSWER_QUERY = GeminiVLMProvider.answer_query
_ORIG_VLM_DESCRIBE_SOURCE_ONCE = VLMWorker._describe_source_once


class FakeGeminiVLMProvider(VLMProvider):
    """Deterministic offline stand-in for GeminiVLMProvider during default test runs."""

    provider_name = "gemini"

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        self._model_name = "gemini-test-fake"

    async def health_check(self) -> ProviderHealth:
        return ProviderHealth(
            provider=self.provider_name,
            model=self._model_name,
            status="healthy",
            detail="Offline test fake ready (Gemini API disabled unless @pytest.mark.live_gemini)",
            key_configured=True,
        )

    async def probe_health(self) -> ProviderHealth:
        return ProviderHealth(
            provider=self.provider_name,
            model=self._model_name,
            status="healthy",
            detail="Offline test fake probe ready",
            key_configured=True,
            last_ok_at=datetime.now(timezone.utc).isoformat(),
        )

    async def describe_scene(
        self,
        frame_jpeg: bytes,
        detector_summary: DetectorSummary,
        recent_events: list[dict[str, Any]],
    ) -> VLMDescriptionResult:
        counts = (
            ", ".join(f"{cnt} {cls}" for cls, cnt in sorted(detector_summary.class_counts.items()))
            or "no tracked objects"
        )
        return VLMDescriptionResult(
            summary=f"Offline test description (#{detector_summary.frame_id}): {counts}.",
            provider=self.provider_name,
            model=self._model_name,
            latency_ms=1,
            disclaimer=AI_DISCLAIMER,
        )

    async def answer_query(
        self,
        question: str,
        context_items: list[ChatContextItem],
        *,
        strict_retry: bool = False,
    ) -> VLMQueryResult:
        if not context_items:
            return VLMQueryResult(answer="No matching evidence found.", cited_ids=[])
        first = context_items[0]
        return VLMQueryResult(
            answer=f"Offline test summary based on {first.type}: {first.text}.",
            cited_ids=[first.id],
        )


def _fake_create_vlm_provider(provider_name: str | None = None) -> VLMProvider:
    selected = (provider_name or settings.vlm_provider or "gemini").strip().lower()
    if selected == "gemini":
        return FakeGeminiVLMProvider()
    return _ORIG_FACTORY_CREATE(provider_name)


async def _guarded_describe_source_once(self: VLMWorker, *args: Any, **kwargs: Any) -> Any:
    """Skip t=0 background VLM description in tests that configure vlm_interval_sec >= 60 to control DB rows."""
    if float(settings.vlm_interval_sec) >= 60.0:
        return None
    return await _ORIG_VLM_DESCRIBE_SOURCE_ONCE(self, *args, **kwargs)


def _apply_fake_gemini() -> None:
    vlm_factory.create_vlm_provider = _fake_create_vlm_provider
    app_main.create_vlm_provider = _fake_create_vlm_provider
    routes_settings.create_vlm_provider = _fake_create_vlm_provider
    GeminiVLMProvider.health_check = FakeGeminiVLMProvider.health_check  # type: ignore[method-assign]
    GeminiVLMProvider.probe_health = FakeGeminiVLMProvider.probe_health  # type: ignore[method-assign]
    GeminiVLMProvider.describe_scene = FakeGeminiVLMProvider.describe_scene  # type: ignore[method-assign]
    GeminiVLMProvider.answer_query = FakeGeminiVLMProvider.answer_query  # type: ignore[method-assign]
    VLMWorker._describe_source_once = _guarded_describe_source_once  # type: ignore[method-assign]


def _restore_real_gemini() -> None:
    vlm_factory.create_vlm_provider = _ORIG_FACTORY_CREATE
    app_main.create_vlm_provider = _ORIG_FACTORY_CREATE
    routes_settings.create_vlm_provider = _ORIG_FACTORY_CREATE
    GeminiVLMProvider.health_check = _ORIG_GEMINI_HEALTH_CHECK  # type: ignore[method-assign]
    GeminiVLMProvider.probe_health = _ORIG_GEMINI_PROBE_HEALTH  # type: ignore[method-assign]
    GeminiVLMProvider.describe_scene = _ORIG_GEMINI_DESCRIBE_SCENE  # type: ignore[method-assign]
    GeminiVLMProvider.answer_query = _ORIG_GEMINI_ANSWER_QUERY  # type: ignore[method-assign]
    VLMWorker._describe_source_once = _ORIG_VLM_DESCRIBE_SOURCE_ONCE  # type: ignore[method-assign]


@pytest.fixture(scope="session", autouse=True)
def _default_offline_gemini_session() -> Iterator[None]:
    """Ensure session/module-scoped fixtures also use FakeGeminiVLMProvider by default."""
    _apply_fake_gemini()
    try:
        yield
    finally:
        _restore_real_gemini()


@pytest.fixture(autouse=True)
def _gemini_fake_or_live_marker(request: pytest.FixtureRequest) -> Iterator[None]:
    """Use FakeGeminiVLMProvider by default; allow real Gemini only with @pytest.mark.live_gemini."""
    if "live_gemini" in request.keywords:
        _restore_real_gemini()
        try:
            yield
        finally:
            _apply_fake_gemini()
    else:
        _apply_fake_gemini()
        yield
