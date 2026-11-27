"""Pydantic domain and database response schemas for Milestones B and C."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class EventRecord(BaseModel):
    """Persisted rule-based or module event."""

    id: str
    source_id: str
    module_id: str
    event_type: str
    label: str
    confidence: float = Field(ge=0.0, le=1.0)
    track_id: int | None = None
    object_class: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    evidence_path: str | None = None
    evidence_url: str | None = None
    evidence_kind: Literal["frame", "clip", "none"] = "frame"
    is_ai_generated: bool = False
    timestamp_utc: str
    timestamp_ms: int


class DescriptionRecord(BaseModel):
    """Persisted VLM scene description with mandatory AI-generated disclaimer."""

    id: str
    source_id: str
    summary: str
    provider: str
    model: str
    confidence: float | None = None
    detector_context: dict[str, Any] = Field(default_factory=dict)
    thumbnail_path: str | None = None
    thumbnail_url: str | None = None
    is_ai_generated: Literal[True] = True
    disclaimer: str = "AI-generated description; may be inaccurate."
    latency_ms: int = 0
    timestamp_utc: str
    timestamp_ms: int


class FeedMessage(BaseModel):
    """Envelope emitted over WS /ws/feed."""

    kind: Literal["event", "description", "source_status"]
    payload: dict[str, Any]
