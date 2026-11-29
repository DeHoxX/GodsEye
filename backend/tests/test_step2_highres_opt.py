"""Unit tests for Step 2 high-resolution downscaling and lazy overlay/JPEG encoding."""

from __future__ import annotations

import time
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

from app.capture.base import FramePacket, LatestSlot, SourceRuntimeConfig
from app.config import settings
from app.perception.detector import YoloByteTracker
from app.perception.pipeline import PerceptionPipeline


class _DummyCaptureWorker:
    def __init__(self) -> None:
        self.latest_slot: LatestSlot[FramePacket] = LatestSlot(track_drops=True)
        self.capture_fps: float = 30.0


class _SpyTracker:
    def update(self, det_np, frame_bgr):
        # det_np contains [x1, y1, x2, y2, track_id, conf, cls_id] for mock
        return det_np


class _SpyModel:
    def __init__(self) -> None:
        self.seen_shapes: list[tuple[int, int]] = []

    def predict(self, frame_bgr, **kwargs):
        h, w = frame_bgr.shape[:2]
        self.seen_shapes.append((w, h))
        # Detection at (100, 100, 200, 300) in predicted frame coords.
        det_row = np.array([[100.0, 100.0, 200.0, 300.0, 1.0, 0.9, 0.0]], dtype=np.float32)

        class _FakeBoxes:
            def cpu(self_inner):
                return self_inner

            def numpy(self_inner):
                return det_row

        return [SimpleNamespace(names={0: "person"}, boxes=_FakeBoxes(), speed={"preprocess": 1.0})]


def test_detector_downscales_4k_before_predict_and_scales_boxes_back() -> None:
    """Frames wider than max_stream_width are resized before predict and boxes scaled back."""
    tracker_obj = object.__new__(YoloByteTracker)
    tracker_obj._conf = 0.35
    tracker_obj._imgsz = 640
    tracker_obj.device = "cpu"
    tracker_obj.fp16_enabled = False
    import threading

    tracker_obj._infer_lock = threading.Lock()
    tracker_obj._model = _SpyModel()
    tracker_obj.last_stage_timings = {}

    frame_4k = np.zeros((2160, 3840, 3), dtype=np.uint8)
    dets = tracker_obj.track_frame(frame_4k, _SpyTracker())  # type: ignore[arg-type]

    assert tracker_obj._model.seen_shapes == [(settings.max_stream_width, 720)]
    assert len(dets) == 1
    # 3840 / 1280 == 3.0 -> (100, 100, 200, 300) scales to (300, 300, 600, 900)
    assert dets[0].bbox_xyxy == (300, 300, 600, 900)


def test_detector_leaves_720p_and_testmp4_unresized() -> None:
    """Frames at or below max_stream_width (including 768x432 and 1280x720) stay untouched."""
    import threading

    tracker_obj = object.__new__(YoloByteTracker)
    tracker_obj._conf = 0.35
    tracker_obj._imgsz = 640
    tracker_obj.device = "cpu"
    tracker_obj.fp16_enabled = False
    tracker_obj._infer_lock = threading.Lock()
    tracker_obj._model = _SpyModel()
    tracker_obj.last_stage_timings = {}

    tracker_obj.track_frame(np.zeros((432, 768, 3), dtype=np.uint8), _SpyTracker())  # type: ignore[arg-type]
    tracker_obj.track_frame(np.zeros((720, 1280, 3), dtype=np.uint8), _SpyTracker())  # type: ignore[arg-type]
    assert tracker_obj._model.seen_shapes == [(768, 432), (1280, 720)]


def test_pipeline_skips_jpeg_without_stream_consumers() -> None:
    """Overlay draw and JPEG encoding are skipped when no browser stream consumer is active."""
    cap = _DummyCaptureWorker()

    class _NoDet:
        def create_tracker(self):
            return object()

        def track_frame(self, frame_bgr, tracker):
            return []

    cfg = SourceRuntimeConfig(id="lazy-src", name="Lazy", kind="file", uri="test.mp4")
    pipe = PerceptionPipeline(cfg, cap, _NoDet())  # type: ignore[arg-type]

    with patch("app.perception.pipeline.render_overlay_and_encode") as mock_render, patch(
        "app.perception.pipeline.encode_raw_jpeg"
    ) as mock_raw:
        pipe.start()
        try:
            bgr = np.zeros((480, 640, 3), dtype=np.uint8)
            cap.latest_slot.put(FramePacket("lazy-src", 1, 1.0, 1000, bgr, 640, 480))
            deadline = time.monotonic() + 2.0
            while pipe.annotated_slot.peek_latest() is None and time.monotonic() < deadline:
                time.sleep(0.02)
            latest = pipe.annotated_slot.peek_latest()
            assert latest is not None
            pkt = latest[1]
            assert pkt.jpeg_bytes == b""
        finally:
            pipe.stop()

    assert mock_render.call_count == 0
    assert mock_raw.call_count == 0
    assert pipe.ensure_packet_jpeg(pkt)[:2] == b"\xff\xd8"
