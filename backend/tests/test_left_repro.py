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
