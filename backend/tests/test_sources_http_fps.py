"""Unit tests verifying HTTP/HLS stream pacing fallback in CaptureWorker."""

from __future__ import annotations

from unittest.mock import patch

import cv2

from app.capture.base import SourceRuntimeConfig
from app.capture.worker import CaptureWorker


class _FakeHttpCap:
    def __init__(self, native_fps: float) -> None:
        self._native_fps = native_fps

    def isOpened(self) -> bool:
        return True

    def set(self, prop: int, val: float) -> bool:
        return True

    def get(self, prop: int) -> float:
        if prop == cv2.CAP_PROP_FPS:
            return self._native_fps
        return 0.0

    def release(self) -> None:
        pass


def test_http_hls_stream_uses_native_fps_when_target_fps_unset() -> None:
    """HTTP/HLS streams should pace at valid CAP_PROP_FPS instead of bursting unthrottled."""
    cfg = SourceRuntimeConfig(
        id="http-hls-fps",
        name="HLS Stream",
        kind="rtsp",
        uri="http://127.0.0.1:8555/stream.m3u8",
        enabled=True,
        target_fps=None,
    )
    fake_cap = _FakeHttpCap(native_fps=30.0)
    with patch("app.capture.worker.cv2.VideoCapture", return_value=fake_cap):
        cap, fps, err = CaptureWorker(cfg)._open_capture()
    assert cap is fake_cap
    assert err is None
    assert fps == 30.0


def test_http_stream_ignores_invalid_native_fps() -> None:
    """Out-of-range CAP_PROP_FPS on HTTP streams falls back to 0.0 (unpaced)."""
    cfg = SourceRuntimeConfig(
        id="http-bad-fps",
        name="HTTP Bad FPS",
        kind="rtsp",
        uri="https://127.0.0.1:8555/stream.m3u8",
        enabled=True,
        target_fps=None,
    )
    fake_cap = _FakeHttpCap(native_fps=90000.0)
    with patch("app.capture.worker.cv2.VideoCapture", return_value=fake_cap):
        _, fps, err = CaptureWorker(cfg)._open_capture()
    assert err is None
    assert fps == 0.0


def test_rtsp_stream_keeps_unpaced_when_target_fps_none() -> None:
    """Live RTSP streams continue to pace via RTP arrival unless target_fps is explicitly set."""
    cfg = SourceRuntimeConfig(
        id="rtsp-native-fps",
        name="RTSP Stream",
        kind="rtsp",
        uri="rtsp://127.0.0.1:8554/cam1",
        enabled=True,
        target_fps=None,
    )
    fake_cap = _FakeHttpCap(native_fps=30.0)
    with patch("app.capture.worker.cv2.VideoCapture", return_value=fake_cap):
        _, fps, err = CaptureWorker(cfg)._open_capture()
    assert err is None
    assert fps == 0.0
