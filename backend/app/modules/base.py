"""Base contracts for pluggable per-source detection modules."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any

from app.capture.base import TrackDetection
from app.events.engine import CandidateEvent


@dataclass(slots=True)
class ModuleContext:
    """Snapshot passed to each enabled DetectionModule on every detected frame."""

    source_id: str
    frame_id: int
    wall_time_ms: int
    timestamp_mono: float
    width: int
    height: int
    detections: list[TrackDetection]
    config: dict[str, Any]


class DetectionModule(ABC):
    """Abstract base class for pluggable analytics modules."""

    module_id: str = ""
    name: str = ""
    description: str = ""
    event_types: list[str] = []
    config_schema: dict[str, Any] = {}
    default_config: dict[str, Any] = {}

    def validate_config(self, raw_config: dict[str, Any] | None) -> dict[str, Any]:
        """Merge user overrides onto ``default_config`` and validate constraints."""
        merged = dict(self.default_config)
        if raw_config:
            merged.update(raw_config)
        return merged

    @abstractmethod
    def evaluate(self, ctx: ModuleContext) -> list[CandidateEvent]:
        """Evaluate ``ctx`` for ``ctx.source_id`` and return triggered events."""

    def reset_source(self, source_id: str) -> None:
        """Clear any per-source state when a source stops, restarts, or changes config."""
        return None
