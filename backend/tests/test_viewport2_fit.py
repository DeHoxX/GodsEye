"""Step 2 Playwright regression tests: Live Monitor fits viewports cleanly without html scrollbar."""

from __future__ import annotations

import asyncio
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Iterator

import pytest
import uvicorn
from playwright.sync_api import sync_playwright

from app.config import settings
from app.main import app
from tests.test_narration1_history import _seed_events_and_narrations
from tests.test_ui_polish_playwright import (
    SAMPLE_VIDEO,
    _api_json,
    _ensure_frontend_dist,
    _free_port,
    _make_spa_asgi_wrapper,
)

VIEWPORTS = [
    (1920, 950),
    (1536, 730),
    (1440, 780),
    (1366, 768),
    (1280, 720),
    (1440, 900),
    (1920, 1080),
]


@pytest.fixture(scope="module")
def viewport2_server(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    if not SAMPLE_VIDEO.exists():
        pytest.skip("sample video test.mp4 not found")

    tmp_path = tmp_path_factory.mktemp("viewport2_fit")
    dist_dir = _ensure_frontend_dist()
    db_path = tmp_path / "viewport2_fit.db"

    mp = pytest.MonkeyPatch()
    mp.setattr(settings, "db_path", db_path)
    mp.setattr(settings, "thumbnails_dir", tmp_path / "thumbs")
    mp.setattr(settings, "vlm_interval_sec", 300.0)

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
            pytest.fail("Timed out waiting for Viewport 2 test server")

        st, created = _api_json(
            "POST",
            f"{base_url}/api/sources",
            {
                "name": "Viewport 2 Source",
                "kind": "file",
                "uri": str(SAMPLE_VIDEO),
                "enabled": True,
                "frame_skip": 1,
                "loop_file": True,
            },
        )
        assert st == 201
        source_id = created["id"]

        conn_deadline = time.time() + 45.0
        started_ms: int | None = None
        while time.time() < conn_deadline:
            _, srcs = _api_json("GET", f"{base_url}/api/sources")
            row = next((s for s in srcs if s["id"] == source_id), None)
            if row and row["state"] == "connected" and row.get("started_at"):
                started_ms = int(datetime.fromisoformat(row["started_at"].replace("Z", "+00:00")).timestamp() * 1000)
                break
            time.sleep(0.25)
        assert started_ms is not None, f"Source {source_id} did not reach connected state"

        _seed_events_and_narrations(db_path, source_id, started_ms, event_count=35, desc_count=8)
        yield base_url
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        mp.undo()


@pytest.mark.parametrize("width,height", VIEWPORTS, ids=[f"{w}x{h}" for w, h in VIEWPORTS])
def test_live_monitor_fits_viewport(viewport2_server: str, width: int, height: int) -> None:
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx = browser.new_context(viewport={"width": width, "height": height})
        try:
            page = ctx.new_page()
            page.goto(f"{viewport2_server}/", wait_until="networkidle", timeout=30000)
            page.locator("canvas").wait_for(state="visible", timeout=20000)
            page.wait_for_function(
                "() => { const c = document.querySelector('canvas'); return c && c.width > 300 && c.height > 150; }",
                timeout=20000,
            )
            page.wait_for_function(
                """() => {
                    const h2s = Array.from(document.querySelectorAll('h2'));
                    const tl = h2s.find(h => /timeline/i.test(h.textContent || ''));
                    if (!tl) return false;
                    let pn = tl.parentElement;
                    while (pn && pn.parentElement && !pn.parentElement.className.includes('grid-cols-1')) pn = pn.parentElement;
                    const list = pn ? pn.querySelector('[class*="overflow-y"]') : null;
                    return list && list.children.length >= 30;
                }""",
                timeout=15000,
            )
            page.wait_for_timeout(400)

            diag = page.evaluate(
                """() => {
                    const h2s = Array.from(document.querySelectorAll('h2'));
                    const narH2 = h2s.find(h => /scene narration/i.test(h.textContent || ''));
                    const tlH2 = h2s.find(h => /timeline/i.test(h.textContent || ''));
                    if (!narH2 || !tlH2) return { error: 'Missing heading' };

                    const narCard = narH2.closest('div.rounded-xl') || narH2.parentElement.parentElement;
                    const narList = narCard.querySelector('[class*="overflow-y"]');
                    const narRows = narList ? narList.querySelectorAll('p').length : 0;

                    const canvasEl = document.querySelector('canvas');
                    const videoBox = canvasEl ? canvasEl.parentElement : null;
                    const videoHeight = videoBox ? videoBox.getBoundingClientRect().height : 0;

                    let tlPanel = tlH2.parentElement;
                    while (tlPanel && tlPanel.parentElement && !tlPanel.parentElement.className.includes('grid-cols-1')) {
                        tlPanel = tlPanel.parentElement;
                    }
                    const tlScroll = tlPanel.querySelector('[class*="overflow-y"]');
                    const tlCards = Array.from(tlScroll.children);
                    if (tlCards.length) tlScroll.scrollTop = tlScroll.scrollHeight;
                    const panelRect = tlPanel.getBoundingClientRect();
                    const tlRect = tlScroll.getBoundingClientRect();

                    const scrollableAncestors = [];
                    let cur = tlScroll;
                    while (cur) {
                        const st = getComputedStyle(cur);
                        if ((st.overflowY === 'auto' || st.overflowY === 'scroll' || cur === document.documentElement) && cur.scrollHeight > cur.clientHeight + 2) {
                            scrollableAncestors.push({
                                tag: cur.tagName.toLowerCase(),
                                clientHeight: cur.clientHeight,
                                scrollHeight: cur.scrollHeight,
                            });
                        }
                        cur = cur.parentElement;
                    }

                    return {
                        docClientHeight: document.documentElement.clientHeight,
                        docScrollHeight: document.documentElement.scrollHeight,
                        narRows,
                        videoHeight,
                        blankBelowTimeline: panelRect.bottom - tlRect.bottom,
                        scrollableAncestors,
                    };
                }"""
            )
            assert "error" not in diag, diag
            assert diag["docScrollHeight"] <= diag["docClientHeight"] + 2, (
                f"Page overflow at {width}x{height}: scrollHeight={diag['docScrollHeight']} > clientHeight={diag['docClientHeight']}"
            )
            assert len(diag["scrollableAncestors"]) == 1, (
                f"Expected 1 scrollable ancestor for timeline at {width}x{height}, got {diag['scrollableAncestors']}"
            )
            assert diag["blankBelowTimeline"] <= 24, (
                f"Blank band below timeline at {width}x{height}: {diag['blankBelowTimeline']}"
            )
            assert diag["narRows"] == 6, f"Expected 6 narration rows at {width}x{height}, got {diag['narRows']}"
            assert diag["videoHeight"] >= 230, (
                f"Video height too small at {width}x{height}: {diag['videoHeight']} < 230"
            )
        finally:
            ctx.close()
            browser.close()
