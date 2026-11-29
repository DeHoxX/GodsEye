"""Tests verifying capture_fps and detection_fps report 0.0 when source is not connected."""

from __future__ import annotations

from types import SimpleNamespace

from app.capture.base import SourceRuntimeConfig
from app.capture.manager import SourceManager, _ManagedSource
from app.capture.worker import CaptureWorker


def test_list_sources_zeros_fps_when_not_connected() -> None:
    """When state != 'connected', /api/sources must report 0.0 FPS instead of stale values."""
    mgr = SourceManager(detector=None)  # type: ignore[arg-type]
    cfg = SourceRuntimeConfig(
        id="src-reconn",
        name="RTSP Cam",
        kind="rtsp",
        uri="rtsp://127.0.0.1:8554/cam1",
        enabled=True,
    )
    fake_cap = SimpleNamespace(
        state="connected",
        capture_fps=45.28,
        width=1280,
        height=720,
        reconnect_attempts=0,
        last_error=None,
        last_read_ms=10.0,
        read_ms_p95=15.0,
        latest_slot=SimpleNamespace(dropped_count=0),
    )
    fake_pipe = SimpleNamespace(
        detection_fps=24.68,
        active_tracks=2,
        annotated_slot=SimpleNamespace(dropped_count=0),
    )
    mgr._sources[cfg.id] = _ManagedSource(config=cfg, capture=fake_cap, pipeline=fake_pipe)  # type: ignore[arg-type]

    connected_pub = mgr.list_sources()[0]
    assert connected_pub.capture_fps == 45.28
    assert connected_pub.detection_fps == 24.68

    for non_conn in ("reconnecting", "connecting", "error", "offline", "stopped"):
        fake_cap.state = non_conn
        pub = mgr.list_sources()[0]
        assert pub.state == non_conn
        assert pub.capture_fps == 0.0, f"Expected 0.0 capture_fps for state={non_conn}"
        assert pub.detection_fps == 0.0, f"Expected 0.0 detection_fps for state={non_conn}"


def test_worker_resets_capture_fps_on_disconnect() -> None:
    """Leaving 'connected' resets worker capture_fps so EMA does not carry stale peaks."""
    cfg = SourceRuntimeConfig(id="w1", name="W1", kind="rtsp", uri="rtsp://127.0.0.1:8554/cam1")
    w = CaptureWorker(cfg)
    w._set_state("connected", None)
    w.capture_fps = 45.28
    w._set_state("reconnecting", "Stream read failed; reconnecting")
    assert w.capture_fps == 0.0
