"""Step 3 Playwright test: Sources page shows dashes instead of zero metrics when stopped."""

from __future__ import annotations

import asyncio
import re
import threading
import time
from pathlib import Path

import pytest
import uvicorn
from playwright.sync_api import sync_playwright

from app.config import settings
from app.main import app
from tests.test_ui_polish_playwright import (
    SAMPLE_VIDEO,
    _api_json,
    _ensure_frontend_dist,
    _free_port,
    _make_spa_asgi_wrapper,
)


@pytest.mark.skipif(not SAMPLE_VIDEO.exists(), reason="sample video test.mp4 not found")
def test_sources_stopped_metrics_display_dashes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    dist_dir = _ensure_frontend_dist()
    monkeypatch.setattr(settings, "db_path", tmp_path / "narration1_step3.db")
    monkeypatch.setattr(settings, "thumbnails_dir", tmp_path / "thumbs")
    monkeypatch.setattr(settings, "vlm_interval_sec", 300.0)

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

        st_live, live_src = _api_json(
            "POST",
            f"{base_url}/api/sources",
            {
                "name": "Live File Source",
                "kind": "file",
                "uri": str(SAMPLE_VIDEO),
                "enabled": True,
                "frame_skip": 1,
                "loop_file": True,
            },
        )
        assert st_live == 201
        live_id = live_src["id"]

        st_stop, stop_src = _api_json(
            "POST",
            f"{base_url}/api/sources",
            {
                "name": "Stopped Camera Source",
                "kind": "rtsp",
                "uri": "rtsp://127.0.0.1:8554/stopped_cam",
                "enabled": False,
                "frame_skip": 1,
                "loop_file": False,
            },
        )
        assert st_stop == 201
        stop_id = stop_src["id"]

        conn_deadline = time.time() + 45.0
        while time.time() < conn_deadline:
            _, srcs = _api_json("GET", f"{base_url}/api/sources")
            row = next((s for s in srcs if s["id"] == live_id), None)
            if row and row["state"] == "connected":
                break
            time.sleep(0.25)
        else:
            pytest.fail(f"Live source {live_id} did not reach connected state")

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            ctx = browser.new_context(viewport={"width": 1440, "height": 900})
            page = ctx.new_page()
            page.goto(f"{base_url}/sources", wait_until="networkidle", timeout=30000)

            stopped_card = page.locator(f"[data-source-id='{stop_id}']")
            stopped_card.wait_for(state="visible", timeout=15000)
            stopped_text = stopped_card.inner_text()

            assert "Cap: –" in stopped_text, f"Expected 'Cap: –' in stopped source card, got: {stopped_text!r}"
            assert "Det: –" in stopped_text, f"Expected 'Det: –' in stopped source card, got: {stopped_text!r}"
            assert "Tracks: –" in stopped_text, f"Expected 'Tracks: –' in stopped source card, got: {stopped_text!r}"
            assert "Cap: 0.0 fps" not in stopped_text
            assert "Det: 0.0 fps" not in stopped_text
            assert not re.search(r"Tracks:\s+0\b", stopped_text)

            live_card = page.locator(f"[data-source-id='{live_id}']")
            live_card.wait_for(state="visible", timeout=15000)
            live_text = live_card.inner_text()

            assert re.search(r"Cap:\s+\d+\.\d+\s+fps", live_text), f"Expected numeric Cap fps on live card: {live_text!r}"
            assert re.search(r"Det:\s+\d+\.\d+\s+fps", live_text), f"Expected numeric Det fps on live card: {live_text!r}"
            assert re.search(r"Tracks:\s+\d+", live_text), f"Expected numeric Tracks on live card: {live_text!r}"
            assert "Cap: –" not in live_text
            assert "Det: –" not in live_text
            assert "Tracks: –" not in live_text

            ctx.close()
            browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=10)
