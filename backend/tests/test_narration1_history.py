"""Step 1 Playwright regression test: Scene narration keeps last 6 current-run items without breaking layout."""

from __future__ import annotations

import asyncio
import json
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
    _api_json,
    _ensure_frontend_dist,
    _free_port,
    _make_spa_asgi_wrapper,
)


def _seed_events_and_narrations(
    db_path: Path,
    source_id: str,
    started_ms: int,
    *,
    event_count: int = 35,
    desc_count: int = 8,
) -> list[dict]:
    conn = sqlite3.connect(str(db_path))
    for i in range(event_count):
        ev_id = f"narr1-ev-{i:03d}"
        ts_ms = started_ms + i * 10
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
                "2026-12-02T12:00:00Z",
                ts_ms,
            ),
        )
        conn.execute(
            "INSERT INTO events_fts (event_id, source_id, event_type, object_class, label) VALUES (?, ?, ?, ?, ?)",
            (ev_id, source_id, "entered", "person", label),
        )

    seeded_descs: list[dict] = []
    # Pre-run stale narration older than started_ms (must NOT appear on Live Monitor)
    conn.execute(
        """
        INSERT INTO descriptions (
            id, source_id, summary, provider, model, confidence,
            detector_context_json, thumbnail_path, is_ai_generated,
            disclaimer, latency_ms, timestamp_utc, timestamp_ms
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            "narr1-pre-run",
            source_id,
            "Old pre-run narration should never show.",
            "gemini",
            "gemini-2.5-flash-lite",
            0.9,
            "{}",
            None,
            1,
            "AI-generated description; may be inaccurate.",
            700,
            "2026-12-02T11:00:00Z",
            started_ms - 60_000,
        ),
    )

    ordinals = ["one", "two", "three", "four", "five", "six", "seven", "eight"]
    for idx in range(desc_count):
        tag = ordinals[idx] if idx < len(ordinals) else str(idx + 1)
        d_id = f"narr1-desc-{idx + 1:02d}"
        ts_ms = started_ms + 500 + idx * 1000
        summary = f"Narration observation {tag} detected near the entrance. Second sentence should stay hidden."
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
                0.92,
                "{}",
                None,
                1,
                "AI-generated description; may be inaccurate.",
                450 + idx * 25,
                "2026-12-02T12:00:01Z",
                ts_ms,
            ),
        )
        conn.execute(
            "INSERT INTO descriptions_fts (description_id, source_id, provider, model, summary) VALUES (?, ?, ?, ?, ?)",
            (d_id, source_id, "gemini", "gemini-2.5-flash-lite", summary),
        )
        seeded_descs.append({"id": d_id, "tag": tag, "ts_ms": ts_ms})

    conn.commit()
    conn.close()
    return seeded_descs


@pytest.mark.skipif(not SAMPLE_VIDEO.exists(), reason="sample video test.mp4 not found")
def test_scene_narration_last_6_current_run_and_layout_fit(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    dist_dir = _ensure_frontend_dist()
    db_path = tmp_path / "narration1_step1.db"
    monkeypatch.setattr(settings, "db_path", db_path)
    monkeypatch.setattr(settings, "thumbnails_dir", tmp_path / "thumbs")
    # Slow background VLM interval so test controls exact seeded + published rows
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

        st, created = _api_json(
            "POST",
            f"{base_url}/api/sources",
            {
                "name": "Narration Source",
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

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            for width, height in [(1440, 900), (1920, 1080)]:
                ctx = browser.new_context(viewport={"width": width, "height": height})
                page = ctx.new_page()
                page.goto(f"{base_url}/", wait_until="networkidle", timeout=30000)
                page.locator("h2").filter(has_text="Scene narration").first.wait_for(state="visible", timeout=15000)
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
                page.wait_for_timeout(500)

                diag = page.evaluate(
                    """() => {
                        const h2s = Array.from(document.querySelectorAll('h2'));
                        const narH2 = h2s.find(h => /scene narration/i.test(h.textContent || ''));
                        const tlH2 = h2s.find(h => /timeline/i.test(h.textContent || ''));
                        if (!narH2 || !tlH2) return { error: 'Missing heading' };

                        const narCard = narH2.closest('div.rounded-xl') || narH2.parentElement.parentElement;
                        const narText = narCard.innerText || '';
                        const narRows = Array.from(narCard.querySelectorAll('p')).filter(p => /Narration observation/i.test(p.innerText || ''));
                        const ageSpans = Array.from(narCard.querySelectorAll('[title*="Latency:"]'));
                        const narList = narCard.querySelector('[class*="overflow-y"]');
                        const narListStyle = narList ? getComputedStyle(narList) : null;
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
                                scrollableAncestors.push({ tag: cur.tagName.toLowerCase(), clientHeight: cur.clientHeight, scrollHeight: cur.scrollHeight });
                            }
                            cur = cur.parentElement;
                        }

                        return {
                            narText,
                            rowTexts: narRows.map(r => (r.innerText || '').trim()),
                            ageCount: ageSpans.length,
                            ageTexts: ageSpans.map(s => (s.innerText || '').trim()),
                            ageMonoOk: ageSpans.every(s => (getComputedStyle(s).fontFamily || '').toLowerCase().includes('mono')),
                            aiGeneratedCount: (narText.match(/AI-generated/g) || []).length,
                            narListFound: Boolean(narList),
                            narListOverflowY: narListStyle ? narListStyle.overflowY : null,
                            narListMaxHeight: narListStyle ? parseFloat(narListStyle.maxHeight) : null,
                            docClientHeight: document.documentElement.clientHeight,
                            docScrollHeight: document.documentElement.scrollHeight,
                            tlCardCount: tlCards.length,
                            blankBelowTimeline: panelRect.bottom - tlRect.bottom,
                            videoHeight,
                            scrollableAncestors,
                        };
                    }"""
                )
                assert "error" not in diag, diag
                assert len(diag["rowTexts"]) == 6, f"Expected 6 narration rows at {width}x{height}, got {len(diag['rowTexts'])}: {diag['rowTexts']}"
                expected_order = ["eight", "seven", "six", "five", "four", "three"]
                for i, expected_word in enumerate(expected_order):
                    assert expected_word in diag["rowTexts"][i], f"Row {i} out of order at {width}x{height}: {diag['rowTexts']}"
                    assert "Second sentence should stay hidden" not in diag["rowTexts"][i]
                assert "two" not in diag["narText"].lower()
                assert "one" not in diag["narText"].lower()
                assert "Old pre-run narration" not in diag["narText"]
                assert diag["aiGeneratedCount"] == 1, f"Expected single AI-generated header label, got {diag['aiGeneratedCount']}"
                assert diag["ageCount"] == 6, f"Expected 6 Latency titles on age spans, got {diag['ageCount']}"
                assert diag["ageMonoOk"], "Age labels must use monospace font"
                for a_txt in diag["ageTexts"]:
                    assert re.search(r"^\d+\s*(?:s|m|min|h)\s*ago$", a_txt), f"Unexpected age format: {a_txt!r}"
                assert diag["narListFound"] and diag["narListOverflowY"] == "auto", f"Narration list must scroll internally: {diag}"
                assert diag["narListMaxHeight"] is not None and 120 <= diag["narListMaxHeight"] <= 230, diag
                assert diag["docScrollHeight"] <= diag["docClientHeight"] + 2, (
                    f"Page overflow at {width}x{height}: scrollHeight={diag['docScrollHeight']} > clientHeight={diag['docClientHeight']}"
                )
                assert diag["tlCardCount"] >= 30
                assert len(diag["scrollableAncestors"]) <= 1, f"Extra scrollable ancestor at {width}x{height}: {diag['scrollableAncestors']}"
                assert diag["blankBelowTimeline"] <= 24, f"Blank band below timeline at {width}x{height}: {diag['blankBelowTimeline']}"
                assert min(0.40 * height, 230) <= diag["videoHeight"] <= 0.46 * height + 1, (
                    f"Video container height out of range at {width}x{height}: {diag['videoHeight']} "
                    f"(expected between {min(0.40 * height, 230)} and {0.46 * height + 1})"
                )

                if width == 1440:
                    # Verify WS live filtering & Stop clears list
                    bus = app.state.event_bus
                    loop = bus._loop
                    assert loop is not None
                    # Publish description from other source (ignored), pre-run ts (ignored), duplicate id (ignored), valid new (prepended, slices to 6)
                    fut1 = asyncio.run_coroutine_threadsafe(
                        bus.publish("description", {
                            "id": "narr1-other-src", "source_id": "other-source-id", "summary": "Other source narration.",
                            "provider": "gemini", "model": "gemini-2.5-flash-lite", "confidence": 0.9,
                            "is_ai_generated": True, "disclaimer": "AI-generated description; may be inaccurate.",
                            "latency_ms": 500, "timestamp_utc": "2026-12-02T12:00:10Z", "timestamp_ms": started_ms + 9000,
                        }),
                        loop,
                    )
                    fut2 = asyncio.run_coroutine_threadsafe(
                        bus.publish("description", {
                            "id": "narr1-ws-prerundup", "source_id": source_id, "summary": "Stale WS narration.",
                            "provider": "gemini", "model": "gemini-2.5-flash-lite", "confidence": 0.9,
                            "is_ai_generated": True, "disclaimer": "AI-generated description; may be inaccurate.",
                            "latency_ms": 500, "timestamp_ms": started_ms - 1000,
                        }),
                        loop,
                    )
                    fut3 = asyncio.run_coroutine_threadsafe(
                        bus.publish("description", {
                            "id": "narr1-desc-08", "source_id": source_id, "summary": "Duplicate eight must be ignored.",
                            "provider": "gemini", "model": "gemini-2.5-flash-lite", "confidence": 0.9,
                            "is_ai_generated": True, "disclaimer": "AI-generated description; may be inaccurate.",
                            "latency_ms": 500, "timestamp_utc": "2026-12-02T12:00:11Z", "timestamp_ms": started_ms + 11000,
                        }),
                        loop,
                    )
                    fut4 = asyncio.run_coroutine_threadsafe(
                        bus.publish("description", {
                            "id": "narr1-ws-09", "source_id": source_id, "summary": "Narration observation nine via websocket. Hidden tail.",
                            "provider": "gemini", "model": "gemini-2.5-flash-lite", "confidence": 0.95,
                            "is_ai_generated": True, "disclaimer": "AI-generated description; may be inaccurate.",
                            "latency_ms": 333, "timestamp_utc": "2026-12-02T12:00:12Z", "timestamp_ms": started_ms + 12000,
                        }),
                        loop,
                    )
                    for fut in (fut1, fut2, fut3, fut4):
                        fut.result(timeout=5)
                    page.wait_for_function(
                        "() => (document.body.innerText || '').includes('Narration observation nine via websocket')",
                        timeout=10000,
                    )
                    ws_rows = page.evaluate(
                        """() => {
                            const h2 = Array.from(document.querySelectorAll('h2')).find(h => /scene narration/i.test(h.textContent || ''));
                            const card = h2.closest('div.rounded-xl') || h2.parentElement.parentElement;
                            return Array.from(card.querySelectorAll('p')).filter(p => /Narration observation/i.test(p.innerText || '')).map(p => (p.innerText || '').trim());
                        }"""
                    )
                    assert len(ws_rows) == 6, f"Expected 6 after WS prepend, got {ws_rows}"
                    assert "nine via websocket" in ws_rows[0]
                    assert all("three" not in r for r in ws_rows), f"6th old item 'three' should have rotated out: {ws_rows}"
                    assert "Other source narration" not in (page.locator("body").inner_text())
                    assert "Stale WS narration" not in (page.locator("body").inner_text())
                    assert "Duplicate eight must be ignored" not in (page.locator("body").inner_text())

                ctx.close()

            # Verify Stop clears Scene narration list and shows empty placeholder
            stop_ctx = browser.new_context(viewport={"width": 1440, "height": 900})
            stop_page = stop_ctx.new_page()
            stop_page.goto(f"{base_url}/", wait_until="networkidle", timeout=30000)
            stop_page.get_by_role("button", name="Stop", exact=True).click()
            stop_page.get_by_role("button", name="Start webcam", exact=True).wait_for(state="visible", timeout=15000)
            stop_page.wait_for_timeout(400)
            stop_diag = stop_page.evaluate(
                """() => {
                    const h2 = Array.from(document.querySelectorAll('h2')).find(h => /scene narration/i.test(h.textContent || ''));
                    const card = h2.closest('div.rounded-xl') || h2.parentElement.parentElement;
                    return card.innerText || '';
                }"""
            )
            assert "Waiting for scene description..." in stop_diag
            assert "Narration observation" not in stop_diag
            stop_ctx.close()
            browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=10)
