"""Abstract provider contract, frame compression, and shared schemas for VLM."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Literal

import cv2
import numpy as np
from pydantic import BaseModel, Field

AI_DISCLAIMER = "AI-generated description; may be inaccurate."


def prepare_vlm_jpeg(
    frame_jpeg: bytes,
    *,
    max_side: int = 768,
    quality: int = 70,
) -> bytes:
    """Downscale image so longest side <= ``max_side`` px and re-encode at JPEG ``quality``."""
    if not frame_jpeg:
        return frame_jpeg
    arr = np.frombuffer(frame_jpeg, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        return frame_jpeg

    h, w = img.shape[:2]
    longest = max(h, w)
    if longest > max_side and longest > 0:
        scale = max_side / float(longest)
        new_w = max(1, int(round(w * scale)))
        new_h = max(1, int(round(h * scale)))
        img = cv2.resize(img, (new_w, new_h), interpolation=cv2.INTER_AREA)

    ok, encoded = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), int(quality)])
    if not ok:
        return frame_jpeg
    return encoded.tobytes()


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
    """Create a concise, strictly grounded prompt for low-latency scene narration."""
    counts = (
        ", ".join(f"{cnt} {cls}" for cls, cnt in sorted(detector_summary.class_counts.items()))
        or "none"
    )
    events_lines = [
        f"{ev.get('event_type')}: {ev.get('label')}"
        for ev in recent_events[:3]
    ]
    events_block = "; ".join(events_lines) if events_lines else "none"

    return (
        "Fixed-camera security log. Describe ONLY visible facts consistent with counts in 1-2 short "
        "plain sentences. Never guess identity, age, gender, or motives; state if unclear.\n"
        f"Detections (#{detector_summary.frame_id}): {counts}. Recent: {events_block}."
    )
