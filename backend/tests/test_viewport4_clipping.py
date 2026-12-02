"""Step 1 Playwright regression tests: Live Monitor < 720px flow without video card clipping."""

from __future__ import annotations

import pytest
from playwright.sync_api import sync_playwright

from tests.test_viewport2_fit import viewport2_server  # noqa: F401 - reused fixture

VIEWPORTS = [
    (1366, 650),
    (1366, 620),
    (1280, 600),
    (1536, 640),
    (1440, 700),
    (1920, 700),
    (1280, 720),
    (1440, 900),
    (1920, 1080),
]


@pytest.mark.parametrize("width,height", VIEWPORTS, ids=[f"{w}x{h}" for w, h in VIEWPORTS])
def test_live_monitor_no_card_clipping_and_mode_switch(
    viewport2_server: str, width: int, height: int  # noqa: F811
) -> None:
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
                    const vw = window.innerWidth;
                    const vh = window.innerHeight;
                    const h2s = Array.from(document.querySelectorAll('h2'));
                    const narH2 = h2s.find(h => /scene narration/i.test(h.textContent || ''));
                    const tlH2 = h2s.find(h => /timeline/i.test(h.textContent || ''));
                    if (!narH2 || !tlH2) return { error: 'Missing heading' };

                    const narCard = narH2.closest('div.rounded-xl') || narH2.parentElement.parentElement;
                    const narList = narCard.querySelector('[class*="overflow-y"]');
                    const narRows = narList ? narList.querySelectorAll('p').length : 0;

                    const canvasEl = document.querySelector('canvas');
                    const videoBox = canvasEl ? canvasEl.parentElement : null;
                    const videoCard = videoBox ? videoBox.parentElement : null;
                    if (!videoBox || !videoCard) return { error: 'Missing video card' };

                    const cardRect = videoCard.getBoundingClientRect();
                    const nestedClipped = [];
                    for (const el of Array.from(videoCard.querySelectorAll('*'))) {
                        const r = el.getBoundingClientRect();
                        if (r.height > 0 && r.bottom > cardRect.bottom + 2) {
                            nestedClipped.push({
                                tag: el.tagName.toLowerCase(),
                                text: (el.textContent || '').trim().slice(0, 40),
                                elBottom: r.bottom,
                                cardBottom: cardRect.bottom,
                            });
                        }
                    }

                    const statRow = Array.from(videoCard.children).find(el =>
                        /Capture FPS/i.test(el.textContent || '')
                    );
                    if (!statRow) return { error: 'Missing stat row' };
                    const statTiles = Array.from(statRow.children);
                    const statRowRect = statRow.getBoundingClientRect();

                    const tlCard = tlH2.closest('div.rounded-xl') || tlH2.parentElement.parentElement;
                    const tlScroll = tlCard.querySelector('[class*="overflow-y"]');
                    const scrollableAncestors = [];
                    let cur = tlScroll;
                    while (cur) {
                        const st = getComputedStyle(cur);
                        if (
                            (st.overflowY === 'auto' || st.overflowY === 'scroll' || cur === document.documentElement) &&
                            cur.scrollHeight > cur.clientHeight + 2
                        ) {
                            scrollableAncestors.push({
                                tag: cur.tagName.toLowerCase(),
                                clientHeight: cur.clientHeight,
                                scrollHeight: cur.scrollHeight,
                            });
                        }
                        cur = cur.parentElement;
                    }

                    const initialDocClientHeight = document.documentElement.clientHeight;
                    const initialDocScrollHeight = document.documentElement.scrollHeight;
                    const initialStatRowBottom = statRowRect.bottom;
                    const videoHeight = videoBox.getBoundingClientRect().height;

                    // Scroll page to bottom (used for < 720 checks)
                    window.scrollTo(0, document.documentElement.scrollHeight);
                    const afterBottomTileRects = statTiles.map((t) => {
                        const r = t.getBoundingClientRect();
                        return {
                            label: (t.textContent || '').trim().slice(0, 30),
                            top: r.top,
                            bottom: r.bottom,
                            left: r.left,
                            right: r.right,
                            width: r.width,
                            height: r.height,
                        };
                    });
                    const tlAtBottomRect = tlCard.getBoundingClientRect();

                    // Also verify full timeline card fits inside viewport when scrolled to timeline
                    tlCard.scrollIntoView({ block: 'nearest' });
                    const tlAfterScrollIntoView = tlCard.getBoundingClientRect();

                    return {
                        vw,
                        vh,
                        docClientHeight: initialDocClientHeight,
                        docScrollHeight: initialDocScrollHeight,
                        narRows,
                        videoHeight,
                        videoCardBottom: cardRect.bottom,
                        statRowBottom: initialStatRowBottom,
                        nestedClipped,
                        statTileCount: statTiles.length,
                        afterBottomTileRects,
                        tlAtBottomRect: {
                            top: tlAtBottomRect.top,
                            bottom: tlAtBottomRect.bottom,
                            left: tlAtBottomRect.left,
                            right: tlAtBottomRect.right,
                            width: tlAtBottomRect.width,
                            height: tlAtBottomRect.height,
                        },
                        tlAfterScrollIntoView: {
                            top: tlAfterScrollIntoView.top,
                            bottom: tlAfterScrollIntoView.bottom,
                            height: tlAfterScrollIntoView.height,
                        },
                        scrollableAncestors,
                    };
                }"""
            )

            assert "error" not in diag, diag
            # (a) No direct or nested element inside video card clipped past videoCard.bottom
            assert diag["nestedClipped"] == [], (
                f"Video card clipped elements at {width}x{height}: {diag['nestedClipped']}"
            )
            assert diag["statTileCount"] == 4, f"Expected 4 stat tiles, got {diag['statTileCount']}"
            assert diag["statRowBottom"] <= diag["videoCardBottom"] + 2, (
                f"Stat row clipped below videoCard at {width}x{height}: "
                f"{diag['statRowBottom']} > {diag['videoCardBottom']}"
            )

            if height >= 720:
                # (b) & (c) Bounded mode >= 720
                assert diag["statRowBottom"] <= diag["vh"] + 2, (
                    f"Stat row below viewport at {width}x{height}: {diag['statRowBottom']} > {diag['vh']}"
                )
                assert diag["docScrollHeight"] <= diag["docClientHeight"] + 2, (
                    f"Unexpected overflow at {width}x{height}: {diag['docScrollHeight']} > {diag['docClientHeight']}"
                )
                assert len(diag["scrollableAncestors"]) == 1, (
                    f"Expected 1 scrollable ancestor at {width}x{height}, got {diag['scrollableAncestors']}"
                )
            else:
                # (b) Flow mode < 720: after scrolling to bottom, all 4 stat tiles and timeline bottom inside viewport
                for tile in diag["afterBottomTileRects"]:
                    assert tile["width"] > 0 and tile["height"] > 0, tile
                    assert -2 <= tile["top"] and tile["bottom"] <= diag["vh"] + 2, (
                        f"Stat tile outside viewport after bottom scroll at {width}x{height}: {tile}"
                    )
                    assert -2 <= tile["left"] and tile["right"] <= diag["vw"] + 2, (
                        f"Stat tile clipped horizontally at {width}x{height}: {tile}"
                    )
                tl_bot = diag["tlAtBottomRect"]
                assert tl_bot["width"] > 0 and tl_bot["height"] > 0, tl_bot
                assert tl_bot["bottom"] <= diag["vh"] + 2 and tl_bot["bottom"] > 0, (
                    f"Timeline bottom clipped after bottom scroll at {width}x{height}: {tl_bot}"
                )
                tl_siv = diag["tlAfterScrollIntoView"]
                assert -2 <= tl_siv["top"] and tl_siv["bottom"] <= diag["vh"] + 2, (
                    f"Timeline cannot fit inside viewport after scroll at {width}x{height}: {tl_siv}"
                )
                # (c) Flow mode < 720: single html scroll + <= 2 scrollable ancestors
                assert diag["docScrollHeight"] > diag["docClientHeight"] + 2, (
                    f"Expected html scroll in flow mode at {width}x{height}: "
                    f"{diag['docScrollHeight']} <= {diag['docClientHeight']}"
                )
                non_list_scrollers = [a for a in diag["scrollableAncestors"] if a["tag"] != "div"]
                assert [a["tag"] for a in non_list_scrollers] == ["html"], (
                    f"Expected single html page scroller at {width}x{height}, got {diag['scrollableAncestors']}"
                )
                assert len(diag["scrollableAncestors"]) <= 2, (
                    f"Too many scrollable ancestors at {width}x{height}: {diag['scrollableAncestors']}"
                )

            # (d) Narration rows & video height
            assert diag["narRows"] == 6, f"Expected 6 narration rows at {width}x{height}, got {diag['narRows']}"
            assert diag["videoHeight"] >= 230, (
                f"Video height too small at {width}x{height}: {diag['videoHeight']} < 230"
            )
        finally:
            ctx.close()
            browser.close()
