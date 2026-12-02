"""Tests for Track 1 EventEngine containment suppression rule."""

from __future__ import annotations

import csv
import json
from collections import defaultdict
from pathlib import Path

import numpy as np

from app.capture.base import FramePacket, TrackDetection
from app.config import settings
from app.events.engine import EventEngine

ROOT = Path(r"e:\GodsEye")
DETECT_CSV = ROOT / "data" / "test_outputs" / "detect_trace" / "detections_run180.csv"
META_JSON = ROOT / "data" / "test_outputs" / "detect_trace" / "run_meta.json"


def _pkt(frame_id: int, ts: float, source_id: str = "src-t1") -> FramePacket:
    frame = np.zeros((480, 640, 3), dtype=np.uint8)
    return FramePacket(source_id, frame_id, ts, int(ts * 1000) + 1_000_000, frame, 640, 480)


def test_containment_overlap_threshold_setting_default_0_85() -> None:
    assert settings.containment_overlap_threshold == 0.85
    engine = EventEngine()
    assert engine.containment_overlap_threshold == 0.85


def test_subbox_inside_big_box_suppressed_for_18_frames_and_no_left() -> None:
    engine = EventEngine(confirm_hits=3, disappear_grace_sec=3.0)
    big = TrackDetection(1, 0, "person", 0.90, (50, 50, 450, 450))
    sub = TrackDetection(4, 0, "person", 0.56, (150, 150, 300, 350))

    events = []
    # Confirm big track in first 3 frames
    for f in range(3):
        events.extend(engine.process_detections(_pkt(f, f * 0.1), [big], now_mono=f * 0.1))

    # Sub-box appears inside big box for 18 frames: no entered, no count_changed for sub-box
    for f in range(3, 21):
        evs = engine.process_detections(_pkt(f, f * 0.1), [big, sub], now_mono=f * 0.1)
        events.extend(evs)

    # Sub-box disappears while big stays for > disappear_grace_sec: no left either
    for f in range(21, 65):
        evs = engine.process_detections(_pkt(f, f * 0.1), [big], now_mono=f * 0.1)
        events.extend(evs)

    entered_tids = [e.track_id for e in events if e.event_type == "entered"]
    left_tids = [e.track_id for e in events if e.event_type == "left"]
    count_vals = [e.metadata["current_person_count"] for e in events if e.event_type == "count_changed"]

    assert entered_tids == [1]
    assert left_tids == []
    assert count_vals == [1]


def test_two_people_side_by_side_small_overlap_both_counted() -> None:
    engine = EventEngine(confirm_hits=3, disappear_grace_sec=3.0)
    p1 = TrackDetection(1, 0, "person", 0.90, (50, 100, 250, 400))   # area 60000
    p2 = TrackDetection(2, 0, "person", 0.88, (230, 100, 430, 400))  # inter=20*300=6000 => 0.10

    events = []
    for f in range(5):
        events.extend(engine.process_detections(_pkt(f, f * 0.1), [p1, p2], now_mono=f * 0.1))

    entered_tids = sorted(e.track_id for e in events if e.event_type == "entered")
    assert entered_tids == [1, 2]
    assert events[-1].event_type == "count_changed"
    assert events[-1].metadata["current_person_count"] == 2


def test_partial_occlusion_half_overlap_both_counted() -> None:
    engine = EventEngine(confirm_hits=3, disappear_grace_sec=3.0)
    p1 = TrackDetection(1, 0, "person", 0.90, (50, 100, 250, 400))   # area 60000
    p2 = TrackDetection(2, 0, "person", 0.85, (150, 100, 350, 400))  # inter=100*300=30000 => 0.50

    events = []
    for f in range(5):
        events.extend(engine.process_detections(_pkt(f, f * 0.1), [p1, p2], now_mono=f * 0.1))

    entered_tids = sorted(e.track_id for e in events if e.event_type == "entered")
    assert entered_tids == [1, 2]
    assert events[-1].event_type == "count_changed"
    assert events[-1].metadata["current_person_count"] == 2


def test_container_leaves_subbox_promoted_after_grace_plus_confirm() -> None:
    engine = EventEngine(confirm_hits=3, disappear_grace_sec=3.0)
    big = TrackDetection(1, 0, "person", 0.90, (50, 50, 450, 450))
    sub = TrackDetection(2, 0, "person", 0.72, (150, 150, 300, 350))

    dt = 0.2
    all_events = []

    # Frames 0..9 (t=0.0..1.8): both visible; #1 confirms at t=0.4s, #2 stays suppressed
    for f in range(10):
        t = round(f * dt, 3)
        evs = engine.process_detections(_pkt(f, t), [big, sub], now_mono=t)
        for ev in evs:
            all_events.append((f, t, ev))

    assert [ev.track_id for _, _, ev in all_events if ev.event_type == "entered"] == [1]

    # Frames 10..23 (t=2.0..4.6, elapsed since big's last seen 1.8 <= 2.8 < 3.0): #2 alone still suppressed
    for f in range(10, 24):
        t = round(f * dt, 3)
        evs = engine.process_detections(_pkt(f, t), [sub], now_mono=t)
        assert [e for e in evs if e.event_type == "entered"] == []
        assert [e for e in evs if e.event_type == "left"] == []

    # Frame 24 (t=4.8, 4.8-1.8=3.0 >= grace): #1 expires ("left"); #2 gets 1st uncontained hit (no entered yet)
    evs_24 = engine.process_detections(_pkt(24, 4.8), [sub], now_mono=4.8)
    assert [e.track_id for e in evs_24 if e.event_type == "left"] == [1]
    assert [e for e in evs_24 if e.event_type == "entered"] == []

    # Frame 25 (t=5.0): 2nd uncontained hit (no entered yet)
    evs_25 = engine.process_detections(_pkt(25, 5.0), [sub], now_mono=5.0)
    assert [e for e in evs_25 if e.event_type == "entered"] == []

    # Frame 26 (t=5.2): 3rd uncontained hit >= confirm_hits => #2 promotes once!
    evs_26 = engine.process_detections(_pkt(26, 5.2), [sub], now_mono=5.2)
    assert [e.track_id for e in evs_26 if e.event_type == "entered"] == [2]
    assert any(
        e.event_type == "count_changed" and e.metadata["current_person_count"] == 1
        for e in evs_26
    )

    # Extra frames emit no duplicate entered
    for f in range(27, 31):
        t = round(f * dt, 3)
        evs = engine.process_detections(_pkt(f, t), [sub], now_mono=t)
        assert [e for e in evs if e.event_type == "entered"] == []


def test_different_class_chair_inside_person_not_suppressed() -> None:
    engine = EventEngine(confirm_hits=3, disappear_grace_sec=3.0)
    person = TrackDetection(1, 0, "person", 0.90, (50, 50, 450, 450))
    chair = TrackDetection(2, 56, "chair", 0.78, (150, 200, 350, 440))

    events = []
    for f in range(5):
        events.extend(engine.process_detections(_pkt(f, f * 0.1), [person, chair], now_mono=f * 0.1))

    entered = sorted((e.object_class, e.track_id) for e in events if e.event_type == "entered")
    assert entered == [("chair", 2), ("person", 1)]
    last_cc = [e for e in events if e.event_type == "count_changed"][-1]
    assert last_cc.metadata["current_person_count"] == 1
    assert last_cc.metadata["current_total_count"] == 2


def test_csv_replay_suppresses_subbox_person_track4() -> None:
    meta = json.loads(META_JSON.read_text(encoding="utf-8"))
    source_id = meta["source_id"]
    frames: dict[int, list[dict]] = defaultdict(list)
    with DETECT_CSV.open("r", encoding="utf-8") as f:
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
    person_entered = []
    person_left = []
    person_count_changes = []
    for fid in sorted(frames.keys()):
        rows = frames[fid]
        wms = rows[0]["wall_ms"]
        ms = rows[0]["mono_s"]
        dets = [
            TrackDetection(
                track_id=r["track_id"],
                class_id=0 if r["class_name"] == "person" else 39,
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
                    person_entered.append((fid, ev.track_id))
                elif ev.event_type == "left":
                    person_left.append((fid, ev.track_id))
                elif ev.event_type == "count_changed":
                    person_count_changes.append((fid, ev.metadata["current_person_count"]))

    # Track 4 (duplicate sub-box inside track 1 at 27.59-35.25s) must be suppressed
    assert 4 not in [tid for _, tid in person_entered]
    assert 4 not in [tid for _, tid in person_left]
    # Real entries/exits (1, 43, 44, 46) remain intact (plus #42 confirmed chair->person flip)
    assert [tid for _, tid in person_entered] == [1, 43, 44, 46, 42]
    assert [tid for _, tid in person_left] == [1, 43, 44, 46]
    assert len(person_count_changes) == 9
