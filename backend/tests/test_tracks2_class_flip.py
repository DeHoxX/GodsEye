"""Tests for Track 2 EventEngine class-flip hysteresis and count invariant."""

from __future__ import annotations

import csv
import json
from collections import defaultdict
from pathlib import Path

import numpy as np

from app.capture.base import FramePacket, TrackDetection
from app.events.engine import EventEngine

ROOT = Path(r"e:\GodsEye")
DETECT_CSV = ROOT / "data" / "test_outputs" / "detect_trace" / "detections_run180.csv"
META_JSON = ROOT / "data" / "test_outputs" / "detect_trace" / "run_meta.json"


def _pkt(frame_id: int, ts: float, source_id: str = "src-t2") -> FramePacket:
    frame = np.zeros((480, 640, 3), dtype=np.uint8)
    return FramePacket(source_id, frame_id, ts, int(ts * 1000) + 1_000_000, frame, 640, 480)


def test_chair_to_person_single_frame_flip_ignored() -> None:
    """Test 1: Confirmed chair flipping to person for 1 frame must not flip or emit person events."""
    engine = EventEngine(confirm_hits=3, disappear_grace_sec=3.0)
    chair_box = (100, 120, 260, 380)
    events = []

    for f in range(3):
        events.extend(
            engine.process_detections(
                _pkt(f, f * 0.1),
                [TrackDetection(10, 56, "chair", 0.60, chair_box)],
                now_mono=f * 0.1,
            )
        )

    # Single-frame misclassification as person (higher confidence)
    events.extend(
        engine.process_detections(
            _pkt(3, 0.3),
            [TrackDetection(10, 0, "person", 0.75, chair_box)],
            now_mono=0.3,
        )
    )

    # Back to chair for 3 frames
    for f in range(4, 7):
        events.extend(
            engine.process_detections(
                _pkt(f, f * 0.1),
                [TrackDetection(10, 56, "chair", 0.60, chair_box)],
                now_mono=f * 0.1,
            )
        )

    assert [(e.event_type, e.object_class) for e in events] == [
        ("entered", "chair"),
        ("count_changed", None),
    ]
    assert not any(e.object_class == "person" for e in events)


def test_chair_to_person_for_confirm_hits_emits_left_and_entered() -> None:
    """Test 2: Confirmed chair switching to person for confirm_hits emits chair left + person entered."""
    engine = EventEngine(confirm_hits=3, disappear_grace_sec=3.0)
    box = (120, 100, 300, 420)
    events = []

    for f in range(3):
        events.extend(
            engine.process_detections(
                _pkt(f, f * 0.1),
                [TrackDetection(11, 56, "chair", 0.80, box)],
                now_mono=f * 0.1,
            )
        )

    # 2 frames of person should not flip yet; 3rd consecutive frame flips
    flip_events = []
    for f in range(3, 6):
        evs = engine.process_detections(
            _pkt(f, f * 0.1),
            [TrackDetection(11, 0, "person", 0.85, box)],
            now_mono=f * 0.1,
        )
        flip_events.append((f, [(e.event_type, e.object_class) for e in evs]))
        events.extend(evs)

    assert flip_events[0][1] == []
    assert flip_events[1][1] == []
    assert ("left", "chair") in flip_events[2][1]
    assert ("entered", "person") in flip_events[2][1]
    assert ("count_changed", "person") in flip_events[2][1]

    left_idx = next(i for i, e in enumerate(events) if e.event_type == "left" and e.object_class == "chair")
    entered_idx = next(
        i for i, e in enumerate(events) if e.event_type == "entered" and e.object_class == "person"
    )
    assert left_idx < entered_idx

    count_events = [
        e for e in events if e.event_type == "count_changed" and e.object_class == "person"
    ]
    assert len(count_events) == 1
    assert count_events[0].metadata["current_person_count"] == 1


def test_person_to_non_person_single_frame_flip_ignored() -> None:
    """Test 3: Confirmed person flipping to dog for 1 frame must not leave or drop person_count."""
    engine = EventEngine(confirm_hits=3, disappear_grace_sec=3.0)
    box = (140, 80, 320, 430)
    events = []

    for f in range(3):
        events.extend(
            engine.process_detections(
                _pkt(f, f * 0.1),
                [TrackDetection(12, 0, "person", 0.80, box)],
                now_mono=f * 0.1,
            )
        )

    events.extend(
        engine.process_detections(
            _pkt(3, 0.3),
            [TrackDetection(12, 16, "dog", 0.95, box)],
            now_mono=0.3,
        )
    )

    for f in range(4, 7):
        events.extend(
            engine.process_detections(
                _pkt(f, f * 0.1),
                [TrackDetection(12, 0, "person", 0.80, box)],
                now_mono=f * 0.1,
            )
        )

    assert [(e.event_type, e.object_class) for e in events] == [
        ("entered", "person"),
        ("count_changed", "person"),
    ]
    assert events[1].metadata["current_person_count"] == 1


def test_person_to_chair_for_confirm_hits_emits_left_and_entered() -> None:
    """Test 4: Confirmed person switching to chair for confirm_hits emits person left + chair entered."""
    engine = EventEngine(confirm_hits=3, disappear_grace_sec=3.0)
    box = (150, 90, 340, 440)
    events = []

    for f in range(3):
        events.extend(
            engine.process_detections(
                _pkt(f, f * 0.1),
                [TrackDetection(13, 0, "person", 0.80, box)],
                now_mono=f * 0.1,
            )
        )

    flip_events = []
    for f in range(3, 6):
        evs = engine.process_detections(
            _pkt(f, f * 0.1),
            [TrackDetection(13, 56, "chair", 0.65, box)],
            now_mono=f * 0.1,
        )
        flip_events.append((f, [(e.event_type, e.object_class) for e in evs]))
        events.extend(evs)

    assert flip_events[0][1] == []
    assert flip_events[1][1] == []
    assert ("left", "person") in flip_events[2][1]
    assert ("entered", "chair") in flip_events[2][1]
    assert ("count_changed", "person") in flip_events[2][1]

    count_vals = [e.metadata["current_person_count"] for e in events if e.event_type == "count_changed"]
    assert count_vals == [1, 0]


def test_csv_replay_person_count_equals_entered_minus_left_every_frame() -> None:
    """Test 5: Replaying detections_run180.csv preserves person_count == entered - left on every frame."""
    meta = json.loads(META_JSON.read_text(encoding="utf-8"))
    source_id = meta["source_id"]

    frames: dict[int, list[dict]] = defaultdict(list)
    with DETECT_CSV.open("r", encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            fid = int(r["frame_id"])
            cls_name = r["class_name"].strip()
            frames[fid].append(
                {
                    "wall_ms": int(r["wall_ms"]),
                    "mono_s": float(r["mono_s"]),
                    "class_name": cls_name,
                    "track_id": int(r["track_id"]) if r["track_id"] != "" else None,
                    "confidence": float(r["confidence"]) if r["confidence"] != "" else None,
                    "x1": int(r["x1"]) if r["x1"] != "" else None,
                    "y1": int(r["y1"]) if r["y1"] != "" else None,
                    "x2": int(r["x2"]) if r["x2"] != "" else None,
                    "y2": int(r["y2"]) if r["y2"] != "" else None,
                }
            )

    engine = EventEngine()
    dummy_bgr = np.zeros((480, 640, 3), dtype=np.uint8)
    person_entered = 0
    person_left = 0
    person_count = 0

    for fid in sorted(frames.keys()):
        rows = frames[fid]
        wms = rows[0]["wall_ms"]
        ms = rows[0]["mono_s"]
        dets = [
            TrackDetection(
                track_id=r["track_id"],
                class_id=0 if r["class_name"] == "person" else 56,
                class_name=r["class_name"],
                confidence=r["confidence"],
                bbox_xyxy=(r["x1"], r["y1"], r["x2"], r["y2"]),
            )
            for r in rows
            if r["class_name"] != ""
        ]
        evs = engine.process_detections(
            FramePacket(source_id, fid, ms, wms, dummy_bgr, 640, 480),
            dets,
            now_mono=ms,
        )
        for ev in evs:
            if ev.object_class == "person":
                if ev.event_type == "entered":
                    person_entered += 1
                elif ev.event_type == "left":
                    person_left += 1
                elif ev.event_type == "count_changed":
                    person_count = ev.metadata["current_person_count"]

        assert person_count == person_entered - person_left, (
            f"Invariant broken at frame {fid} ({ms:.3f}s): "
            f"person_count={person_count} != entered({person_entered}) - left({person_left})"
        )

    assert person_count == person_entered - person_left
