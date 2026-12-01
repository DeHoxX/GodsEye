"""Step 4 tests: webcam driver_props exposed for webcam only, refreshed every 30s without touching settings."""

from __future__ import annotations

import time
from pathlib import Path
from unittest.mock import patch

import cv2
import numpy as np
from fastapi.testclient import TestClient

from app.capture.base import SourceRuntimeConfig
from app.capture.worker import CaptureWorker
from app.config import settings
from app.main import app


class _StubDetector:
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

    def track_frame(self, frame_bgr, tracker):
        return []


def test_webcam_driver_props_read_once_after_open_and_every_30s_never_hot_loop(monkeypatch) -> None:
    class _FakeClock:
        def __init__(self) -> None:
            self.now = 100.0

        def monotonic(self) -> float:
            return self.now

    clock = _FakeClock()

    class _FakeStopEvent:
        def __init__(self) -> None:
            self.stopped = False

        def is_set(self) -> bool:
            return self.stopped

        def clear(self) -> None:
            self.stopped = False

        def set(self) -> None:
            self.stopped = True

        def wait(self, timeout: float | None = None) -> bool:
            return self.stopped

    class _FakeWebcamCap:
        def __init__(self) -> None:
            self.reads = 0
            self.get_calls = 0
            self.set_calls: list[tuple[int, float]] = []
            self.frame = np.zeros((240, 320, 3), dtype=np.uint8)
            self.fps = 30.0
            self.fourcc = float(cv2.VideoWriter_fourcc(*"MJPG"))
            self.exposure = -6.0
            self.auto_exposure = 0.75

        def isOpened(self) -> bool:
            return True

        def set(self, prop: int, value: float) -> bool:
            self.set_calls.append((int(prop), float(value)))
            return True

        def get(self, prop: int) -> float:
            self.get_calls += 1
            if prop == cv2.CAP_PROP_FPS:
                return self.fps
            if prop == cv2.CAP_PROP_FOURCC:
                return self.fourcc
            if prop == cv2.CAP_PROP_EXPOSURE:
                return self.exposure
            if prop == cv2.CAP_PROP_AUTO_EXPOSURE:
                return self.auto_exposure
            return 0.0

        def read(self):
            self.reads += 1
            if self.reads <= 4:
                clock.now += 1.0  # t = 101..104 (< 30s) -> must NOT re-read cap.get
            elif self.reads == 5:
                # Simulate updated driver reading once 30s elapsed
                self.exposure = -4.0
                self.fps = 15.0
                clock.now += 27.0  # t = 131 (>= 30s since t=100) -> refresh once
            else:
                clock.now += 1.0
            return True, self.frame

        def release(self) -> None:
            return

    fake_cap = _FakeWebcamCap()
    cfg = SourceRuntimeConfig(
        id="webcam-props-unit",
        name="Unit Webcam",
        kind="webcam",
        uri="0",
        enabled=True,
    )
    worker = CaptureWorker(cfg)
    fake_stop = _FakeStopEvent()
    worker._stop_event = fake_stop  # type: ignore[assignment]

    emitted = 0
    orig_put = worker.latest_slot.put

    def _count_put(pkt) -> None:
        nonlocal emitted
        emitted += 1
        orig_put(pkt)
        if emitted >= 6:
            fake_stop.stopped = True

    monkeypatch.setattr(worker, "_open_capture", lambda: (fake_cap, 0.0, None))
    monkeypatch.setattr(time, "monotonic", clock.monotonic)
    monkeypatch.setattr(worker.latest_slot, "put", _count_put)

    worker._run_loop()

    # 4 props read once after open + 4 props refreshed once at >= 30s = 8 calls total (NOT 4 * 6 = 24)
    assert fake_cap.get_calls == 8
    assert worker.driver_fps == 15.0
    assert worker.driver_fourcc == "MJPG"
    assert worker.driver_exposure == -4.0
    assert worker.driver_auto_exposure == 0.75
    # Verify no exposure / auto-exposure / fourcc / fps overrides were applied
    forbidden_props = {
        int(cv2.CAP_PROP_FPS),
        int(cv2.CAP_PROP_FOURCC),
        int(cv2.CAP_PROP_EXPOSURE),
        int(cv2.CAP_PROP_AUTO_EXPOSURE),
    }
    assert not any(p in forbidden_props for p, _ in fake_cap.set_calls)


def test_api_sources_exposes_driver_props_for_webcam_and_null_for_non_webcam(
    tmp_path: Path, monkeypatch
) -> None:
    db_path = tmp_path / "webcam_driver_api.db"
    thumb_dir = tmp_path / "thumbs"
    monkeypatch.setattr(settings, "db_path", db_path)
    monkeypatch.setattr(settings, "thumbnails_dir", thumb_dir)
    monkeypatch.setattr(settings, "vlm_interval_sec", 999.0)

    sample_video = Path(__file__).resolve().parents[2] / "data" / "sample_videos" / "test.mp4"

    class _FakeCap:
        def __init__(self, target, *args) -> None:
            self.target = target
            self.frame = np.zeros((240, 320, 3), dtype=np.uint8)
            self.opened = target == 0

        def isOpened(self) -> bool:
            return self.opened

        def set(self, prop, value) -> bool:
            return True

        def get(self, prop) -> float:
            if prop == cv2.CAP_PROP_FPS:
                return -1.0
            if prop == cv2.CAP_PROP_FOURCC:
                return float(cv2.VideoWriter_fourcc(*"YUY2"))
            if prop == cv2.CAP_PROP_EXPOSURE:
                return -6.0
            if prop == cv2.CAP_PROP_AUTO_EXPOSURE:
                return -1.0
            return 0.0

        def read(self):
            if not self.opened:
                return False, None
            time.sleep(0.02)
            return True, self.frame

        def release(self) -> None:
            self.opened = False

    with (
        patch("app.main.YoloByteTracker", return_value=_StubDetector()),
        patch("app.capture.worker.cv2.VideoCapture", side_effect=_FakeCap),
    ):
        with TestClient(app) as client:
            r_cam = client.post(
                "/api/sources",
                json={"name": "Cam 0", "kind": "webcam", "uri": "0", "enabled": True},
            )
            assert r_cam.status_code == 201
            cam_id = r_cam.json()["id"]

            r_file = client.post(
                "/api/sources",
                json={"name": "Sample Clip", "kind": "file", "uri": str(sample_video), "enabled": False},
            )
            assert r_file.status_code == 201
            file_id = r_file.json()["id"]

            r_rtsp = client.post(
                "/api/sources",
                json={"name": "RTSP Cam", "kind": "rtsp", "uri": "rtsp://127.0.0.1:8554/x", "enabled": False},
            )
            assert r_rtsp.status_code == 201
            rtsp_id = r_rtsp.json()["id"]

            deadline = time.monotonic() + 5.0
            cam_row = None
            while time.monotonic() < deadline:
                rows = client.get("/api/sources").json()
                cand = next(r for r in rows if r["id"] == cam_id)
                if cand["state"] == "connected" and cand.get("driver_fourcc") is not None:
                    cam_row = cand
                    break
                time.sleep(0.05)

            assert cam_row is not None
            assert cam_row["driver_fps"] == -1.0
            assert cam_row["driver_fourcc"] == "YUY2"
            assert cam_row["driver_exposure"] == -6.0
            assert cam_row["driver_auto_exposure"] == -1.0

            rows = client.get("/api/sources").json()
            file_row = next(r for r in rows if r["id"] == file_id)
            rtsp_row = next(r for r in rows if r["id"] == rtsp_id)
            for row in (file_row, rtsp_row):
                assert row["driver_fps"] is None
                assert row["driver_fourcc"] is None
                assert row["driver_exposure"] is None
                assert row["driver_auto_exposure"] is None
