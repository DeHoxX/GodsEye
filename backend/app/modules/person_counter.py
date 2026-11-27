"""Person Counter detection module."""

from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from app.events.engine import CandidateEvent
from app.modules.base import DetectionModule, ModuleContext


@dataclass
class _CounterState:
    last_count: int = 0
    last_alert_ts: float = 0.0
    above_threshold: bool = False


class PersonCounterModule(DetectionModule):
    """Tracks target-class headcount and emits alerts when reaching ``alert_threshold``."""

    module_id = "person_counter"
    name = "Person Counter"
    description = (
        "Counts detected targets per frame and triggers person_count_threshold "
        "events whenever count meets or exceeds the configured threshold."
    )
    event_types = ["person_count_threshold"]
    default_config = {
        "target_class": "person",
        "alert_threshold": 2,
        "cooldown_sec": 5.0,
        "min_confidence": 0.35,
    }
    config_schema = {
        "type": "object",
        "properties": {
            "target_class": {"type": "string", "title": "Target Class"},
            "alert_threshold": {"type": "integer", "minimum": 1, "maximum": 100, "title": "Alert Threshold"},
            "cooldown_sec": {"type": "number", "minimum": 0.5, "maximum": 300.0, "title": "Cooldown (sec)"},
            "min_confidence": {"type": "number", "minimum": 0.05, "maximum": 0.99, "title": "Min Confidence"},
        },
    }

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._states: dict[str, _CounterState] = {}

    def validate_config(self, raw_config: dict[str, Any] | None) -> dict[str, Any]:
        cfg = super().validate_config(raw_config)
        cfg["target_class"] = str(cfg.get("target_class") or "person").strip().lower()
        cfg["alert_threshold"] = max(1, min(100, int(cfg.get("alert_threshold", 2))))
        cfg["cooldown_sec"] = max(0.5, min(300.0, float(cfg.get("cooldown_sec", 5.0))))
        cfg["min_confidence"] = max(0.05, min(0.99, float(cfg.get("min_confidence", 0.35))))
        return cfg

    def reset_source(self, source_id: str) -> None:
        with self._lock:
            self._states.pop(source_id, None)

    def evaluate(self, ctx: ModuleContext) -> list[CandidateEvent]:
        cfg = ctx.config
        target_class = str(cfg.get("target_class", "person")).lower()
        threshold = int(cfg.get("alert_threshold", 2))
        cooldown = float(cfg.get("cooldown_sec", 5.0))
        min_conf = float(cfg.get("min_confidence", 0.35))

        matching = [
            d
            for d in ctx.detections
            if d.class_name.lower() == target_class and d.confidence >= min_conf
        ]
        count = len(matching)
        top_conf = max((d.confidence for d in matching), default=1.0)
        ts_utc = datetime.fromtimestamp(ctx.wall_time_ms / 1000.0, tz=timezone.utc).isoformat()
        emitted: list[CandidateEvent] = []

        with self._lock:
            state = self._states.setdefault(ctx.source_id, _CounterState())
            should_fire = False
            if count >= threshold:
                if not state.above_threshold:
                    should_fire = True
                elif count != state.last_count and (ctx.timestamp_mono - state.last_alert_ts) >= cooldown:
                    should_fire = True
                state.above_threshold = True
            else:
                state.above_threshold = False

            if should_fire:
                state.last_alert_ts = ctx.timestamp_mono
                emitted.append(
                    CandidateEvent(
                        id=uuid.uuid4().hex,
                        source_id=ctx.source_id,
                        module_id=self.module_id,
                        event_type="person_count_threshold",
                        label=f"{count} {target_class} detected (threshold >= {threshold})",
                        confidence=float(round(top_conf, 4)),
                        track_id=matching[0].track_id if matching else None,
                        object_class=target_class,
                        metadata={"count": count, "threshold": threshold},
                        timestamp_utc=ts_utc,
                        timestamp_ms=ctx.wall_time_ms,
                    )
                )

            state.last_count = count

        return emitted
