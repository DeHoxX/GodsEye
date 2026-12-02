"""Step 4 tests: started_at on /api/sources, current-run Live Monitor timeline filtering, and minimal content."""

from __future__ import annotations

import asyncio
import re
import sqlite3
import threading
import time
from datetime import datetime
from pathlib import Path

import pytest
import uvicorn
from playwright.sync_api import sync_playwright

from app.config import settings
from app.main import app
from tests.test_ui_polish_playwright import (
    SAMPLE_VIDEO,
    _RegressionVLMProvider,
    _api_json,
    _ensure_frontend_dist,
    _free_port,
    _make_spa_asgi_wrapper,
)


@pytest.mark.skipif(not SAMPLE_VIDEO.exists(), reason="sample video test.mp4 not found")
def test_sources_api_exposes_started_at_while_running_and_clears_on_stop(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "db_path", tmp_path / "step4_api.db")
    monkeypatch.setattr(settings, "thumbnails_dir", tmp_path / "thumbs")

    port = _free_port()
    base_url = f"http://127.0.0.1:{port}"
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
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
            pytest.fail("Timed out waiting for API server")

        st, created = _api_json(
            "POST",
            f"{base_url}/api/sources",
            {
                "name": "Step4 StartedAt",
                "kind": "file",
                "uri": str(SAMPLE_VIDEO),
                "enabled": True,
                "frame_skip": 1,
                "loop_file": True,
            },
        )
        assert st == 201
        assert created.get("started_at"), f"Expected started_at after start, got {created}"
        first_started = created["started_at"]

        time.sleep(0.1)
        st, stopped = _api_json("POST", f"{base_url}/api/sources/{created['id']}/stop")
        assert st == 200
        assert stopped.get("started_at") is None

        time.sleep(0.1)
        st, restarted = _api_json("POST", f"{base_url}/api/sources/{created['id']}/start")
        assert st == 200
        assert restarted.get("started_at")
        assert restarted["started_at"] >= first_started
    finally:
        server.should_exit = True
        thread.join(timeout=10)


@pytest.mark.skipif(not SAMPLE_VIDEO.exists(), reason="sample video test.mp4 not found")
def test_live_monitor_current_run_filtering_and_minimal_content(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    dist_dir = _ensure_frontend_dist()
    db_path = tmp_path / "step4_live_min.db"
    monkeypatch.setattr(settings, "db_path", db_path)
    monkeypatch.setattr(settings, "thumbnails_dir", tmp_path / "thumbs")
    monkeypatch.setattr(settings, "vlm_interval_sec", 1.5)

    port = _free_port()
    base_url = f"http://127.0.0.1:{port}"
    wrapped_app = _make_spa_asgi_wrapper(app, dist_dir)
    server = uvicorn.Server(uvicorn.Config(wrapped_app, host="127.0.0.1", port=port, log_level="warning"))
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
            pytest.fail("Timed out waiting for server")

        app.state.vlm_worker.provider = _RegressionVLMProvider()

        st, created = _api_json(
            "POST",
            f"{base_url}/api/sources",
            {
                "name": "Step4 Live Stream",
                "kind": "file",
                "uri": str(SAMPLE_VIDEO),
                "enabled": True,
                "frame_skip": 1,
                "loop_file": True,
            },
        )
        assert st == 201
        source_id = created["id"]
        assert created.get("started_at")
        started_ms = int(datetime.fromisoformat(created["started_at"].replace("Z", "+00:00")).timestamp() * 1000)

        # Insert an old pre-run event for the SAME source into SQLite (60s before started_at)
        old_ms = started_ms - 60_000
        conn = sqlite3.connect(str(db_path))
        conn.execute(
            """
            INSERT INTO events (
                id, source_id, module_id, event_type, label, confidence,
                track_id, object_class, metadata_json, evidence_path,
                evidence_kind, is_ai_generated, timestamp_utc, timestamp_ms
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "old-pre-run-ev",
                source_id,
                "core.event_engine",
                "entered",
                "pre-run stale old event",
                0.91,
                99,
                "person",
                "{}",
                None,
                "none",
                0,
                "2026-12-01T00:00:00Z",
                old_ms,
            ),
        )
        conn.execute(
            "INSERT INTO events_fts (event_id, source_id, event_type, object_class, label) VALUES (?, ?, ?, ?, ?)",
            ("old-pre-run-ev", source_id, "entered", "person", "pre-run stale old event"),
        )
        conn.commit()
        conn.close()

        # Wait for live current-run events + stub VLM description
        ev_deadline = time.time() + 25.0
        while time.time() < ev_deadline:
            _, evs = _api_json("GET", f"{base_url}/api/events?from_ts_ms={started_ms}&limit=10")
            _, descs = _api_json("GET", f"{base_url}/api/descriptions?limit=5")
            if evs and descs:
                break
            time.sleep(0.4)
        assert evs and descs, "Expected live events and descriptions"

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            page.goto(f"{base_url}/", wait_until="networkidle", timeout=30000)
            page.locator("canvas").wait_for(state="visible", timeout=15000)
            page.wait_for_timeout(800)

            body = page.locator("body").inner_text()
            assert "pre-run stale old event" not in body, "Pre-run event must not appear in Live Monitor timeline"
            assert "core.event_engine" not in body
            assert "Recent Scene Notes" not in body
            assert "WS Binary Live" not in body
            assert "WS Idle" not in body
            assert "AI-generated" in body
            assert re.search(r"\d+\s*(?:s|min|h)\s*ago", body)
            assert "Latency:" not in body
            assert page.locator("[title*='Latency:']").count() >= 1
            assert ("Person entered" in body) or ("Count changed" in body), f"Expected plain-language event title in: {body}"

            # Events page must still display the historical pre-run event
            page.goto(f"{base_url}/events", wait_until="networkidle", timeout=30000)
            page.wait_for_timeout(500)
            assert "pre-run stale old event" in page.locator("body").inner_text()

            # Stop the stream -> Live Monitor timeline clears to "No events yet" and stopped status is shown
            page.goto(f"{base_url}/", wait_until="networkidle", timeout=30000)
            page.get_by_role("button", name="Stop", exact=True).click()
            page.get_by_role("button", name="Start webcam", exact=True).wait_for(state="visible", timeout=15000)
            page.wait_for_timeout(500)
            stopped_body = page.locator("body").inner_text()
            assert "No events yet" in stopped_body
            assert "Stopped" in stopped_body

            browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=10)
