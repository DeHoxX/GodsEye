"""Abstract provider contract and shared schemas for VLM scene description."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Literal

from pydantic import BaseModel, Field

AI_DISCLAIMER = "AI-generated description; may be inaccurate."


class DetectorSummary(BaseModel):
    """Structured YOLO+ByteTrack summary passed alongside the newest frame."""

    source_id: str
    frame_id: int
    total_tracks: int
    class_counts: dict[str, int] = Field(default_factory=dict)
    tracks: list[dict[str, Any]] = Field(default_factory=list)


class VLMDescriptionResult(BaseModel):
    """Output produced by any VLMProvider implementation."""

    summary: str
    provider: str
    model: str
    confidence: float | None = None
    tags: list[str] = Field(default_factory=list)
    latency_ms: int = 0
    is_ai_generated: Literal[True] = True
    disclaimer: str = AI_DISCLAIMER


class ProviderHealth(BaseModel):
    """Non-secret readiness status reported on /api/health."""

    provider: str
    model: str
    status: Literal["healthy", "unhealthy"]
    detail: str


class VLMProvider(ABC):
    """Swappable VLM interface supporting Gemini, Claude, and local Qwen2.5-VL."""

    provider_name: str

    @abstractmethod
    async def describe_scene(
        self,
        frame_jpeg: bytes,
        detector_summary: DetectorSummary,
        recent_events: list[dict[str, Any]],
    ) -> VLMDescriptionResult:
        """Describe the current scene grounded in the newest JPEG and detector context."""

    @abstractmethod
    async def health_check(self) -> ProviderHealth:
        """Check whether credentials/endpoint are configured without leaking secrets."""


def build_scene_prompt(
    detector_summary: DetectorSummary,
    recent_events: list[dict[str, Any]],
) -> str:
    """Create a grounded prompt that reduces VLM hallucination."""
    counts = (
        ", ".join(f"{cnt} {cls}" for cls, cnt in sorted(detector_summary.class_counts.items()))
        or "no objects detected"
    )
    events_lines = [
        f"- {ev.get('event_type')}: {ev.get('label')} (conf={ev.get('confidence')})"
        for ev in recent_events[:5]
    ]
    events_block = "\n".join(events_lines) if events_lines else "- none"

    return (
        "You are describing a live fixed-camera monitoring scene for an operations log.\n"
        "Strict rules:\n"
        "1. Describe ONLY what is clearly visible in this image and consistent with the detector counts.\n"
        "2. Do NOT guess identities, names, ages, genders, or off-camera motives.\n"
        "3. If something is unclear or occluded, say it is unclear.\n"
        "4. Respond in 1 to 2 concise plain-English sentences.\n\n"
        f"Detector summary (frame #{detector_summary.frame_id}): {counts}.\n"
        f"Recent tracked events:\n{events_block}\n"
    )
