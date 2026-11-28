"""Milestone A unit and integration tests."""

from __future__ import annotations

import json
import struct
import threading
import time
from pathlib import Path
from unittest.mock import patch

import cv2
import numpy as np
from fastapi.testclient import TestClient

from app.capture.base import (
    FramePacket,
    LatestSlot,
    SourceRuntimeConfig,
    TrackDetection,
    mask_uri_credentials,
)
from app.capture.worker import CaptureWorker
from app.main import app
from app.perception.pipeline import PerceptionPipeline


class _StubDetector:
    """Lightweight deterministic detector stub for fast unit tests."""

    device_info = {
        "device": "cpu",
        "device_name": "StubCPU",
        "cuda_available": False,
        "fp16_enabled": False,
        "yolo_model": "stub",
        "torch_version": "0.0",
    }

    def create_tracker(self):
        return object()

    def track_frame(self, frame_bgr: np.ndarray, tracker) -> list[TrackDetection]:
        return [
            TrackDetection(
                track_id=1,
                class_id=0,
                class_name="person",
                confidence=0.92,
                bbox_xyxy=(20, 20, 120, 200),
            )
        ]


def _make_dummy_video(path: Path, frames: int = 45, fps: float = 15.0) -> None:
    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    writer = cv2.VideoWriter(str(path), fourcc, fps, (320, 240))
    assert writer.isOpened()
    try:
        for i in range(frames):
            img = np.zeros((240, 320, 3), dtype=np.uint8)
            x = (i * 5) % 240
            cv2.rectangle(img, (x, 60), (x + 50, 160), (0, 220, 120), -1)
            cv2.putText(img, f"F{i}", (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2)
            writer.write(img)
    finally:
        writer.release()


def test_latest_slot_drops_stale_frames() -> None:
    slot: LatestSlot[int] = LatestSlot()
    for idx in range(1, 11):
        slot.put(idx)

    assert slot.dropped_count == 9
    result = slot.get_latest(0, timeout=0.1)
    assert result is not None
    seq, val = result
    assert seq == 10
    assert val == 10


def test_no_browser_consumer_does_not_inflate_dropped_frames(tmp_path: Path) -> None:
    video_path = tmp_path / "no_browser.mp4"
    _make_dummy_video(video_path, frames=20, fps=20.0)
    cfg = SourceRuntimeConfig(
        id="src-no-browser",
        name="NoBrowser",
        kind="file",
        uri=str(video_path),
        loop_file=True,
    )
    cap_worker = CaptureWorker(cfg)
    pipe = PerceptionPipeline(cfg, cap_worker, _StubDetector())
    pipe.start()
    cap_worker.start()
    try:
        time.sleep(0.8)
    finally:
        pipe.stop()
        cap_worker.stop()

    assert pipe.annotated_slot.dropped_count == 0
    assert cap_worker._frame_counter >= 5
    assert cap_worker.latest_slot.dropped_count < cap_worker._frame_counter


def test_mask_uri_credentials() -> None:
    assert (
        mask_uri_credentials("rtsp://admin:SuperSecret@10.0.0.5:554/h264")
        == "rtsp://***:***@10.0.0.5:554/h264"
    )
    assert mask_uri_credentials("rtsp://10.0.0.5:554/h264") == "rtsp://10.0.0.5:554/h264"
    assert mask_uri_credentials("0") == "0"


def test_slow_consumer_500ms_drops_intermediate_frames_without_lag(tmp_path: Path) -> None:
    video_path = tmp_path / "slow_consumer_test.mp4"
    _make_dummy_video(video_path, frames=60, fps=30.0)

    cfg = SourceRuntimeConfig(
        id="slow-test",
        name="Slow Consumer Test",
        kind="file",
        uri=str(video_path),
        enabled=True,
        frame_skip=2,
        loop_file=True,
    )
    capture = CaptureWorker(cfg)
    pipeline = PerceptionPipeline(cfg, capture, _StubDetector())  # type: ignore[arg-type]

    pipeline.start()
    capture.start()
    try:
        first = pipeline.annotated_slot.get_latest(0, timeout=3.0)
        assert first is not None
        seq1, pkt1 = first

        # Artificial 500ms consumer stall: ~15 frames should be produced while sleeping.
        time.sleep(0.55)

        second = pipeline.annotated_slot.get_latest(seq1, timeout=2.0)
        assert second is not None
        seq2, pkt2 = second

        assert seq2 - seq1 > 3, f"Expected intermediate frames dropped, got seq1={seq1}, seq2={seq2}"
        assert pkt2.frame_id - pkt1.frame_id > 3
        age_ms = int(time.time() * 1000) - pkt2.processed_wall_time_ms
        assert age_ms < 400, f"Expected fresh frame (<400ms old), got {age_ms}ms"
    finally:
        pipeline.stop()
        capture.stop()


def test_rtsp_worker_reconnects_after_disconnect() -> None:
    """Simulate an RTSP stream dropping mid-read and recovering automatically."""

    class FakeCap:
        attempts = 0

        def __init__(self, uri: str, *args) -> None:
            FakeCap.attempts += 1
            self._attempt = FakeCap.attempts
            self._reads = 0
            self._opened = self._attempt != 2  # Fail attempt #2 to test backoff retry.

        def isOpened(self) -> bool:
            return self._opened

        def set(self, prop: int, val: float) -> bool:
            return True

        def read(self):
            self._reads += 1
            # Attempt #1 drops after 3 frames; Attempt #3 stays connected.
            if self._attempt == 1 and self._reads > 3:
                return False, None
            time.sleep(0.02)
            frame = np.zeros((120, 160, 3), dtype=np.uint8)
            return True, frame

        def release(self) -> None:
            self._opened = False

    cfg = SourceRuntimeConfig(
        id="rtsp-drop-test",
        name="RTSP Drop Test",
        kind="rtsp",
        uri="rtsp://127.0.0.1:8554/mock",
        enabled=True,
    )

    with (
        patch("app.capture.worker.cv2.VideoCapture", side_effect=FakeCap),
        patch("app.capture.worker.settings.rtsp_reconnect_delays", [0.05, 0.05]),
    ):
        worker = CaptureWorker(cfg)
        worker.start()
        try:
            deadline = time.monotonic() + 4.0
            last_seq = 0
            saw_reconnect = False
            resumed_after_reconnect = False
            while time.monotonic() < deadline:
                if worker.reconnect_attempts >= 1:
                    saw_reconnect = True
                res = worker.latest_slot.get_latest(last_seq, timeout=0.1)
                if res is not None:
                    last_seq, pkt = res
                    if saw_reconnect and pkt.frame_id > 3:
                        resumed_after_reconnect = True
                        break
            assert saw_reconnect, "Worker never entered reconnect path"
            assert resumed_after_reconnect, "Worker did not resume frames after reconnect"
            assert worker.state == "connected"
        finally:
            worker.stop()


def test_api_sources_and_ws_stream(tmp_path: Path) -> None:
    video_path = tmp_path / "api_test.mp4"
    _make_dummy_video(video_path, frames=30, fps=15.0)

    with (
        patch("app.main.settings.db_path", tmp_path / "test_a.db"),
        patch("app.main.settings.thumbnails_dir", tmp_path / "thumbs"),
        patch("app.db.database.settings.db_path", tmp_path / "test_a.db"),
        TestClient(app) as client,
    ):
        # Swap detector to lightweight stub so API test doesn't depend on weights download.
        app.state.source_manager._detector = _StubDetector()

        health = client.get("/api/health")
        assert health.status_code == 200
        assert health.json()["status"] == "ok"

        created = client.post(
            "/api/sources",
            json={
                "name": "API Test Video",
                "kind": "file",
                "uri": str(video_path),
                "frame_skip": 2,
                "loop_file": True,
            },
        )
        assert created.status_code == 201
        source_id = created.json()["id"]

        with client.websocket_connect(f"/ws/sources/{source_id}/stream") as ws:
            raw = ws.receive_bytes()
            header_len = struct.unpack(">I", raw[:4])[0]
            header = json.loads(raw[4 : 4 + header_len].decode("utf-8"))
            jpeg = raw[4 + header_len :]
            assert header["frame_id"] >= 1
            assert header["active_tracks"] == 1
            assert jpeg[:2] == b"\xff\xd8"

        snap = client.get(f"/api/sources/{source_id}/snapshot")
        assert snap.status_code == 200
        assert snap.headers["content-type"] == "image/jpeg"

        deleted = client.delete(f"/api/sources/{source_id}")
        assert deleted.status_code == 204


def test_slow_webcam_read_logs_throttled_warning_and_updates_p95(caplog, monkeypatch) -> None:
    import logging
    import numpy as np
    from app.capture.manager import SourceManager, _ManagedSource
    from app.capture.worker import CaptureWorker

    class _FakeSlowWebcamCap:
        def __init__(self) -> None:
            self.calls = 0

        def isOpened(self) -> bool:
            return True

        def set(self, prop, value) -> bool:
            return True

        def get(self, prop) -> float:
            return 30.0

        def read(self):
            self.calls += 1
            if self.calls in (2, 3):
                # Trigger >500ms twice within <10s to verify throttling to 1 warning
                time.sleep(0.6)
            else:
                time.sleep(0.01)
            return True, np.zeros((240, 320, 3), dtype=np.uint8)

        def release(self) -> None:
            pass

    cfg = SourceRuntimeConfig(
        id="webcam-slow-test",
        name="Slow Webcam",
        kind="webcam",
        uri="0",
        enabled=True,
    )
    worker = CaptureWorker(cfg)
    fake_cap = _FakeSlowWebcamCap()
    monkeypatch.setattr(worker, "_open_capture", lambda: (fake_cap, 30.0, None))

    with caplog.at_level(logging.WARNING, logger="app.capture.worker"):
        worker.start()
        deadline = time.monotonic() + 5.0
        while fake_cap.calls < 5 and time.monotonic() < deadline:
            time.sleep(0.05)
        worker.stop()

    slow_warnings = [
        rec for rec in caplog.records
        if rec.levelno == logging.WARNING and "Slow cap.read()" in rec.getMessage()
    ]
    assert len(slow_warnings) == 1
    msg = slow_warnings[0].getMessage()
    assert "webcam-slow-test" in msg
    assert "ms" in msg
    assert "frame #2" in msg

    assert worker.last_read_ms is not None
    assert worker.read_ms_p95 is not None
    assert worker.read_ms_p95 >= 500.0

    mgr = SourceManager(detector=_StubDetector())
    public = mgr._to_public(_ManagedSource(config=cfg, capture=worker, pipeline=None))
    assert public.last_read_ms == worker.last_read_ms
    assert public.read_ms_p95 == worker.read_ms_p95


def test_file_capture_loop_and_stall_do_not_burst_over_source_fps(monkeypatch) -> None:
    import numpy as np
    from app.capture.worker import CaptureWorker

    class _LoopingStallingFileCap:
        def __init__(self) -> None:
            self.pos = 0
            self.total_reads = 0

        def isOpened(self) -> bool:
            return True

        def set(self, prop, value) -> bool:
            if int(prop) == 1:  # cv2.CAP_PROP_POS_FRAMES == 1
                self.pos = int(value)
            return True

        def get(self, prop) -> float:
            return 12.0

        def read(self):
            self.total_reads += 1
            # Simulate a 250ms stall on read #5 and EOF loop every 8 frames
            if self.total_reads == 5:
                time.sleep(0.25)
            if self.pos >= 8:
                return False, None
            self.pos += 1
            return True, np.zeros((120, 160, 3), dtype=np.uint8)

        def release(self) -> None:
            pass

    cfg = SourceRuntimeConfig(
        id="file-pacing-test",
        name="File Pacing Test",
        kind="file",
        uri="dummy_12fps.mp4",
        enabled=True,
        loop_file=True,
    )
    worker = CaptureWorker(cfg)
    fake_cap = _LoopingStallingFileCap()
    monkeypatch.setattr(worker, "_open_capture", lambda: (fake_cap, 12.0, None))

    emit_times: list[float] = []
    max_reported_fps = 0.0
    orig_put = worker.latest_slot.put

    def _recording_put(item) -> None:
        nonlocal max_reported_fps
        emit_times.append(item.timestamp_mono)
        max_reported_fps = max(max_reported_fps, worker.capture_fps)
        orig_put(item)

    monkeypatch.setattr(worker.latest_slot, "put", _recording_put)

    worker.start()
    deadline = time.monotonic() + 3.5
    while len(emit_times) < 26 and time.monotonic() < deadline:
        time.sleep(0.02)
    worker.stop()

    assert len(emit_times) >= 24, f"Expected >=24 frames, got {len(emit_times)}"

    intervals = [emit_times[i] - emit_times[i - 1] for i in range(1, len(emit_times))]
    min_interval = min(intervals)
    # No catch-up or loop-restart burst (<40ms for 12 FPS == 83.3ms frame interval)
    assert min_interval >= 0.04, f"Detected burst interval {min_interval * 1000:.2f} ms; intervals={intervals}"

    # Never exceed source FPS (12) + 1 = 13 frames in any 1.0s sliding window
    max_in_1s = 0
    left = 0
    for right in range(len(emit_times)):
        while emit_times[right] - emit_times[left] >= 1.0:
            left += 1
        max_in_1s = max(max_in_1s, right - left + 1)
    assert max_in_1s <= 13, f"Exceeded 13 frames in a 1.0s window: {max_in_1s}"
    assert max_reported_fps <= 14.5, f"capture_fps EMA spiked to {max_reported_fps:.2f}"
