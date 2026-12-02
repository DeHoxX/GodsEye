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


def _bbox_intersection(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> int:
    ix1 = max(a[0], b[0])
    iy1 = max(a[1], b[1])
    ix2 = min(a[2], b[2])
    iy2 = min(a[3], b[3])
    return max(0, ix2 - ix1) * max(0, iy2 - iy1)


def _bbox_area(box: tuple[int, int, int, int]) -> int:
    return max(0, box[2] - box[0]) * max(0, box[3] - box[1])


def _bbox_iou(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> float:
    inter = _bbox_intersection(a, b)
    if inter <= 0:
        return 0.0
    union = _bbox_area(a) + _bbox_area(b) - inter
    return float(inter) / float(union) if union > 0 else 0.0


def _bbox_containment(
    inner: tuple[int, int, int, int], outer: tuple[int, int, int, int]
) -> float:
    """Return intersection(inner, outer) / area(inner)."""
    area_inner = _bbox_area(inner)
    if area_inner <= 0:
        return 0.0
    inter = _bbox_intersection(inner, outer)
    return float(inter) / float(area_inner) if inter > 0 else 0.0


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
    suppressed_by_track_id: int | None = None
    pending_class: str | None = None
    pending_class_hits: int = 0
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
        containment_overlap_threshold: float | None = None,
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
        self.containment_overlap_threshold = (
            containment_overlap_threshold
            if containment_overlap_threshold is not None
            else settings.containment_overlap_threshold
        )
        self._lock = threading.Lock()
        self._sources: dict[str, SourceTrackerHistory] = {}

    def _active_container_id(
        self,
        history: SourceTrackerHistory,
        candidate: TrackStateEntry,
        seen_ids: set[int],
        now_ts: float,
    ) -> int | None:
        """Return active confirmed same-class container track id, or None."""
        release_threshold = min(0.5, self.containment_overlap_threshold)
        if candidate.suppressed_by_track_id is not None:
            prior = history.tracks.get(candidate.suppressed_by_track_id)
            if (
                prior is not None
                and prior.track_id != candidate.track_id
                and prior.entered_emitted
                and prior.class_name == candidate.class_name
                and (now_ts - prior.last_seen_ts) < self.disappear_grace_sec
                and _bbox_containment(candidate.last_bbox, prior.last_bbox) >= release_threshold
            ):
                return prior.track_id
            candidate.suppressed_by_track_id = None

        for other_id, other in history.tracks.items():
            if (
                other_id == candidate.track_id
                or other_id not in seen_ids
                or not other.entered_emitted
                or other.class_name != candidate.class_name
            ):
                continue
            if (
                _bbox_containment(candidate.last_bbox, other.last_bbox)
                >= self.containment_overlap_threshold
            ):
                candidate.suppressed_by_track_id = other_id
                return other_id
        return None

    @staticmethod
    def _build_left_event(
        packet: FramePacket,
        entry: TrackStateEntry,
        ts_utc: str,
        wall_ms: int,
    ) -> CandidateEvent:
        """Build a 'left' event from a confirmed track's current class and duration."""
        return CandidateEvent(
            id=str(uuid.uuid4()),
            source_id=packet.source_id,
            module_id="core.event_engine",
            event_type="left",
            label=f"{entry.class_name} #{entry.track_id} left scene",
            confidence=round(float(entry.last_conf), 4),
            track_id=entry.track_id,
            object_class=entry.class_name,
            metadata={
                "duration_seconds": round(entry.last_seen_ts - entry.first_seen_ts, 2),
                "frame_id": packet.frame_id,
            },
            timestamp_utc=ts_utc,
            timestamp_ms=wall_ms,
            frame_bgr=packet.bgr,
        )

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
            frame_entries: list[tuple[TrackStateEntry, TrackDetection]] = []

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
                    if det.class_name == entry.class_name:
                        entry.consecutive_hits += 1
                        entry.pending_class = None
                        entry.pending_class_hits = 0
                        if det.confidence >= entry.best_conf:
                            entry.best_conf = det.confidence
                    else:
                        if entry.pending_class == det.class_name:
                            entry.pending_class_hits += 1
                        else:
                            entry.pending_class = det.class_name
                            entry.pending_class_hits = 1

                        if entry.pending_class_hits >= self.confirm_hits:
                            if entry.entered_emitted:
                                emitted.append(
                                    self._build_left_event(packet, entry, ts_utc, wall_ms)
                                )
                                entry.entered_emitted = False
                                entry.first_seen_ts = now_ts
                                entry.stationary_anchor_bbox = det.bbox_xyxy
                                entry.stationary_since_ts = now_ts
                                entry.stationary_emitted = False
                            entry.suppressed_by_track_id = None
                            entry.class_name = det.class_name
                            entry.best_conf = det.confidence
                            entry.consecutive_hits = entry.pending_class_hits
                            entry.pending_class = None
                            entry.pending_class_hits = 0
                        elif entry.entered_emitted:
                            entry.consecutive_hits += 1
                        else:
                            entry.consecutive_hits = 0
                    entry.last_conf = det.confidence
                    entry.last_bbox = det.bbox_xyxy
                    entry.last_seen_ts = now_ts
                frame_entries.append((entry, det))

            # Evaluate candidate confirmation largest-box-first so outer tracks confirm
            # before any simultaneous inner sub-box and suppress duplicate entries.
            for entry, _ in sorted(
                frame_entries, key=lambda item: _bbox_area(item[0].last_bbox), reverse=True
            ):
                if entry.entered_emitted:
                    continue
                if self._active_container_id(history, entry, seen_ids, now_ts) is not None:
                    entry.consecutive_hits = 0
                    continue
                if entry.consecutive_hits >= self.confirm_hits:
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

            for entry, det in frame_entries:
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
                entry.pending_class = None
                entry.pending_class_hits = 0
                if (now_ts - entry.last_seen_ts) >= self.disappear_grace_sec:
                    expired_ids.append(tid)
                    if entry.entered_emitted:
                        emitted.append(
                            self._build_left_event(packet, entry, ts_utc, wall_ms)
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
