"""Playwright E2E regression tests covering the rebuilt GodsEyE UI and product flows."""

from __future__ import annotations

import asyncio
import json
import mimetypes
import os
import re
import shutil
import socket
import subprocess
import threading
import time
import urllib.request
from pathlib import Path
from typing import Any

import pytest
import uvicorn
from playwright.sync_api import sync_playwright

from app.config import settings
from app.main import app
from app.vlm.base import (
    AI_DISCLAIMER,
    ChatContextItem,
    DetectorSummary,
    ProviderHealth,
    VLMDescriptionResult,
    VLMProvider,
    VLMQueryResult,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
FRONTEND_DIST = REPO_ROOT / "frontend" / "dist"
SAMPLE_VIDEO = REPO_ROOT / "data" / "sample_videos" / "test.mp4"


class _RegressionVLMProvider(VLMProvider):
    """Deterministic in-memory VLM provider for offline Playwright UI tests."""

    provider_name = "gemini"

    def __init__(self) -> None:
        self.qa_calls = 0
        self.fail_qa = False

    async def describe_scene(
        self,
        frame_jpeg: bytes,
        detector_summary: DetectorSummary,
        recent_events: list[dict[str, Any]],
    ) -> VLMDescriptionResult:
        return VLMDescriptionResult(
            summary=f"Tracked {detector_summary.total_tracks} object(s) in frame {detector_summary.frame_id}.",
            provider=self.provider_name,
            model="regression-stub",
            latency_ms=42,
            disclaimer=AI_DISCLAIMER,
        )

    async def answer_query(
        self,
        question: str,
        context_items: list[ChatContextItem],
        *,
        strict_retry: bool = False,
    ) -> VLMQueryResult:
        self.qa_calls += 1
        if self.fail_qa:
            raise RuntimeError("Simulated VLM 503 outage")
        cited = [context_items[0].id] if context_items else []
        return VLMQueryResult(
            answer="Person entry detected in recorded logs [E1]." if cited else "No logs.",
            cited_ids=cited,
        )

    async def health_check(self) -> ProviderHealth:
        return ProviderHealth(
            provider=self.provider_name,
            model="regression-stub",
            status="healthy",
            detail="Regression stub ready",
            key_configured=True,
        )


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _make_spa_asgi_wrapper(api_app: Any, dist_dir: Path):
    """Serve /api and /ws via FastAPI and built frontend assets via ASGI static fallback."""
    dist_resolved = dist_dir.resolve()

    async def _wrapped(scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            await api_app(scope, receive, send)
            return
        path = scope.get("path", "/")
        if path.startswith("/api") or path.startswith("/ws"):
            await api_app(scope, receive, send)
            return

        rel = path.lstrip("/") or "index.html"
        candidate = (dist_resolved / rel).resolve()
        if not str(candidate).startswith(str(dist_resolved)) or not candidate.is_file():
            candidate = dist_resolved / "index.html"

        body = candidate.read_bytes()
        ctype, _ = mimetypes.guess_type(str(candidate))
        headers = [
            (b"content-type", (ctype or "application/octet-stream").encode("ascii")),
            (b"content-length", str(len(body)).encode("ascii")),
        ]
        await send({"type": "http.response.start", "status": 200, "headers": headers})
        await send({"type": "http.response.body", "body": body})

    return _wrapped


def _api_json(method: str, url: str, body: dict[str, Any] | None = None) -> tuple[int, Any]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, timeout=15) as resp:
        raw = resp.read().decode("utf-8")
        return resp.status, json.loads(raw) if raw else None


def _ensure_frontend_dist(dist_dir: Path | None = None) -> Path:
    """Return built frontend/dist path, auto-building via npm if missing or skipping cleanly."""
    target = dist_dir or FRONTEND_DIST
    if (target / "index.html").is_file():
        return target

    if os.environ.get("GODSEYE_SKIP_DIST_BUILD") == "1":
        pytest.skip(f"frontend/dist not built ({target}) and GODSEYE_SKIP_DIST_BUILD=1")

    npm_bin = shutil.which("npm.cmd") or shutil.which("npm")
    frontend_dir = REPO_ROOT / "frontend"
    if not npm_bin or not (frontend_dir / "package.json").is_file():
        pytest.skip(f"frontend/dist not built ({target}) and npm unavailable")

    proc = subprocess.run(
        [npm_bin, "run", "build"],
        cwd=str(frontend_dir),
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0 or not (target / "index.html").is_file():
        pytest.skip(f"frontend/dist build failed (rc={proc.returncode}): {proc.stderr[-300:]}")
    return target


def test_ensure_frontend_dist_skips_when_missing_and_build_disabled(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify explicit skip reason when frontend/dist is missing and auto-build is disabled."""
    monkeypatch.setenv("GODSEYE_SKIP_DIST_BUILD", "1")
    with pytest.raises(pytest.skip.Exception, match="frontend/dist not built"):
        _ensure_frontend_dist(tmp_path / "missing_dist")


@pytest.mark.skipif(not SAMPLE_VIDEO.exists(), reason="sample video test.mp4 not found")
def test_rebuilt_ui_core_flows_and_hidden_routes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Exercise live stream, timeline, narration, events filter, chat, masking, settings, and hidden routes."""
    dist_dir = _ensure_frontend_dist()
    monkeypatch.setattr(settings, "db_path", tmp_path / "ui_reg.db")
    monkeypatch.setattr(settings, "thumbnails_dir", tmp_path / "thumbs")
    monkeypatch.setattr(settings, "vlm_interval_sec", 2.0)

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
            pytest.fail("Timed out waiting for uvicorn test server")

        stub_vlm = _RegressionVLMProvider()
        app.state.vlm_worker.provider = stub_vlm

        st, src = _api_json(
            "POST",
            f"{base_url}/api/sources",
            {
                "name": "Regression Sample Feed",
                "kind": "file",
                "uri": str(SAMPLE_VIDEO),
                "frame_skip": 1,
                "loop_video": True,
            },
        )
        assert st in (200, 201)
        _api_json("POST", f"{base_url}/api/sources/{src['id']}/start")

        # Wait until at least one event & one description are recorded
        ev_deadline = time.time() + 25.0
        while time.time() < ev_deadline:
            _, evs = _api_json("GET", f"{base_url}/api/events?limit=10")
            _, descs = _api_json("GET", f"{base_url}/api/descriptions?limit=5")
            if evs and descs:
                break
            time.sleep(0.5)
        assert evs, "Expected sample video to produce events"
        assert descs, "Expected stub VLM worker to produce scene descriptions"

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            page_errors: list[str] = []
            page.on("pageerror", lambda e: page_errors.append(str(e)))

            # 1. Live Monitor + AI narration + status pill
            page.goto(base_url, wait_until="networkidle")
            page.wait_for_selector("canvas", timeout=10000)
            body_live = page.locator("body").inner_text()
            assert "Live Monitor" in body_live
            assert "AI-generated" in body_live
            assert page.locator("[title*='Latency:']").count() >= 1
            assert re.search(r"\d+\s*(?:s|min|h)\s*ago", body_live)
            status_ind = page.get_by_test_id("runtime-status-indicator")
            assert "VLM:" in (status_ind.get_attribute("title") or "")
            assert status_ind.inner_text().strip() in ("Ready", "AI offline", "Connecting")

            # 2. Events & Search filters + Ask-the-Video (grounded, zero-LLM, degraded)
            page.goto(f"{base_url}/events", wait_until="networkidle")
            kw = page.get_by_placeholder("Search FTS5 keywords (e.g. person, bag, zone, wooden floor)...")
            kw.fill("entered")
            page.locator("form").filter(has=kw).get_by_role("button", name="Search").click()
            time.sleep(0.8)
            cards = page.locator("[id^='history-item-']")
            assert cards.count() >= 1
            for idx in range(cards.count()):
                assert "entered" in cards.nth(idx).inner_text().lower()

            ask = page.get_by_placeholder('Ask anything (e.g. "when did someone enter the room?" or "last 5 minutes")...')
            ask.fill("when did someone enter the room?")
            page.get_by_role("button", name="Ask AI").click()
            page.wait_for_selector("[data-testid='chat-citation-chip']", timeout=10000)
            assert stub_vlm.qa_calls >= 1

            # Zero-LLM non-matching query
            calls_before = stub_vlm.qa_calls
            ask.fill("when did a red car arrive?")
            page.get_by_role("button", name="Ask AI").click()
            page.wait_for_selector("text=No matching evidence found in the recorded events", timeout=10000)
            assert stub_vlm.qa_calls == calls_before

            # AI unavailable degraded fallback
            stub_vlm.fail_qa = True
            ask.fill("when did someone enter the room?")
            page.get_by_role("button", name="Ask AI").click()
            page.wait_for_selector("text=Generated from recorded events (AI unavailable)", timeout=10000)

            # 3. Sources password masking
            page.goto(f"{base_url}/sources", wait_until="networkidle")
            page.locator("form select").first.select_option("rtsp")
            page.locator("form input[type='text']").nth(0).fill("RTSP Guard")
            page.locator("form input[type='text']").nth(1).fill("rtsp://user:secretpass@127.0.0.1:8554/cam")
            with page.expect_response(lambda r: r.url.endswith("/api/sources") and r.request.method == "POST"):
                page.get_by_role("button", name="Create Source").click()
            page.wait_for_selector("text=RTSP Guard", timeout=10000)
            html = page.content()
            assert "***:***" in html
            assert "secretpass" not in html

            # 4. Settings persistence
            page.goto(f"{base_url}/settings", wait_until="networkidle")
            yolo_inp = page.locator("label", has_text="YOLO Conf").locator("xpath=..").locator("input[type='number']")
            yolo_inp.fill("0.45")
            with page.expect_response(lambda r: r.url.endswith("/api/settings") and r.request.method == "PATCH"):
                page.get_by_role("button", name="Save Settings").click()
            page.reload(wait_until="networkidle")
            assert float(page.locator("label", has_text="YOLO Conf").locator("xpath=..").locator("input[type='number']").input_value()) == 0.45

            # 5. Sidebar (4 links only), Modules navigation from Sources, & hidden /triggers
            toggle = page.get_by_label("Toggle navigation sidebar")
            if toggle.is_visible():
                toggle.click()
            sb_txt = page.locator("#app-sidebar").inner_text().lower()
            assert "modules" not in sb_txt and "triggers" not in sb_txt
            nav_texts = [
                btn.strip()
                for btn in page.locator("#app-sidebar nav button").all_inner_texts()
                if btn.strip()
            ]
            assert nav_texts == ["Live Monitor", "Events", "Sources", "Settings"]

            page.goto(f"{base_url}/triggers", wait_until="networkidle")
            assert "Live Monitor" in page.locator("h1").first.inner_text()

            page.goto(f"{base_url}/sources", wait_until="networkidle")
            _, srcs_payload = _api_json("GET", f"{base_url}/api/sources")
            rtsp_src = next(s for s in srcs_payload if s["name"] == "RTSP Guard")
            modules_btn = page.locator(f"[data-source-id='{rtsp_src['id']}']").get_by_role("button", name="Modules")
            modules_btn.wait_for(state="visible", timeout=10000)
            modules_btn.click()
            page.wait_for_selector("h1:has-text('Detection Modules')", timeout=10000)
            assert f"/modules?source={rtsp_src['id']}" in page.url
            assert page.locator("#module-source-select").input_value() == rtsp_src["id"]
            modules_body = page.locator("main").inner_text()
            for expected_mod in ("Person Counter", "Loitering Detector", "Zone Intrusion ROI"):
                assert expected_mod in modules_body

            page.goto(f"{base_url}/modules?source={rtsp_src['id']}", wait_until="networkidle")
            page.wait_for_selector("h1:has-text('Detection Modules')", timeout=10000)
            assert page.locator("#module-source-select").input_value() == rtsp_src["id"]

            assert page_errors == []
            browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=10.0)
