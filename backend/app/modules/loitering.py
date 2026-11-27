"""Loitering detection module based on per-track continuous dwell time."""

from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from app.events.engine import CandidateEvent
from app.modules.base import DetectionModule, ModuleContext


@dataclass
class _DwellTrack:
    first_seen_mono: float
    last_seen_mono: float
    alerted: bool = False


class LoiteringModule(DetectionModule):
    """Flags tracks remaining visible for at least ``threshold_seconds``."""

    module_id = "loitering"
    name = "Loitering Detector"
    description = (
        "Monitors dwell duration per ByteTrack ID and emits loitering_detected "
        "once a tracked object stays longer than threshold_seconds."
    )
    event_types = ["loitering_detected"]
    default_config = {
        "target_class": "person",
        "threshold_seconds": 5.0,
        "min_confidence": 0.35,
    }
    config_schema = {
        "type": "object",
        "properties": {
            "target_class": {"type": "string", "title": "Target Class (or * for any)"},
            "threshold_seconds": {"type": "number", "minimum": 1.0, "maximum": 600.0, "title": "Dwell Threshold (sec)"},
            "min_confidence": {"type": "number", "minimum": 0.05, "maximum": 0.99, "title": "Min Confidence"},
        },
    }

    def __init__(self, grace_seconds: float = 1.5) -> None:
        self._grace_seconds = grace_seconds
        self._lock = threading.Lock()
        self._tracks_by_source: dict[str, dict[int, _DwellTrack]] = {}

    def validate_config(self, raw_config: dict[str, Any] | None) -> dict[str, Any]:
        cfg = super().validate_config(raw_config)
        cfg["target_class"] = str(cfg.get("target_class") or "person").strip().lower()
        cfg["threshold_seconds"] = max(1.0, min(600.0, float(cfg.get("threshold_seconds", 5.0))))
        cfg["min_confidence"] = max(0.05, min(0.99, float(cfg.get("min_confidence", 0.35))))
        return cfg

    def reset_source(self, source_id: str) -> None:
        with self._lock:
            self._tracks_by_source.pop(source_id, None)

    def evaluate(self, ctx: ModuleContext) -> list[CandidateEvent]:
        cfg = ctx.config
        target_class = str(cfg.get("target_class", "person")).lower()
        threshold_sec = float(cfg.get("threshold_seconds", 5.0))
        min_conf = float(cfg.get("min_confidence", 0.35))

        ts_utc = datetime.fromtimestamp(ctx.wall_time_ms / 1000.0, tz=timezone.utc).isoformat()
        emitted: list[CandidateEvent] = []
        seen_ids: set[int] = set()

        with self._lock:
            tracks = self._tracks_by_source.setdefault(ctx.source_id, {})

            for det in ctx.detections:
                if det.confidence < min_conf:
                    continue
                if target_class != "*" and det.class_name.lower() != target_class:
                    continue

                seen_ids.add(det.track_id)
                entry = tracks.get(det.track_id)
                if entry is None:
                    tracks[det.track_id] = _DwellTrack(
                        first_seen_mono=ctx.timestamp_mono,
                        last_seen_mono=ctx.timestamp_mono,
                    )
                    continue

                entry.last_seen_mono = ctx.timestamp_mono
                dwell = ctx.timestamp_mono - entry.first_seen_mono
                if not entry.alerted and dwell >= threshold_sec:
                    entry.alerted = True
                    emitted.append(
                        CandidateEvent(
                            id=uuid.uuid4().hex,
                            source_id=ctx.source_id,
                            module_id=self.module_id,
                            event_type="loitering_detected",
                            label=(
                                f"{det.class_name} #{det.track_id} loitering for "
                                f"{dwell:.1f}s (limit {threshold_sec:.1f}s)"
                            ),
                            confidence=float(round(det.confidence, 4)),
                            track_id=det.track_id,
                            object_class=det.class_name,
                            metadata={
                                "dwell_seconds": round(dwell, 2),
                                "threshold_seconds": threshold_sec,
                            },
                            timestamp_utc=ts_utc,
                            timestamp_ms=ctx.wall_time_ms,
                        )
                    )

            stale = [
                tid
                for tid, st in tracks.items()
                if tid not in seen_ids and (ctx.timestamp_mono - st.last_seen_mono) > self._grace_seconds
            ]
            for tid in stale:
                tracks.pop(tid, None)

        return emitted
