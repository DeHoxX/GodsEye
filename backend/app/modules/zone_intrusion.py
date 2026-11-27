"""Normalized polygon ROI Zone Intrusion detection module."""

from __future__ import annotations

import threading
import uuid
from datetime import datetime, timezone
from typing import Any

from app.events.engine import CandidateEvent
from app.modules.base import DetectionModule, ModuleContext


def point_in_polygon(px: float, py: float, polygon: list[list[float]]) -> bool:
    """Ray-casting point-in-polygon check for normalized 0..1 coordinates."""
    if len(polygon) < 3:
        return False
    inside = False
    n = len(polygon)
    j = n - 1
    for i in range(n):
        xi, yi = polygon[i][0], polygon[i][1]
        xj, yj = polygon[j][0], polygon[j][1]
        intersects = ((yi > py) != (yj > py)) and (
            px < (xj - xi) * (py - yi) / ((yj - yi) + 1e-12) + xi
        )
        if intersects:
            inside = not inside
        j = i
    return inside


class ZoneIntrusionModule(DetectionModule):
    """Detects tracked objects entering a per-source normalized polygon ROI."""

    module_id = "zone_intrusion"
    name = "Zone Intrusion ROI"
    description = (
        "Checks track centroids against a normalized (0..1) polygon region of interest "
        "and emits zone_intrusion alerts on boundary entry."
    )
    event_types = ["zone_intrusion"]
    default_config = {
        "target_class": "person",
        "min_confidence": 0.35,
        "cooldown_sec": 4.0,
        "polygon": [
            [0.2, 0.2],
            [0.8, 0.2],
            [0.8, 0.8],
            [0.2, 0.8],
        ],
    }
    config_schema = {
        "type": "object",
        "properties": {
            "target_class": {"type": "string", "title": "Target Class (or * for any)"},
            "min_confidence": {"type": "number", "minimum": 0.05, "maximum": 0.99, "title": "Min Confidence"},
            "cooldown_sec": {"type": "number", "minimum": 0.5, "maximum": 300.0, "title": "Re-alert Cooldown (sec)"},
            "polygon": {
                "type": "array",
                "title": "Normalized ROI Polygon [[x, y], ...] in 0..1",
            },
        },
    }

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._inside_tracks: dict[str, dict[int, float]] = {}

    def validate_config(self, raw_config: dict[str, Any] | None) -> dict[str, Any]:
        cfg = super().validate_config(raw_config)
        cfg["target_class"] = str(cfg.get("target_class") or "person").strip().lower()
        cfg["min_confidence"] = max(0.05, min(0.99, float(cfg.get("min_confidence", 0.35))))
        cfg["cooldown_sec"] = max(0.5, min(300.0, float(cfg.get("cooldown_sec", 4.0))))

        raw_poly = cfg.get("polygon")
        if not isinstance(raw_poly, list) or len(raw_poly) < 3:
            raise ValueError("polygon must contain at least 3 [x, y] coordinate pairs")

        clean_poly: list[list[float]] = []
        for pt in raw_poly:
            if not isinstance(pt, (list, tuple)) or len(pt) != 2:
                raise ValueError("Each polygon point must be a [x, y] pair")
            x = float(pt[0])
            y = float(pt[1])
            if not (0.0 <= x <= 1.0 and 0.0 <= y <= 1.0):
                raise ValueError("Polygon coordinates must be normalized between 0.0 and 1.0")
            clean_poly.append([round(x, 4), round(y, 4)])

        cfg["polygon"] = clean_poly
        return cfg

    def reset_source(self, source_id: str) -> None:
        with self._lock:
            self._inside_tracks.pop(source_id, None)

    def evaluate(self, ctx: ModuleContext) -> list[CandidateEvent]:
        if ctx.width <= 0 or ctx.height <= 0:
            return []

        cfg = ctx.config
        target_class = str(cfg.get("target_class", "person")).lower()
        min_conf = float(cfg.get("min_confidence", 0.35))
        cooldown = float(cfg.get("cooldown_sec", 4.0))
        polygon = cfg.get("polygon") or self.default_config["polygon"]

        ts_utc = datetime.fromtimestamp(ctx.wall_time_ms / 1000.0, tz=timezone.utc).isoformat()
        emitted: list[CandidateEvent] = []
        currently_inside: set[int] = set()

        with self._lock:
            track_cooldowns = self._inside_tracks.setdefault(ctx.source_id, {})

            for det in ctx.detections:
                if det.confidence < min_conf:
                    continue
                if target_class != "*" and det.class_name.lower() != target_class:
                    continue

                x1, y1, x2, y2 = det.bbox_xyxy
                # Use bottom-center footpoint / centroid for floor-plane ROI accuracy
                nx = ((x1 + x2) * 0.5) / float(ctx.width)
                ny = ((y1 + y2) * 0.5) / float(ctx.height)

                if point_in_polygon(nx, ny, polygon):
                    currently_inside.add(det.track_id)
                    last_alert = track_cooldowns.get(det.track_id)
                    if last_alert is None or (ctx.timestamp_mono - last_alert) >= cooldown:
                        track_cooldowns[det.track_id] = ctx.timestamp_mono
                        emitted.append(
                            CandidateEvent(
                                id=uuid.uuid4().hex,
                                source_id=ctx.source_id,
                                module_id=self.module_id,
                                event_type="zone_intrusion",
                                label=f"{det.class_name} #{det.track_id} entered ROI zone",
                                confidence=float(round(det.confidence, 4)),
                                track_id=det.track_id,
                                object_class=det.class_name,
                                metadata={
                                    "normalized_center": [round(nx, 4), round(ny, 4)],
                                    "polygon": polygon,
                                },
                                timestamp_utc=ts_utc,
                                timestamp_ms=ctx.wall_time_ms,
                            )
                        )

            # Clear tracks that exited so re-entry can trigger cleanly
            exited = [tid for tid in track_cooldowns if tid not in currently_inside]
            for tid in exited:
                track_cooldowns.pop(tid, None)

        return emitted
