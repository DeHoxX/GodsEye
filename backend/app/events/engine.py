"""Deterministic rule-based event engine driven by ByteTrack detections."""

from __future__ import annotations

import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from app.capture.base import FramePacket, TrackDetection
from app.config import settings


def _bbox_iou(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> float:
    ax1, ay1, ax2, ay2 = a
    bx1, by1, bx2, by2 = b
    ix1 = max(ax1, bx1)
    iy1 = max(ay1, by1)
    ix2 = min(ax2, bx2)
    iy2 = min(ay2, by2)
    iw = max(0, ix2 - ix1)
    ih = max(0, iy2 - iy1)
    inter = iw * ih
    if inter <= 0:
        return 0.0
    area_a = max(0, ax2 - ax1) * max(0, ay2 - ay1)
    area_b = max(0, bx2 - bx1) * max(0, by2 - by1)
    union = area_a + area_b - inter
    return float(inter) / float(union) if union > 0 else 0.0


@dataclass
class TrackStateEntry:
    track_id: int
    class_name: str
    last_conf: float
    best_conf: float
    last_bbox: tuple[int, int, int, int]
    first_seen_ts: float
    last_seen_ts: float
    hits: int = 1
    consecutive_hits: int = 1
    entered_emitted: bool = False
    stationary_anchor_bbox: tuple[int, int, int, int] = (0, 0, 0, 0)
    stationary_since_ts: float = 0.0
    stationary_emitted: bool = False


@dataclass
class SourceTrackerHistory:
    tracks: dict[int, TrackStateEntry] = field(default_factory=dict)
    last_person_count: int = 0
    last_total_count: int = 0


@dataclass(slots=True)
class CandidateEvent:
    """Unsaved event emitted by EventEngine before persistence & thumbnail saving."""

    id: str
    source_id: str
    module_id: str
    event_type: str
    label: str
    confidence: float
    track_id: int | None
    object_class: str | None
    metadata: dict[str, Any]
    timestamp_utc: str
    timestamp_ms: int
    frame_bgr: Any = None


class EventEngine:
    """Generates entered, left, count_changed, and object_stationary events from tracks."""

    def __init__(
        self,
        *,
        confirm_hits: int = 3,
        disappear_grace_sec: float = 3.0,
        reassociate_iou_threshold: float = 0.5,
        stationary_seconds: float | None = None,
        stationary_iou_threshold: float | None = None,
    ) -> None:
        self.confirm_hits = confirm_hits
        self.disappear_grace_sec = disappear_grace_sec
        self.reassociate_iou_threshold = reassociate_iou_threshold
        self.stationary_seconds = (
            stationary_seconds if stationary_seconds is not None else settings.stationary_seconds
        )
        self.stationary_iou_threshold = (
            stationary_iou_threshold
            if stationary_iou_threshold is not None
            else settings.stationary_iou_threshold
        )
        self._lock = threading.Lock()
        self._sources: dict[str, SourceTrackerHistory] = {}

    def reset_source(self, source_id: str) -> None:
        """Clear track history when a source restarts or is removed."""
        with self._lock:
            self._sources.pop(source_id, None)

    def process_detections(
        self,
        packet: FramePacket,
        detections: list[TrackDetection],
        *,
        now_mono: float | None = None,
    ) -> list[CandidateEvent]:
        """Evaluate track transitions and return newly triggered events."""
        now_ts = now_mono if now_mono is not None else packet.timestamp_mono
        wall_ms = packet.wall_time_ms or int(time.time() * 1000)
        ts_utc = datetime.fromtimestamp(wall_ms / 1000.0, tz=timezone.utc).isoformat()
        emitted: list[CandidateEvent] = []

        with self._lock:
            history = self._sources.setdefault(packet.source_id, SourceTrackerHistory())
            seen_ids: set[int] = set()

            for det in detections:
                seen_ids.add(det.track_id)
                entry = history.tracks.get(det.track_id)
                if entry is None:
                    entry = TrackStateEntry(
                        track_id=det.track_id,
                        class_name=det.class_name,
                        last_conf=det.confidence,
                        best_conf=det.confidence,
                        last_bbox=det.bbox_xyxy,
                        first_seen_ts=now_ts,
                        last_seen_ts=now_ts,
                        hits=1,
                        consecutive_hits=1,
                        stationary_anchor_bbox=det.bbox_xyxy,
                        stationary_since_ts=now_ts,
                    )
                    history.tracks[det.track_id] = entry
                else:
                    entry.hits += 1
                    entry.consecutive_hits += 1
                    if det.confidence >= entry.best_conf or (
                        entry.class_name != "person"
                        and det.class_name == "person"
                        and det.confidence >= 0.45
                    ):
                        entry.class_name = det.class_name
                        entry.best_conf = det.confidence
                    entry.last_conf = det.confidence
                    entry.last_bbox = det.bbox_xyxy
                    entry.last_seen_ts = now_ts

                if not entry.entered_emitted and entry.consecutive_hits >= self.confirm_hits:
                    reassoc_id: int | None = None
                    reassoc_best_iou = 0.0
                    for other_id, other in history.tracks.items():
                        if (
                            other_id == entry.track_id
                            or other_id in seen_ids
                            or not other.entered_emitted
                            or other.class_name != entry.class_name
                            or (now_ts - other.last_seen_ts) >= self.disappear_grace_sec
                        ):
                            continue
                        overlap = _bbox_iou(other.last_bbox, entry.last_bbox)
                        if overlap >= self.reassociate_iou_threshold and overlap > reassoc_best_iou:
                            reassoc_best_iou = overlap
                            reassoc_id = other_id

                    entry.entered_emitted = True
                    if reassoc_id is not None:
                        prev_entry = history.tracks.pop(reassoc_id)
                        entry.first_seen_ts = prev_entry.first_seen_ts
                        if _bbox_iou(prev_entry.stationary_anchor_bbox, entry.last_bbox) >= self.stationary_iou_threshold:
                            entry.stationary_anchor_bbox = prev_entry.stationary_anchor_bbox
                            entry.stationary_since_ts = prev_entry.stationary_since_ts
                            entry.stationary_emitted = prev_entry.stationary_emitted
                    else:
                        emitted.append(
                            CandidateEvent(
                                id=str(uuid.uuid4()),
                                source_id=packet.source_id,
                                module_id="core.event_engine",
                                event_type="entered",
                                label=f"{entry.class_name} #{entry.track_id} entered scene",
                                confidence=round(float(entry.last_conf), 4),
                                track_id=entry.track_id,
                                object_class=entry.class_name,
                                metadata={"frame_id": packet.frame_id, "bbox": list(entry.last_bbox)},
                                timestamp_utc=ts_utc,
                                timestamp_ms=wall_ms,
                                frame_bgr=packet.bgr,
                            )
                        )

                # Stationary object/person check
                iou = _bbox_iou(entry.stationary_anchor_bbox, det.bbox_xyxy)
                if iou >= self.stationary_iou_threshold:
                    elapsed = now_ts - entry.stationary_since_ts
                    if (
                        entry.entered_emitted
                        and not entry.stationary_emitted
                        and elapsed >= self.stationary_seconds
                    ):
                        entry.stationary_emitted = True
                        emitted.append(
                            CandidateEvent(
                                id=str(uuid.uuid4()),
                                source_id=packet.source_id,
                                module_id="core.event_engine",
                                event_type="object_stationary",
                                label=(
                                    f"{entry.class_name} #{entry.track_id} stationary "
                                    f"for {elapsed:.1f}s"
                                ),
                                confidence=round(float(entry.last_conf), 4),
                                track_id=entry.track_id,
                                object_class=entry.class_name,
                                metadata={
                                    "stationary_seconds": round(elapsed, 2),
                                    "frame_id": packet.frame_id,
                                    "bbox": list(entry.last_bbox),
                                },
                                timestamp_utc=ts_utc,
                                timestamp_ms=wall_ms,
                                frame_bgr=packet.bgr,
                            )
                        )
                else:
                    entry.stationary_anchor_bbox = det.bbox_xyxy
                    entry.stationary_since_ts = now_ts
                    entry.stationary_emitted = False

            # Check for tracks that have disappeared beyond grace window
            expired_ids: list[int] = []
            for tid, entry in history.tracks.items():
                if tid in seen_ids:
                    continue
                entry.consecutive_hits = 0
                if (now_ts - entry.last_seen_ts) >= self.disappear_grace_sec:
                    expired_ids.append(tid)
                    if entry.entered_emitted:
                        emitted.append(
                            CandidateEvent(
                                id=str(uuid.uuid4()),
                                source_id=packet.source_id,
                                module_id="core.event_engine",
                                event_type="left",
                                label=f"{entry.class_name} #{entry.track_id} left scene",
                                confidence=round(float(entry.last_conf), 4),
                                track_id=entry.track_id,
                                object_class=entry.class_name,
                                metadata={
                                    "duration_seconds": round(
                                        entry.last_seen_ts - entry.first_seen_ts, 2
                                    ),
                                    "frame_id": packet.frame_id,
                                },
                                timestamp_utc=ts_utc,
                                timestamp_ms=wall_ms,
                                frame_bgr=packet.bgr,
                            )
                        )

            for tid in expired_ids:
                history.tracks.pop(tid, None)

            confirmed_tracks = [t for t in history.tracks.values() if t.entered_emitted]
            curr_total = len(confirmed_tracks)
            curr_persons = sum(1 for t in confirmed_tracks if t.class_name == "person")

            if curr_persons != history.last_person_count or curr_total != history.last_total_count:
                prev_persons = history.last_person_count
                prev_total = history.last_total_count
                history.last_person_count = curr_persons
                history.last_total_count = curr_total

                if confirmed_tracks:
                    avg_conf = sum(t.last_conf for t in confirmed_tracks) / len(confirmed_tracks)
                else:
                    avg_conf = 1.0

                if curr_persons != prev_persons:
                    label = f"Person count changed from {prev_persons} to {curr_persons}"
                else:
                    label = f"Tracked object count changed from {prev_total} to {curr_total}"

                emitted.append(
                    CandidateEvent(
                        id=str(uuid.uuid4()),
                        source_id=packet.source_id,
                        module_id="core.event_engine",
                        event_type="count_changed",
                        label=label,
                        confidence=round(float(avg_conf), 4),
                        track_id=None,
                        object_class="person" if curr_persons != prev_persons else None,
                        metadata={
                            "previous_person_count": prev_persons,
                            "current_person_count": curr_persons,
                            "previous_total_count": prev_total,
                            "current_total_count": curr_total,
                            "frame_id": packet.frame_id,
                        },
                        timestamp_utc=ts_utc,
                        timestamp_ms=wall_ms,
                        frame_bgr=packet.bgr,
                    )
                )

        return emitted
