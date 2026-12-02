"""Step 3 Playwright test: runtime status indicator sits in non-overlapping header row without fixed overlay."""

from __future__ import annotations

import asyncio
import json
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
def test_status_indicator_not_fixed_and_zero_overlap(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    dist_dir = _ensure_frontend_dist()
    monkeypatch.setattr(settings, "db_path", tmp_path / "step3_header.db")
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
                "name": "Step3 Video",
                "kind": "file",
                "uri": str(SAMPLE_VIDEO),
                "enabled": True,
                "frame_skip": 1,
                "loop_file": True,
            },
        )
        assert st == 201

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            for width, height in [(1440, 900), (1920, 1080)]:
                ctx = browser.new_context(viewport={"width": width, "height": height})
                page = ctx.new_page()
                for route in ["/", "/events", "/sources", "/settings"]:
                    page.goto(f"{base_url}{route}", wait_until="networkidle", timeout=30000)
                    page.wait_for_timeout(400)

                    res = page.evaluate(
                        """() => {
                            const legacyFixed = document.querySelector('div.fixed.top-3.right-3');
                            const pill = document.querySelector('[data-testid="runtime-status-indicator"]');
                            if (!pill) {
                                return {
                                    legacyFixedExists: Boolean(legacyFixed),
                                    pillFound: false,
                                };
                            }
                            const pillRect = pill.getBoundingClientRect();
                            let hasFixedAncestor = false;
                            let cur = pill;
                            while (cur && cur.nodeType === 1) {
                                if (getComputedStyle(cur).position === 'fixed') {
                                    hasFixedAncestor = true;
                                }
                                cur = cur.parentElement;
                            }

                            const header = pill.closest('header');
                            const targets = Array.from(
                                document.querySelectorAll('aside, h1, h2, canvas, main a, main button, main [class*="rounded-"]')
                            );
                            const overlaps = [];
                            for (const el of targets) {
                                if (header && header.contains(el)) continue;
                                if (el === pill || el.contains(pill) || pill.contains(el)) continue;
                                const r = el.getBoundingClientRect();
                                if (r.width <= 0 || r.height <= 0) continue;
                                const ix = Math.max(0, Math.min(pillRect.right, r.right) - Math.max(pillRect.left, r.left));
                                const iy = Math.max(0, Math.min(pillRect.bottom, r.bottom) - Math.max(pillRect.top, r.top));
                                if (ix > 0.5 && iy > 0.5) {
                                    overlaps.push({
                                        tag: el.tagName.toLowerCase(),
                                        text: (el.innerText || '').slice(0, 40),
                                        area: Math.round(ix * iy),
                                    });
                                }
                            }
                            return {
                                legacyFixedExists: Boolean(legacyFixed),
                                pillFound: true,
                                hasFixedAncestor,
                                visibleText: (pill.innerText || '').trim(),
                                titleAttr: pill.getAttribute('title') || '',
                                overlaps,
                            };
                        }"""
                    )
                    assert not res["legacyFixedExists"], f"Legacy fixed top-3 right-3 still exists on {route} at {width}x{height}"
                    assert res["pillFound"], f"Missing [data-testid='runtime-status-indicator'] on {route} at {width}x{height}"
                    assert not res["hasFixedAncestor"], f"Status indicator has fixed ancestor on {route} at {width}x{height}"
                    assert res["visibleText"] in {"Ready", "AI offline", "Connecting"}, f"Unexpected text: {res['visibleText']!r}"
                    assert "VLM:" in res["titleAttr"], f"Missing VLM details in title attr: {res['titleAttr']!r}"
                    assert len(res["overlaps"]) == 0, (
                        f"Status indicator overlapped elements on {route} at {width}x{height}: {json.dumps(res['overlaps'])}"
                    )
                ctx.close()
            browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=10)
