"""Synthetic EventEngine reproduction for brief detection gap and track ID change."""

from __future__ import annotations

import numpy as np

from app.capture.base import FramePacket, TrackDetection
from app.events.engine import EventEngine


def test_person_brief_gap_1_6s_same_box_new_id_should_not_emit_left() -> None:
    """15 FPS: track 1 for 3s, 1.6s empty, then track 2 at same box for 3s."""
    engine = EventEngine()
    frame = np.zeros((480, 640, 3), dtype=np.uint8)
    bbox = (100, 80, 220, 320)
    dt = 1.0 / 15.0

    all_events = []
    frame_id = 0

    # Phase 1: 3.0 s (45 frames) with track_id=1
    for i in range(45):
        t = i * dt
        dets = [TrackDetection(track_id=1, class_id=0, class_name="person", confidence=0.85, bbox_xyxy=bbox)]
        evs = engine.process_detections(
            FramePacket("src-repro", frame_id, t, int(t * 1000), frame, 640, 480),
            dets,
            now_mono=t,
        )
        for ev in evs:
            all_events.append((t, ev))
            print(f"[t={t:.3f}s f={frame_id}] {ev.event_type} track_id={ev.track_id} label={ev.label}")
        frame_id += 1

    # Phase 2: 1.6 s (24 frames) with NO detections (gap from last seen = 1.600 s)
    for j in range(24):
        t = (45 + j) * dt
        evs = engine.process_detections(
            FramePacket("src-repro", frame_id, t, int(t * 1000), frame, 640, 480),
            [],
            now_mono=t,
        )
        for ev in evs:
            all_events.append((t, ev))
            print(f"[t={t:.3f}s f={frame_id}] {ev.event_type} track_id={ev.track_id} label={ev.label}")
        frame_id += 1

    # Phase 3: 3.0 s (45 frames) with track_id=2 at the exact same box
    for k in range(45):
        t = (69 + k) * dt
        dets = [TrackDetection(track_id=2, class_id=0, class_name="person", confidence=0.85, bbox_xyxy=bbox)]
        evs = engine.process_detections(
            FramePacket("src-repro", frame_id, t, int(t * 1000), frame, 640, 480),
            dets,
            now_mono=t,
        )
        for ev in evs:
            all_events.append((t, ev))
            print(f"[t={t:.3f}s f={frame_id}] {ev.event_type} track_id={ev.track_id} label={ev.label}")
        frame_id += 1

    entered = [ev for _, ev in all_events if ev.event_type == "entered"]
    left = [ev for _, ev in all_events if ev.event_type == "left"]
    assert len(left) == 0, f"Unexpected 'left' events during 1.6s gap + same-box reappearance: {[e.label for e in left]}"
    assert len(entered) == 1, f"Expected single initial 'entered' event, got: {[e.label for e in entered]}"


def test_person_gone_5s_still_emits_left_and_keeps_3_hit_rule() -> None:
    """Real departure for 5s must emit 'left'; 2 stray hits must neither enter nor block 'left'."""
    engine = EventEngine()
    frame = np.zeros((480, 640, 3), dtype=np.uint8)
    bbox = (100, 80, 220, 320)
    dt = 1.0 / 15.0

    # Confirm 3-hit rule: first 2 hits emit nothing, 3rd emits entered
    for i in range(2):
        evs = engine.process_detections(
            FramePacket("src-leave", i, i * dt, int(i * dt * 1000), frame, 640, 480),
            [TrackDetection(track_id=10, class_id=0, class_name="person", confidence=0.85, bbox_xyxy=bbox)],
            now_mono=i * dt,
        )
        assert evs == []

    evs_enter = engine.process_detections(
        FramePacket("src-leave", 2, 2 * dt, int(2 * dt * 1000), frame, 640, 480),
        [TrackDetection(track_id=10, class_id=0, class_name="person", confidence=0.85, bbox_xyxy=bbox)],
        now_mono=2 * dt,
    )
    assert [e.event_type for e in evs_enter] == ["entered", "count_changed"]

    # Brief 2-frame stray noise track_id=99 after 1s empty must NOT suppress track 10 leaving at 5s
    left_events = []
    frame_id = 3
    for j in range(75):  # 5.0 s
        t = (3 + j) * dt
        dets = (
            [TrackDetection(track_id=99, class_id=0, class_name="person", confidence=0.5, bbox_xyxy=bbox)]
            if j in (15, 16)
            else []
        )
        evs = engine.process_detections(
            FramePacket("src-leave", frame_id, t, int(t * 1000), frame, 640, 480),
            dets,
            now_mono=t,
        )
        left_events.extend([e for e in evs if e.event_type == "left"])
        frame_id += 1

    assert len(left_events) == 1
    assert left_events[0].track_id == 10
