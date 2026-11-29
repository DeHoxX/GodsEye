"""Tests for optional GODSEYE_STAGE_TRACE per-frame stage timing CSV logging."""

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
        self.capture_fps: float = 30.0


class _TimedStubDetector:
    def __init__(self) -> None:
        self.last_stage_timings: dict[str, float] = {}

    def create_tracker(self) -> object:
        return object()

    def track_frame(self, frame_bgr: np.ndarray, tracker: object) -> list[TrackDetection]:
        self.last_stage_timings = {"preprocess_ms": 1.25, "yolo_tracker_ms": 3.50}
        return [
            TrackDetection(
                track_id=1,
                class_id=0,
                class_name="person",
                confidence=0.90,
                bbox_xyxy=(10, 20, 100, 200),
            )
        ]


def _run_two_frames(tmp_path: Path, monkeypatch, *, enable_env: bool) -> Path:
    monkeypatch.setattr(app_cfg, "test_outputs_dir", tmp_path)
    if enable_env:
        monkeypatch.setenv("GODSEYE_STAGE_TRACE", "1")
        monkeypatch.setenv("GODSEYE_STAGE_TRACE_RUN", "pytest")
    else:
        monkeypatch.delenv("GODSEYE_STAGE_TRACE", raising=False)
        monkeypatch.delenv("GODSEYE_STAGE_TRACE_RUN", raising=False)

    cap = _DummyCaptureWorker()
    det = _TimedStubDetector()
    cfg = SourceRuntimeConfig(id="src-stage", name="StageTest", kind="file", uri="test.mp4")
    pipe = PerceptionPipeline(cfg, cap, det)  # type: ignore[arg-type]
    pipe.start()
    try:
        bgr = np.zeros((480, 640, 3), dtype=np.uint8)
        cap.latest_slot.put(FramePacket("src-stage", 1, 1.0, 1000, bgr, 640, 480, read_ms=2.5))
        deadline = time.monotonic() + 2.0
        while pipe.annotated_slot.peek_latest() is None and time.monotonic() < deadline:
            time.sleep(0.02)
        cap.latest_slot.put(FramePacket("src-stage", 2, 1.1, 1100, bgr, 640, 480, read_ms=3.0))
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline:
            latest = pipe.annotated_slot.peek_latest()
            if latest is not None and latest[1].frame_id >= 2:
                break
            time.sleep(0.02)
    finally:
        pipe.stop()

    return tmp_path / "sources2" / "stage_pytest.csv"


def test_stage_trace_off_by_default(tmp_path: Path, monkeypatch) -> None:
    out_file = _run_two_frames(tmp_path, monkeypatch, enable_env=False)
    assert not out_file.exists()
    assert not (tmp_path / "sources2").exists()


def test_stage_trace_enabled_writes_all_stages(tmp_path: Path, monkeypatch) -> None:
    out_file = _run_two_frames(tmp_path, monkeypatch, enable_env=True)
    assert out_file.exists()
    with out_file.open("r", encoding="utf-8") as f:
        rows = list(csv.reader(f))
    assert rows[0] == [
        "source_id",
        "frame_id",
        "width",
        "height",
        "decode_read_ms",
        "preprocess_ms",
        "yolo_tracker_ms",
        "overlay_draw_ms",
        "jpeg_encode_ms",
        "raw_jpeg_ms",
        "event_engine_ms",
        "pipeline_total_ms",
    ]
    assert len(rows) == 3
    assert rows[1][0] == "src-stage"
    assert rows[1][4] == "2.500"
    assert rows[1][5] == "1.250"
    assert rows[1][6] == "3.500"
