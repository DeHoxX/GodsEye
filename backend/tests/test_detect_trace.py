"""Tests for optional GODSEYE_DETECT_TRACE per-frame detection CSV logging."""

from __future__ import annotations

import csv
import time
from pathlib import Path

import numpy as np

from app.capture.base import FramePacket, LatestSlot, SourceRuntimeConfig, TrackDetection
from app.config import settings as app_cfg
from app.perception.pipeline import PerceptionPipeline


class _DummyCaptureWorker:
    def __init__(self) -> None:
        self.latest_slot: LatestSlot[FramePacket] = LatestSlot(track_drops=True)
        self.capture_fps: float = 15.0


class _ScriptedDetector:
    def __init__(self, script: list[list[TrackDetection]]) -> None:
        self._script = list(script)
        self._idx = 0

    def create_tracker(self) -> object:
        return object()

    def track_frame(self, frame_bgr: np.ndarray, tracker: object) -> list[TrackDetection]:
        if self._idx < len(self._script):
            out = self._script[self._idx]
            self._idx += 1
            return out
        return []


def _run_two_frames(tmp_path: Path, monkeypatch, *, enable_env: bool) -> Path:
    monkeypatch.setattr(app_cfg, "test_outputs_dir", tmp_path)
    if enable_env:
        monkeypatch.setenv("GODSEYE_DETECT_TRACE", "1")
        monkeypatch.setenv("GODSEYE_DETECT_TRACE_RUN", "pytest")
    else:
        monkeypatch.delenv("GODSEYE_DETECT_TRACE", raising=False)
        monkeypatch.delenv("GODSEYE_DETECT_TRACE_RUN", raising=False)

    cap = _DummyCaptureWorker()
    det = _ScriptedDetector([
        [TrackDetection(track_id=5, class_id=39, class_name="bottle", confidence=0.5123, bbox_xyxy=(610, 450, 639, 479))],
        [],
    ])
    cfg = SourceRuntimeConfig(id="src-trace", name="Test", kind="webcam", uri="0")
    pipe = PerceptionPipeline(cfg, cap, det)  # type: ignore[arg-type]
    pipe.start()
    try:
        bgr = np.zeros((480, 640, 3), dtype=np.uint8)
        cap.latest_slot.put(FramePacket("src-trace", 1, 1.0, 1000, bgr, 640, 480))
        deadline = time.monotonic() + 2.0
        while pipe.annotated_slot.peek_latest() is None and time.monotonic() < deadline:
            time.sleep(0.02)
        cap.latest_slot.put(FramePacket("src-trace", 2, 1.1, 1100, bgr, 640, 480))
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline:
            latest = pipe.annotated_slot.peek_latest()
            if latest is not None and latest[1].frame_id >= 2:
                break
            time.sleep(0.02)
    finally:
        pipe.stop()

    return tmp_path / "detect_trace" / "detections_pytest.csv"


def test_detect_trace_disabled_creates_no_file(tmp_path: Path, monkeypatch) -> None:
    out_file = _run_two_frames(tmp_path, monkeypatch, enable_env=False)
    assert not out_file.exists()
    assert not (tmp_path / "detect_trace").exists()


def test_detect_trace_enabled_writes_header_and_rows(tmp_path: Path, monkeypatch) -> None:
    out_file = _run_two_frames(tmp_path, monkeypatch, enable_env=True)
    assert out_file.exists()
    with out_file.open("r", encoding="utf-8") as f:
        rows = list(csv.reader(f))
    assert rows[0] == [
        "source_id",
        "frame_id",
        "wall_ms",
        "mono_s",
        "class_name",
        "track_id",
        "confidence",
        "x1",
        "y1",
        "x2",
        "y2",
    ]
    assert len(rows) == 3
    assert rows[1][0] == "src-trace"
    assert rows[1][1] == "1"
    assert rows[1][4] == "bottle"
    assert rows[1][5] == "5"
    assert rows[2][1] == "2"
    assert rows[2][4] == ""
