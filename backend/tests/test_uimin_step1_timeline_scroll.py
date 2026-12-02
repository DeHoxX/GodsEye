"""Step 1 Playwright regression test: Live Event Timeline has no blank band or double vertical scroll."""

from __future__ import annotations

import asyncio
import json
import sqlite3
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


def _seed_timeline_rows(db_path: Path, source_id: str, event_count: int = 35) -> None:
    conn = sqlite3.connect(str(db_path))
    now_ms = int(time.time() * 1000)
    for i in range(event_count):
        ev_id = f"step1-ev-{i:03d}"
        ts_ms = now_ms + i * 10
        label = f"person #{(i % 4) + 1} entered scene"
        conn.execute(
            """
            INSERT INTO events (
                id, source_id, module_id, event_type, label, confidence,
                track_id, object_class, metadata_json, evidence_path,
                evidence_kind, is_ai_generated, timestamp_utc, timestamp_ms
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                ev_id,
                source_id,
                "core.event_engine",
                "entered",
                label,
                0.85,
                (i % 4) + 1,
                "person",
                "{}",
                None,
                "none",
                0,
                "2026-12-02T10:30:00Z",
                ts_ms,
            ),
        )
        conn.execute(
            "INSERT INTO events_fts (event_id, source_id, event_type, object_class, label) VALUES (?, ?, ?, ?, ?)",
            (ev_id, source_id, "entered", "person", label),
        )
    for j in range(4):
        d_id = f"step1-desc-{j:03d}"
        ts_ms = now_ms - j * 3000
        summary = "A person walks across the room near the doorway in clear lighting."
        conn.execute(
            """
            INSERT INTO descriptions (
                id, source_id, summary, provider, model, confidence,
                detector_context_json, thumbnail_path, is_ai_generated,
                disclaimer, latency_ms, timestamp_utc, timestamp_ms
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                d_id,
                source_id,
                summary,
                "gemini",
                "gemini-2.5-flash-lite",
                0.9,
                "{}",
                None,
                1,
                "AI-generated description; may be inaccurate.",
                850,
                "2026-12-02T10:30:00Z",
                ts_ms,
            ),
        )
        conn.execute(
            "INSERT INTO descriptions_fts (description_id, source_id, provider, model, summary) VALUES (?, ?, ?, ?, ?)",
            (d_id, source_id, "gemini", "gemini-2.5-flash-lite", summary),
        )
    conn.commit()
    conn.close()


@pytest.mark.skipif(not SAMPLE_VIDEO.exists(), reason="sample video test.mp4 not found")
def test_live_timeline_single_scroll_and_no_blank_band(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    dist_dir = _ensure_frontend_dist()
    db_path = tmp_path / "step1_timeline.db"
    monkeypatch.setattr(settings, "db_path", db_path)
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
                "name": "Timeline Scroll Source",
                "kind": "file",
                "uri": str(SAMPLE_VIDEO),
                "enabled": True,
                "frame_skip": 1,
                "loop_file": True,
            },
        )
        assert st == 201
        source_id = src["id"]
        # Wait until live source reaches connected state so Step 4's current-run timeline displays seeded events
        conn_deadline = time.time() + 45.0
        while time.time() < conn_deadline:
            _, srcs = _api_json("GET", f"{base_url}/api/sources")
            row = next((s for s in srcs if s["id"] == source_id), None)
            if row and row["state"] == "connected":
                break
            time.sleep(0.25)
        else:
            pytest.fail(f"Source {source_id} did not reach connected state")
        _seed_timeline_rows(db_path, source_id, event_count=35)

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            for width, height in [(1440, 900), (1920, 1080)]:
                ctx = browser.new_context(viewport={"width": width, "height": height})
                page = ctx.new_page()
                page.goto(f"{base_url}/", wait_until="networkidle", timeout=30000)
                page.locator("h2").filter(has_text="Timeline").first.wait_for(state="visible", timeout=15000)
                page.wait_for_function(
                    """() => {
                        const h2s = Array.from(document.querySelectorAll('h2'));
                        const tl = h2s.find(h => /timeline/i.test(h.textContent || ''));
                        if (!tl) return false;
                        let p = tl.parentElement;
                        while (p && p.parentElement && !p.parentElement.className.includes('grid-cols-1')) p = p.parentElement;
                        const list = p ? p.querySelector('[class*="overflow-y"]') : null;
                        return list && list.children.length >= 30;
                    }""",
                    timeout=15000,
                )
                page.wait_for_timeout(400)

                diag = page.evaluate(
                    """() => {
                        const h2s = Array.from(document.querySelectorAll('h2'));
                        const tlHeading = h2s.find(h => /timeline/i.test(h.textContent || ''));
                        if (!tlHeading) return { error: 'Timeline heading not found' };
                        let panel = tlHeading.parentElement;
                        while (panel && panel.parentElement && !panel.parentElement.className.includes('grid-cols-1')) {
                            panel = panel.parentElement;
                        }
                        const grid = panel.parentElement;
                        const scrollList = panel.querySelector('[class*="overflow-y"]');
                        if (!scrollList) return { error: 'Timeline scroll list not found' };

                        const cards = Array.from(scrollList.children);
                        const lastCard = cards.length ? cards[cards.length - 1] : null;
                        if (lastCard) {
                            scrollList.scrollTop = scrollList.scrollHeight;
                        }
                        const panelRect = panel.getBoundingClientRect();
                        const scrollRect = scrollList.getBoundingClientRect();
                        const lastCardRect = lastCard ? lastCard.getBoundingClientRect() : null;
                        const leftColRect = grid && grid.children[0] ? grid.children[0].getBoundingClientRect() : null;

                        const scrollableAncestors = [];
                        let cur = scrollList;
                        while (cur) {
                            const st = getComputedStyle(cur);
                            const isScroll =
                                (st.overflowY === 'auto' || st.overflowY === 'scroll' || cur === document.documentElement) &&
                                cur.scrollHeight > cur.clientHeight + 2;
                            if (isScroll) {
                                scrollableAncestors.push({
                                    tag: cur.tagName.toLowerCase(),
                                    clientHeight: cur.clientHeight,
                                    scrollHeight: cur.scrollHeight,
                                    overflowY: st.overflowY,
                                });
                            }
                            cur = cur.parentElement;
                        }

                        return {
                            viewport: { width: window.innerWidth, height: window.innerHeight },
                            docClientHeight: document.documentElement.clientHeight,
                            docScrollHeight: document.documentElement.scrollHeight,
                            panelBottom: panelRect.bottom,
                            scrollBottom: scrollRect.bottom,
                            lastCardBottom: lastCardRect ? lastCardRect.bottom : null,
                            leftColBottom: leftColRect ? leftColRect.bottom : null,
                            blankBelowScrollInsidePanel: panelRect.bottom - scrollRect.bottom,
                            bottomGapAfterScroll: lastCardRect ? (scrollRect.bottom - lastCardRect.bottom) : null,
                            cardCount: cards.length,
                            scrollableAncestors,
                        };
                    }"""
                )
                ctx.close()
                assert "error" not in diag, diag
                assert diag["cardCount"] >= 30, f"Expected >=30 cards at {width}x{height}, got {diag}"
                assert len(diag["scrollableAncestors"]) <= 1, (
                    f"Double vertical scrollbars at {width}x{height}: {json.dumps(diag['scrollableAncestors'])}"
                )
                assert diag["blankBelowScrollInsidePanel"] <= 24, (
                    f"Blank region inside timeline panel at {width}x{height}: {diag['blankBelowScrollInsidePanel']}px"
                )
                assert diag["bottomGapAfterScroll"] is not None and abs(diag["bottomGapAfterScroll"]) <= 24, (
                    f"Last card does not reach bottom of scroll container at {width}x{height}: {diag['bottomGapAfterScroll']}px"
                )
                assert diag["panelBottom"] <= diag["docClientHeight"] + 2, (
                    f"Timeline panel overflows viewport height at {width}x{height}: {diag['panelBottom']} > {diag['docClientHeight']}"
                )
            browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=10)
