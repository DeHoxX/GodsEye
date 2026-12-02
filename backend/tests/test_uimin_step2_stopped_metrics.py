"""Step 2 tests: stopped/disconnected sources clear stale metrics in backend API and show '–' in Live Monitor."""

from __future__ import annotations

import asyncio
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
import uvicorn
from playwright.sync_api import sync_playwright

from app.capture.base import SourceRuntimeConfig
from app.capture.manager import SourceManager, _ManagedSource
from app.config import settings
from app.main import app
from tests.test_ui_polish_playwright import (
    SAMPLE_VIDEO,
    _api_json,
    _ensure_frontend_dist,
    _free_port,
    _make_spa_asgi_wrapper,
)


def test_manager_zeros_all_running_metrics_when_not_connected() -> None:
    """When state != 'connected', SourceManager must zero FPS, active_tracks, and dropped_frames."""
    mgr = SourceManager(detector=None)  # type: ignore[arg-type]
    cfg = SourceRuntimeConfig(
        id="src-step2",
        name="Cam Step2",
        kind="rtsp",
        uri="rtsp://127.0.0.1:8554/cam1",
        enabled=True,
    )
    fake_cap = SimpleNamespace(
        state="connected",
        capture_fps=14.5,
        width=768,
        height=432,
        reconnect_attempts=0,
        last_error=None,
        last_read_ms=8.0,
        read_ms_p95=12.0,
        latest_slot=SimpleNamespace(dropped_count=7),
    )
    fake_pipe = SimpleNamespace(
        detection_fps=14.2,
        active_tracks=3,
        annotated_slot=SimpleNamespace(dropped_count=5),
    )
    mgr._sources[cfg.id] = _ManagedSource(config=cfg, capture=fake_cap, pipeline=fake_pipe)  # type: ignore[arg-type]

    conn_pub = mgr.list_sources()[0]
    assert conn_pub.active_tracks == 3
    assert conn_pub.dropped_frames == 12

    for non_conn in ("stopped", "reconnecting", "error", "connecting", "offline"):
        fake_cap.state = non_conn
        pub = mgr.list_sources()[0]
        assert pub.capture_fps == 0.0
        assert pub.detection_fps == 0.0
        assert pub.active_tracks == 0, f"Stale active_tracks for state={non_conn}: {pub.active_tracks}"
        assert pub.dropped_frames == 0, f"Stale dropped_frames for state={non_conn}: {pub.dropped_frames}"


@pytest.mark.skipif(not SAMPLE_VIDEO.exists(), reason="sample video test.mp4 not found")
def test_live_monitor_shows_dash_when_stopped_never_stale_ws(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """After stopping a running stream, Live Monitor telemetry tiles must show '–' instead of cached WS stats."""
    dist_dir = _ensure_frontend_dist()
    monkeypatch.setattr(settings, "db_path", tmp_path / "step2_stopped.db")
    monkeypatch.setattr(settings, "thumbnails_dir", tmp_path / "thumbs")

    port = _free_port()
    base_url = f"http://127.0.0.1:{port}"
    wrapped_app = _make_spa_asgi_wrapper(app, dist_dir)
    config = uvicorn.Config(wrapped_app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=lambda: asyncio.run(server.serve()), daemon=True)
    thread.start()

    try:
        deadline = time.time() + 30.0
        while time.time() < deadline:
            try:
                st, _ = _api_json("GET", f"{base_url}/api/health")
                if st == 200:
                    break
            except Exception:
                pass
            time.sleep(0.25)
        else:
            pytest.fail("Timed out waiting for test server")

        st, src = _api_json(
            "POST",
            f"{base_url}/api/sources",
            {
                "name": "Step2 Video",
                "kind": "file",
                "uri": str(SAMPLE_VIDEO),
                "enabled": True,
                "frame_skip": 1,
                "loop_file": True,
            },
        )
        assert st == 201
        source_id = src["id"]

        conn_deadline = time.time() + 45.0
        while time.time() < conn_deadline:
            _, srcs = _api_json("GET", f"{base_url}/api/sources")
            row = next((s for s in srcs if s["id"] == source_id), None)
            if row and row.get("state") == "connected":
                break
            time.sleep(0.25)
        else:
            pytest.fail(f"Source {source_id} did not reach connected state")

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            ctx = browser.new_context(viewport={"width": 1440, "height": 900})
            page = ctx.new_page()
            page.goto(f"{base_url}/", wait_until="networkidle", timeout=30000)
            page.locator("canvas").wait_for(state="visible", timeout=30000)
            page.wait_for_function(
                "() => { const c = document.querySelector('canvas'); return c && c.width > 300; }",
                timeout=20000,
            )

            # Wait until WebSocket frame header updates Capture FPS > 0 on the telemetry strip
            page.wait_for_function(
                """() => {
                    const labels = Array.from(document.querySelectorAll('div, span'));
                    const capEl = labels.find(el => /^Capture FPS$/i.test((el.textContent || '').trim()));
                    if (!capEl || !capEl.parentElement) return false;
                    const txt = capEl.parentElement.innerText || '';
                    return /\\d+\\.\\d+/.test(txt) && !txt.includes('0.0');
                }""",
                timeout=20000,
            )

            # Click Stop and confirm UI telemetry shows '–' and API returns 0/stopped
            page.get_by_role("button", name="Stop", exact=True).click()
            page.get_by_role("button", name="Start webcam", exact=True).wait_for(state="visible", timeout=15000)
            page.wait_for_timeout(600)

            tiles = page.evaluate(
                """() => {
                    const want = ['Capture FPS', 'Detection FPS', 'Active Tracks', 'Dropped Frames'];
                    const els = Array.from(document.querySelectorAll('div, span'));
                    const out = {};
                    for (const w of want) {
                        const lbl = els.find(el => new RegExp('^' + w + '$', 'i').test((el.textContent || '').trim()) && el.children.length === 0);
                        if (!lbl || !lbl.parentElement) {
                            out[w] = null;
                        } else {
                            const valEl = lbl.nextElementSibling;
                            out[w] = valEl ? (valEl.textContent || '').trim() : lbl.parentElement.innerText.trim();
                        }
                    }
                    return out;
                }"""
            )
            ctx.close()
            browser.close()

        _, api_sources = _api_json("GET", f"{base_url}/api/sources")
        stopped_row = next(s for s in api_sources if s["id"] == source_id)
        assert stopped_row["state"] == "stopped"
        assert stopped_row["capture_fps"] == 0.0
        assert stopped_row["detection_fps"] == 0.0
        assert stopped_row["active_tracks"] == 0
        assert stopped_row["dropped_frames"] == 0

        for label, val in tiles.items():
            assert val == "–", f"Expected '–' for {label} when stopped, got {val!r} (all={tiles})"
    finally:
        server.should_exit = True
        thread.join(timeout=10)
