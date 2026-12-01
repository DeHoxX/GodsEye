"""Step 6 verification tests: CaptureWorker 1s sliding window cap and EventEngine gap cases."""

from __future__ import annotations

import math
import time
from typing import Any

import cv2
import numpy as np

from app.capture.base import FramePacket, SourceRuntimeConfig, TrackDetection
from app.capture.worker import CaptureWorker
from app.events.engine import EventEngine


def test_capture_worker_1s_sliding_window_cap_at_restart_and_after_stall(
    tmp_path,
    monkeypatch,
) -> None:
    """Fake-clock test ensuring <= ceil(fps)+1 frames emit in any 1.0s window across stall and loop restart."""
    dummy_video = tmp_path / "loop.mp4"
    dummy_video.write_bytes(b"fake")

    target_fps = 12.0
    max_allowed = math.ceil(target_fps) + 1  # 13

    class _FakeClock:
        def __init__(self) -> None:
            self.now = 100.0

        def monotonic(self) -> float:
            return self.now

    clock = _FakeClock()

    class _FakeStopEvent:
        def __init__(self) -> None:
            self.stopped = False
            self.early_toggle = False

        def is_set(self) -> bool:
            return self.stopped

        def clear(self) -> None:
            self.stopped = False

        def set(self) -> None:
            self.stopped = True

        def wait(self, timeout: float | None = None) -> bool:
            if self.stopped:
                return True
            dt = float(timeout or 0.0)
            if dt > 0.0:
                n_emitted = len(emit_times)
                # Periodic sleep overshoot (+0.040s) at frame 20 followed 13 frames later (frame 33)
                # by early wakeup (-0.050s): without the 1s cap, 14 frames fall inside < 1.0s;
                # with lines 253-263, the sliding window check waits until >= 1.0s elapsed.
                if n_emitted == 20 and dt >= 0.05:
                    dt = dt + 0.040
                elif n_emitted == 33 and dt >= 0.06:
                    dt = max(0.005, dt - 0.050)
                clock.now += dt
            return self.stopped

    class _FakeCapture:
        def __init__(self, _uri: str) -> None:
            self.idx = 0
            self.looped_once = False
            self.frame = np.zeros((16, 16, 3), dtype=np.uint8)

        def isOpened(self) -> bool:
            return True

        def get(self, prop: int) -> float:
            if prop == cv2.CAP_PROP_FPS:
                return target_fps
            return 0.0

        def set(self, prop: int, value: float) -> bool:
            if prop == cv2.CAP_PROP_POS_FRAMES and value == 0:
                self.idx = 0
                return True
            return True

        def read(self):
            # Initial late read within slot so frame 0 lands at +0.040s
            if self.idx == 0 and not self.looped_once:
                clock.now += 0.040
            # Simulate a 0.45s stall on frame 4
            if self.idx == 4 and not self.looped_once:
                clock.now += 0.450
            # Trigger EOF at frame 14 once to exercise loop restart
            if self.idx == 14 and not self.looped_once:
                self.looped_once = True
                return False, None
            self.idx += 1
            return True, self.frame

        def release(self) -> None:
            return

    cfg = SourceRuntimeConfig(
        id="cap-step6",
        name="Cap Step6",
        kind="file",
        uri=str(dummy_video),
        enabled=True,
        loop_file=True,
    )
    worker = CaptureWorker(cfg)
    fake_stop = _FakeStopEvent()
    worker._stop_event = fake_stop  # type: ignore[assignment]

    emit_times: list[float] = []
    orig_put = worker.latest_slot.put

    def _recording_put(pkt: FramePacket) -> None:
        emit_times.append(pkt.timestamp_mono)
        orig_put(pkt)
        if len(emit_times) >= 45:
            fake_stop.stopped = True

    monkeypatch.setattr(cv2, "VideoCapture", _FakeCapture)
    monkeypatch.setattr(time, "monotonic", clock.monotonic)
    monkeypatch.setattr(worker.latest_slot, "put", _recording_put)

    worker._run_loop()

    assert len(emit_times) >= 40, f"Expected >=40 frames emitted, got {len(emit_times)}"
    max_in_1s = 0
    for i, t_end in enumerate(emit_times):
        cnt = sum(1 for t in emit_times[: i + 1] if (t_end - t) < 1.0 - 1e-9)
        if cnt > max_in_1s:
            max_in_1s = cnt
    assert max_in_1s <= max_allowed, (
        f"1s sliding window emitted {max_in_1s} frames (> max_allowed={max_allowed}): {emit_times[:20]}"
    )


def _run_sequence(
    phases: list[tuple[int, int | None, tuple[int, int, int, int] | None]],
    *,
    fps: float = 10.0,
) -> list[tuple[float, str, int | None, str]]:
    """Run synthetic EventEngine phases of (num_frames, track_id_or_None, bbox_or_None)."""
    engine = EventEngine()
    frame = np.zeros((480, 640, 3), dtype=np.uint8)
    dt = 1.0 / fps
    out: list[tuple[float, str, int | None, str]] = []
    frame_idx = 0
    for count, tid, bbox in phases:
        for _ in range(count):
            t = frame_idx * dt
            dets = (
                [
                    TrackDetection(
                        track_id=tid,
                        class_id=0,
                        class_name="person",
                        confidence=0.88,
                        bbox_xyxy=bbox,
                    )
                ]
                if (tid is not None and bbox is not None)
                else []
            )
            evs = engine.process_detections(
                FramePacket("src-gap", frame_idx, t, int(round(t * 1000)), frame, 640, 480),
                dets,
                now_mono=t,
            )
            for ev in evs:
                out.append((round(t, 2), ev.event_type, ev.track_id, ev.label))
            frame_idx += 1
    return out


def test_event_engine_same_id_returns_after_2_5s_gap() -> None:
    """Case 1: Same track_id=1 disappears for 2.5s (< 3.0s grace) and returns."""
    bbox = (100, 100, 200, 300)
    # 5 frames present (0.0..0.4s), 25 empty frames (last seen 0.4s -> empty until 2.9s, max gap 2.5s), 5 present
    events = _run_sequence([(5, 1, bbox), (25, None, None), (5, 1, bbox)], fps=10.0)
    print("CASE1_EVENTS:", events)
    assert [e[1] for e in events] == ["entered", "count_changed"]


def test_event_engine_same_id_returns_after_3_5s_gap() -> None:
    """Case 2: Same track_id=1 disappears for 3.5s (>= 3.0s grace) and returns."""
    bbox = (100, 100, 200, 300)
    # 5 frames present (last seen 0.4s), 35 empty frames (gap reaches 3.5s at t=3.9s), 5 frames present
    events = _run_sequence([(5, 1, bbox), (35, None, None), (5, 1, bbox)], fps=10.0)
    print("CASE2_EVENTS:", events)
    assert [e[1] for e in events] == [
        "entered",
        "count_changed",
        "left",
        "count_changed",
        "entered",
        "count_changed",
    ]


def test_event_engine_new_track_id_half_width_shift_limitation() -> None:
    """Case 3 (known limitation): New track_id=2 after 1.5s gap with half-width box shift (IoU=0.333 < 0.5)."""
    bbox1 = (100, 100, 200, 300)  # width=100
    bbox_half_shifted = (150, 100, 250, 300)  # shifted 50px = half width -> IoU=0.333 < 0.5
    # Phase 1: track 1 for 5 frames (t=0.0..0.4s), Phase 2: 15 empty frames (t=0.5..1.9s),
    # Phase 3: track 2 at shifted box for 35 frames (t=2.0..5.4s) so track 1 passes 3.0s grace at t=3.4s
    events = _run_sequence([(5, 1, bbox1), (15, None, None), (35, 2, bbox_half_shifted)], fps=10.0)
    print("CASE3_EVENTS:", events)
    types = [e[1] for e in events]
    assert types == [
        "entered",        # track 1 enters at t=0.2s
        "count_changed",  # 0 -> 1
        "entered",        # track 2 fails 0.5 IoU reassociation -> enters at t=2.2s
        "count_changed",  # 1 -> 2
        "left",           # track 1 expires at t=3.4s (3.0s after t=0.4s)
        "count_changed",  # 2 -> 1
    ]


def test_event_engine_same_track_id_half_width_shift_after_gap() -> None:
    """Case 3b: Same track_id=1 returns after 1.5s gap moved half-width; no left or extra entered."""
    bbox1 = (100, 100, 200, 300)
    bbox_half_shifted = (150, 100, 250, 300)
    events = _run_sequence([(5, 1, bbox1), (15, None, None), (35, 1, bbox_half_shifted)], fps=10.0)
    print("CASE3B_EVENTS:", events)
    assert [e[1] for e in events] == ["entered", "count_changed"]


def test_event_engine_gap_under_3s_followed_by_3_confirm_frames() -> None:
    """Case 4: Same ID gap < 3.0s (2.0s) followed by exactly 3 frames stays entered without extra events."""
    bbox = (100, 100, 200, 300)
    events = _run_sequence([(5, 1, bbox), (20, None, None), (3, 1, bbox)], fps=10.0)
    print("CASE4_EVENTS:", events)
    assert [e[1] for e in events] == ["entered", "count_changed"]
