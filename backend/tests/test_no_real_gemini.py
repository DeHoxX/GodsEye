"""Step 2 regression test: default test settings must never issue real Gemini HTTP requests."""

from __future__ import annotations

import asyncio
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx
import pytest
import uvicorn
from google.genai import errors as genai_errors
from google.genai._api_client import BaseApiClient

from app.config import settings
from app.main import app
from tests.test_narration1_history import _seed_events_and_narrations
from tests.test_ui_polish_playwright import SAMPLE_VIDEO, _api_json, _free_port


def test_default_settings_make_zero_real_gemini_requests(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Boot app with default Gemini settings + connected source + chat query; assert zero network transport calls."""
    if not SAMPLE_VIDEO.exists():
        pytest.skip("sample video test.mp4 not found")

    attempted_requests: list[tuple[str, str]] = []

    def _safe_url(raw_url: str) -> str:
        parts = urlsplit(raw_url)
        if parts.scheme and parts.netloc:
            return f"{parts.scheme}://{parts.netloc}{parts.path}"
        return parts.path or raw_url.split("?", 1)[0]

    def _blocked_error(url: str) -> genai_errors.ClientError:
        return genai_errors.ClientError(
            429,
            {
                "error": {
                    "code": 429,
                    "message": f"Blocked real Gemini transport request in test: {_safe_url(url)}",
                    "status": "RESOURCE_EXHAUSTED",
                }
            },
        )

    async def _spy_async_request_once(
        self: BaseApiClient,
        http_request: Any,
        stream: bool = False,
        *,
        implicit_retry: bool = True,
    ) -> Any:
        url = _safe_url(str(getattr(http_request, "url", "")))
        method = str(getattr(http_request, "method", "POST"))
        attempted_requests.append((method, url))
        raise _blocked_error(url)

    def _spy_sync_request_once(
        self: BaseApiClient,
        http_request: Any,
        stream: bool = False,
    ) -> Any:
        url = _safe_url(str(getattr(http_request, "url", "")))
        method = str(getattr(http_request, "method", "POST"))
        attempted_requests.append((method, url))
        raise _blocked_error(url)

    orig_httpx_async_send = httpx.AsyncClient.send
    orig_httpx_sync_send = httpx.Client.send

    async def _spy_httpx_async_send(
        self: httpx.AsyncClient, request: httpx.Request, *args: Any, **kwargs: Any
    ) -> httpx.Response:
        url_str = _safe_url(str(request.url))
        if "127.0.0.1" not in url_str and "localhost" not in url_str:
            attempted_requests.append((request.method, url_str))
            raise httpx.ConnectError(f"Blocked outbound HTTPX request: {url_str}", request=request)
        return await orig_httpx_async_send(self, request, *args, **kwargs)

    def _spy_httpx_sync_send(
        self: httpx.Client, request: httpx.Request, *args: Any, **kwargs: Any
    ) -> httpx.Response:
        url_str = _safe_url(str(request.url))
        if "127.0.0.1" not in url_str and "localhost" not in url_str:
            attempted_requests.append((request.method, url_str))
            raise httpx.ConnectError(f"Blocked outbound HTTPX request: {url_str}", request=request)
        return orig_httpx_sync_send(self, request, *args, **kwargs)

    monkeypatch.setattr(BaseApiClient, "_async_request_once", _spy_async_request_once)
    monkeypatch.setattr(BaseApiClient, "_request_once", _spy_sync_request_once)
    monkeypatch.setattr(httpx.AsyncClient, "send", _spy_httpx_async_send)
    monkeypatch.setattr(httpx.Client, "send", _spy_httpx_sync_send)

    db_path = tmp_path / "quota1_no_real.db"
    monkeypatch.setattr(settings, "db_path", db_path)
    monkeypatch.setattr(settings, "thumbnails_dir", tmp_path / "thumbs")
    monkeypatch.setattr(settings, "vlm_interval_sec", 0.5)
    assert settings.vlm_provider == "gemini"

    port = _free_port()
    base_url = f"http://127.0.0.1:{port}"
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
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
            pytest.fail("Timed out waiting for test server health")

        st, created = _api_json(
            "POST",
            f"{base_url}/api/sources",
            {
                "name": "Quota1 Source",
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
                started_ms = int(
                    datetime.fromisoformat(row["started_at"].replace("Z", "+00:00")).timestamp() * 1000
                )
                break
            time.sleep(0.25)
        assert started_ms is not None, "File source did not connect in time"

        _seed_events_and_narrations(db_path, source_id, started_ms, event_count=2, desc_count=1)
        time.sleep(1.5)

        chat_st, _ = _api_json(
            "POST",
            f"{base_url}/api/chat/ask",
            {"question": "Who entered the scene?", "source_id": source_id},
        )
        assert chat_st == 200
    finally:
        server.should_exit = True
        thread.join(timeout=10.0)

    assert attempted_requests == [], (
        f"Default test settings attempted real Gemini HTTP requests: {attempted_requests}"
    )
