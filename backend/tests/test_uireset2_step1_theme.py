"""UI Reset 2 Step 1: verify theme defaults, persistence across reload, pre-React DOM class, and body bg across all 4 pages."""

from __future__ import annotations

import asyncio
import threading
import time
import urllib.request
from pathlib import Path

import pytest
import uvicorn
from playwright.sync_api import sync_playwright

from app.config import settings
from app.main import app
from tests.test_ui_polish_playwright import (
    _ensure_frontend_dist,
    _free_port,
    _make_spa_asgi_wrapper,
)

INIT_SNAPSHOT_JS = """
(() => {
  window.__preReactThemeSnap = null;
  window.__domLoadedThemeSnap = null;
  document.addEventListener("readystatechange", () => {
    if (document.readyState === "interactive" && !window.__preReactThemeSnap) {
      const rootEl = document.getElementById("root");
      window.__preReactThemeSnap = {
        className: document.documentElement.className,
        hasDark: document.documentElement.classList.contains("dark"),
        hasLight: document.documentElement.classList.contains("light"),
        rootEmpty: !rootEl || rootEl.childElementCount === 0,
      };
    }
  });
  window.addEventListener("DOMContentLoaded", () => {
    window.__domLoadedThemeSnap = {
      className: document.documentElement.className,
      hasDark: document.documentElement.classList.contains("dark"),
      hasLight: document.documentElement.classList.contains("light"),
    };
  });
})();
"""


def test_theme_toggle_dark_light_persistence_and_no_flash_all_pages(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dist_dir = _ensure_frontend_dist()
    monkeypatch.setattr(settings, "db_path", tmp_path / "theme_step1.db")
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
                with urllib.request.urlopen(f"{base_url}/api/health", timeout=5) as resp:
                    if resp.status == 200:
                        break
            except Exception:
                pass
            time.sleep(0.25)
        else:
            pytest.fail("Timed out waiting for uvicorn test server")

        routes = ["/", "/events", "/sources", "/settings"]
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            for route in routes:
                context = browser.new_context(viewport={"width": 1440, "height": 900})
                page = context.new_page()
                page.add_init_script(INIT_SNAPSHOT_JS)

                page.goto(f"{base_url}{route}", wait_until="networkidle", timeout=30000)
                page.locator('button[aria-label="Switch to light theme"]').wait_for(
                    state="visible", timeout=15000
                )

                # Empty localStorage -> dark before React mount, at DOMContentLoaded, and live
                pre_snap = page.evaluate("() => window.__preReactThemeSnap")
                dom_snap = page.evaluate("() => window.__domLoadedThemeSnap")
                assert pre_snap is not None and pre_snap["rootEmpty"] is True
                assert pre_snap["hasDark"] is True and pre_snap["hasLight"] is False
                assert dom_snap is not None and dom_snap["hasDark"] is True and dom_snap["hasLight"] is False

                state = page.evaluate(
                    """() => ({
                        hasDark: document.documentElement.classList.contains("dark"),
                        hasLight: document.documentElement.classList.contains("light"),
                        stored: localStorage.getItem("arch-theme"),
                        bodyBg: getComputedStyle(document.body).backgroundColor,
                    })"""
                )
                assert state["hasDark"] is True
                assert state["hasLight"] is False
                assert state["stored"] is None
                assert state["bodyBg"] == "rgb(17, 17, 17)"

                # Click toggle -> light
                page.locator('button[aria-label="Switch to light theme"]').click()
                page.locator('button[aria-label="Switch to dark theme"]').wait_for(
                    state="visible", timeout=10000
                )
                light_state = page.evaluate(
                    """() => ({
                        hasDark: document.documentElement.classList.contains("dark"),
                        hasLight: document.documentElement.classList.contains("light"),
                        stored: localStorage.getItem("arch-theme"),
                        bodyBg: getComputedStyle(document.body).backgroundColor,
                    })"""
                )
                assert light_state["hasLight"] is True
                assert light_state["hasDark"] is False
                assert light_state["stored"] == "light"
                assert light_state["bodyBg"] == "rgb(247, 246, 242)"

                # Reload -> still light immediately (pre-React and at DOMContentLoaded -> no flash)
                page.reload(wait_until="networkidle", timeout=30000)
                page.locator('button[aria-label="Switch to dark theme"]').wait_for(
                    state="visible", timeout=15000
                )
                reload_pre = page.evaluate("() => window.__preReactThemeSnap")
                reload_dom = page.evaluate("() => window.__domLoadedThemeSnap")
                assert reload_pre is not None and reload_pre["rootEmpty"] is True
                assert reload_pre["hasLight"] is True and reload_pre["hasDark"] is False, (
                    f"Pre-React HTML class wrong on {route} reload: {reload_pre}"
                )
                assert reload_dom is not None and reload_dom["hasLight"] is True and reload_dom["hasDark"] is False

                reload_state = page.evaluate(
                    """() => ({
                        hasDark: document.documentElement.classList.contains("dark"),
                        hasLight: document.documentElement.classList.contains("light"),
                        bodyBg: getComputedStyle(document.body).backgroundColor,
                    })"""
                )
                assert reload_state["hasLight"] is True
                assert reload_state["hasDark"] is False
                assert reload_state["bodyBg"] == "rgb(247, 246, 242)"

                # Click again -> back to dark
                page.locator('button[aria-label="Switch to dark theme"]').click()
                page.locator('button[aria-label="Switch to light theme"]').wait_for(
                    state="visible", timeout=10000
                )
                dark_again = page.evaluate(
                    """() => ({
                        hasDark: document.documentElement.classList.contains("dark"),
                        hasLight: document.documentElement.classList.contains("light"),
                        stored: localStorage.getItem("arch-theme"),
                        bodyBg: getComputedStyle(document.body).backgroundColor,
                    })"""
                )
                assert dark_again["hasDark"] is True
                assert dark_again["hasLight"] is False
                assert dark_again["stored"] == "dark"
                assert dark_again["bodyBg"] == "rgb(17, 17, 17)"

                context.close()
            browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=10.0)
