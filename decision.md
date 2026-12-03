# GodsEyE — Project Decision & Architecture Log

GodsEyE is a local-first, real-time AI video monitoring platform built to watch live cameras or video files and explain what is happening in plain English.
It detects and tracks people and everyday objects frame by frame, draws live boxes on the video in your web browser, and logs every important event to a searchable history.
Every few seconds, an AI vision model looks at the newest frame and writes a short description of the scene without ever slowing down the live video.
You can turn specialized detection modules (like loitering or zone intrusion) on or off per camera and ask natural-language questions about past footage.
Privacy comes first: GodsEyE never recognizes faces or identifies who someone is, and it never automatically calls external services or emergency numbers.

---

## Big decisions

| Decision | Options considered | What we chose | Why |
|---|---|---|---|
| **Backend web framework** | Flask, Django, FastAPI | **FastAPI + Uvicorn** | FastAPI handles normal HTTP requests and live WebSocket video streams concurrently with modern Python type checks. |
| **Video capture & frame buffering** | Queuing every frame in a list/queue vs. keeping only the newest frame | **1-slot overwrite buffer (`LatestSlot`) on a dedicated thread per camera** | If AI detection or the browser slows down, queues build up lag; overwriting stale frames keeps the display live. |
| **Object detection & tracking** | YOLOv8/YOLO11 + ByteTrack, OpenCV Haar cascades, separate DeepSORT | **Ultralytics YOLO (`yolo11n`) + ByteTrack** | Runs at ~51 FPS on the GTX 1650 (4 GB VRAM) and assigns temporary integer IDs without needing heavy face/appearance networks. |
| **Database & text search** | PostgreSQL, JSON files, SQLite + FTS5 | **SQLite (WAL mode) + FTS5** | Zero extra database server to install, handles concurrent reads/writes, and gives built-in fast full-text search for events and chat. |
| **Live video streaming to browser** | Raw MJPEG only, WebRTC, WebSocket binary frames + MJPEG fallback | **WebSocket binary frames (`[header][JPEG]`) + MJPEG fallback** | Syncs detection metadata with each image frame over one connection and avoids browser limits on parallel MJPEG streams. |
| **Vision-Language Model (VLM) setup** | Hardcoding one cloud API vs. local-only VLM vs. provider interface | **Swappable `VLMProvider` interface (Gemini default, Claude & local Qwen2.5-VL adapters)** | Lets us switch between cloud APIs and local models via `.env` config, and keeps the 4 GB GPU free for YOLO by using Gemini as default. |
| **Frontend stack** | Next.js (SSR), plain HTML/JS, Vite + React + TypeScript + Tailwind CSS | **Vite + React + TypeScript + Tailwind CSS** | Lightweight single-page app with instant reload and clean TypeScript types, without server-side rendering overhead. |
| **UI visual structure & palette** | Building a new layout from scratch vs. reusing Arch-Nemesis layout with green tokens | **Reuse Arch-Nemesis layout/spacing/animations + green CSS design tokens** | Preserves a proven control-room layout while swapping black/orange colors for accessible emerald/teal/lime green tokens. |
| **Privacy & safety boundaries** | Face recognition, persistent person profiles, live alert webhooks | **Session-only ByteTrack IDs, COCO classes only, dry-run Triggers stub** | Prevents biometric surveillance and accidental automated actions while still proving the event-bus architecture. |

---

## Glossary

- **API (Application Programming Interface):** A set of URLs (endpoints) that lets the frontend web page ask the Python backend for data or send commands.
- **Async / Asynchronous programming:** A way for Python to wait on slow network calls (like asking an AI model) without freezing the rest of the server.
- **ByteTrack:** A tracking algorithm that links detected boxes from one frame to the next so a person keeps the same temporary number (e.g., `#1`, `#2`) while on screen.
- **COCO classes:** The 80 standard object labels (like `person`, `backpack`, `car`, `chair`) that YOLO knows out of the box—none of them are personal identities.
- **CUDA:** NVIDIA technology that lets PyTorch and YOLO run math on the graphics card (GPU) instead of the main processor (CPU), making detection much faster.
- **Design tokens:** Named CSS variables (like `--bg-canvas` or `--accent-primary`) that store colors and spacing in one place so the look can be changed easily.
- **Event bus:** An internal message distributor that takes a new event (like "person entered") and passes copies to the database, live UI feed, and trigger previewer.
- **FastAPI:** A fast Python web framework used to build APIs and WebSocket servers.
- **FFmpeg:** A standard command-line media tool used to decode, convert, and inspect video files and streams.
- **FP16 (`quantize=16`):** Half-precision (16-bit) floating-point math on a GPU; it uses less video memory and runs faster than standard 32-bit (FP32) math with minimal accuracy loss.
- **Frame skip:** A setting (`frame_skip = N`) that runs AI detection every `N`th frame and reuses the latest boxes in between to save GPU/CPU work.
- **FTS5 (Full-Text Search 5):** A built-in SQLite search index that finds words and phrases in logged events and descriptions in milliseconds.
- **Latest-frame slot (`LatestSlot`):** A 1-item memory box that overwrites any unread older frame whenever a new frame arrives, guaranteeing zero video queue lag.
- **MJPEG (Motion JPEG):** A simple video streaming format that sends a continuous sequence of JPEG images over HTTP, used here as a fallback if WebSockets fail.
- **OpenCV (`cv2`):** A Python computer-vision library used to open webcams, RTSP streams, and video files, draw bounding boxes, and encode frames as JPEGs.
- **Pytest:** A Python testing framework used to run automated checks on our code.
- **PyTorch:** The deep-learning library that runs the YOLO neural network on CPU or CUDA GPU.
- **React + Vite + TypeScript + Tailwind CSS:** Our frontend toolkit—React builds the UI components, TypeScript catches data bugs early, Vite bundles/serves the app fast, and Tailwind provides utility CSS classes.
- **ROI (Region of Interest):** A user-drawn polygon zone on a camera view (stored as `0..1` coordinates) used by modules like zone intrusion.
- **RTSP (Real Time Streaming Protocol):** A standard network protocol used by IP security cameras to stream live video.
- **SQLite (WAL mode):** A single-file database stored locally in `data/`; Write-Ahead Logging (WAL) mode lets readers and writers work at the same time without locking up.
- **Thread:** An independent worker path inside a program; each camera gets its own OS thread so reading one slow network stream never blocks another.
- **Uvicorn:** The ASGI web server that runs our FastAPI Python application.
- **Virtual environment (`venv`):** An isolated Python folder (`backend/.venv`) holding this project's exact packages without cluttering the system Python.
- **VLM (Vision-Language Model):** An AI model (such as Gemini, Claude, or Qwen2.5-VL) that can look at an image and describe what is happening in plain English.
- **VRAM (Video RAM):** Memory built into the graphics card (4 GB on the GTX 1650) used to hold AI models during inference.
- **WebSocket:** A persistent two-way connection between the browser and the backend server used to push live video frames and events immediately.
- **YOLO (You Only Look Once):** A fast neural-network object detector that finds bounding boxes and object classes in a single pass per frame.

---

## Change log

### Entry 172 — Sources 3, step B6: final pytest, frontend build, and clean environment check
- **Date**: 2026-12-04
- **Change**: Updated `SourceManager._to_public` (`backend/app/capture/manager.py:112`) to use `getattr(cap, "last_error_code", None)` so existing mock-worker tests (`test_step3_stale_fps.py`, `test_uimin_step2_stopped_metrics.py`) pass unchanged; stopped the leftover Vite dev server on port `5173` and verified clean repo environment.
- **Verification**: Full `pytest -q` ran after final edit with `118 passed in 200.56s` (Windows post-summary C++ teardown exit `-1073741819`; prior run hit 1 transient `test_warmup1_startup.py` thumbnail race that passed on rerun and standalone `3 passed`). Frontend `npx tsc --noEmit` exited `0`, `npm run build` exited `0`, ports `8000/5173/8554/8888` free, no repo processes running.

### Entry 171 — Sources 3, step B5: show plain last_error in Sources and Live Monitor UI and document codes
- **Date**: 2026-12-03
- **Change**: Added `SourceErrorCode` / `last_error_code` to `frontend/src/types/api.ts`; updated `frontend/src/pages/SourcesPage.tsx` (show `last_error` only when `!isLive` without `"Last notice:"` prefix, keeping existing minimal style) and `frontend/src/pages/LiveMonitorPage.tsx` (show `selectedSource.last_error` whenever `!isLiveConnected` and `last_error` is set, including `"reconnecting"` RTSP sources); added the error-code table to `docs/SOURCES.md`.
- **Verification**: Proceeding to B6 (`npx tsc --noEmit`, `npm run build`, and full `pytest`).

### Entry 170 — Sources 3, step B4: verify all 5 RTSP cases against live MediaMTX
- **Date**: 2026-12-03
- **Change**: Verified `CaptureWorker` and `/api/sources` against `data/tools/mediamtx/mediamtx.exe` (throwaway DB, free ports, fake VLM, `cam` / `TestPass123`, `all_others:` + `rtspAuthMethods: [basic]` matching shipped `mediamtx.yml`). Saved table to `data/test_outputs/sources3/b4_results.txt`; terminated MediaMTX/ffmpeg afterwards. No repo source edits.
- **Verification**: `correct_credentials` -> `connected` (2.2s); `wrong_password` -> `auth_failed` (2.11s); `wrong_path` -> `stream_not_found` (0.11s); `closed_port` -> `connection_refused` (5.66s); `non_routable_host` (`10.255.255.1`) -> `timeout` (6.69s).

### Entry 169 — Sources 3, step B3: implement RTSP/HTTP diagnostic probe and verify 6 tests
- **Date**: 2026-12-03
- **Change**: Added `backend/tests/test_sources3_rtsp_errors.py` (fake TCP socket server returning `401`, `404`, `200`, closed port, silent `timeout`, plus `/api/sources`, `/api/health`, and log password-leak test) and implemented `_probe_stream_error` (`<= 3.0 s` post-failure TCP + RTSP `DESCRIBE` with Basic/Digest auth / stdlib HTTP probe) and `CAP_PROP_OPEN_TIMEOUT_MSEC=3500` in `CaptureWorker._open_capture` (`backend/app/capture/worker.py`).
- **Verification**: All 6 tests failed with `AssertionError` before the probe (`6 failed in 143.67s`, exit `1`) and all 6 passed after (`6 passed in 27.95s`, exit `0`) with zero credential leaks.

### Entry 168 — Sources 3, step B2: add last_error_code field and plain stream error messages
- **Date**: 2026-12-03
- **Change**: Defined `SourceErrorCode` (`auth_failed`, `stream_not_found`, `connection_refused`, `host_unreachable`, `timeout`, `decode_failed`, `unknown`) and `STREAM_ERROR_MESSAGES` in `backend/app/capture/base.py`, added `last_error_code` next to `last_error` on `SourcePublic`, added `last_error_code` / `error_code` parameter to `CaptureWorker._set_state` (`backend/app/capture/worker.py`), and mapped it in `SourceManager._to_public` (`backend/app/capture/manager.py`).
- **Verification**: Field defaults cleanly to `None` before B3 probe tests and implementation so Step B3 tests fail on `AssertionError` rather than missing attribute.

### Entry 167 — Sources 3, step B1: diagnose RTSP open failure path and select 3s post-failure probe
- **Date**: 2026-12-03
- **Change**: Diagnosed `CaptureWorker._open_capture` (`backend/app/capture/worker.py:188-205`) and `_run_loop` (`lines 212-231`); saved analysis to `data/test_outputs/sources3/b1_diagnosis.txt` with no repo source edits.
- **Verification**: Documented chosen post-failure diagnostic probe (`<= 3.0 s` total, rate-limited once per failed reconnect): TCP connect + `RTSP DESCRIBE` (Basic + optional Digest challenge) for `rtsp(s)://` and stdlib HTTP probe for `http(s)://`, mapping causes to `last_error_code` + credential-free plain-English `last_error`.

### Entry 166 — Sources 3, step A: inspect and back up real DB; skip deletion due to A3 mismatch guard
- **Date**: 2026-12-03
- **Change**: Stopped the running backend on port 8000 (PIDs 4468/10356/11660), backed up `data/godseye.db*` to `data/backups/godseye_before_sources3.db*`, and inspected `sources`, `events`, `descriptions`, and `source_modules` counts plus `PRAGMA integrity_check`. Did NOT delete any rows from `data/godseye.db`.
- **Verification**: `PRAGMA integrity_check = ok`; `sources=7`, `events=158`, `descriptions=403`, `source_modules=0`. Rows found: 4x `Webcam 0`, 1x `Webcam`, 1x `IP Camera`, 1x `Perimeter RTSP Draft` — differs from expected `6x Webcam 0 + Perimeter RTSP Draft`, so deletion was skipped per A3 safety rule.

### Entry 165 — Quota 3, step 4: full pytest, frontend build, and clean environment check
- **Date**: 2026-12-03
- **Change**: Verified full backend test suite, frontend TypeScript and production build, clean ports/processes, and untouched `data/godseye.db` after Quota 3.
- **Verification**: Full `pytest -q` passed (`112 passed in 192.10s`, exit `0`); `npx tsc --noEmit` exited `0`; `npm run build` exited `0`; ports `8000, 5173, 8554, 8888` free; no repo processes running.

### Entry 164 — Quota 3, step 3: keep trigger rule and restore same-frame early return
- **Date**: 2026-12-03
- **Change**: Kept the existing change/min_gap/heartbeat trigger (since measured `run180` `(A)=14 <= 1.5 * (C)=21` and `test.mp4` `(A)=6 <= 1.5 * (C)=9`), restored the same-frame early return (`_last_frame_by_source.get(source_id) == packet.frame_id`) in `backend/app/vlm/worker.py`, and updated `backend/tests/test_quota2_change_based.py` to advance frames in live-stream tests plus add `test_same_frame_id_skips_describe_scene`. Left `min_priority_gap_sec` untouched (`worker.py:39,51`, `test_milestones_b_c.py:354,468`).
- **Verification**: `pytest tests/test_quota2_change_based.py -q` had `1 failed, 4 passed` (`AssertionError` on `test_same_frame_id_skips_describe_scene`) before fix and `5 passed in 4.38s` (exit `0`) after.

### Entry 163 — Quota 3, step 2: measure trigger frequencies A/B/C on run180 and test.mp4
- **Date**: 2026-12-03
- **Change**: Measured `describe_scene` call counts over `detections_run180.csv` (180 s, replayed via `EventEngine`) and `data/sample_videos/test.mp4` (30 s, local `YoloByteTracker` + `EventEngine`, no Gemini calls) using a simulated clock (`min_gap=5.0s`, `heartbeat=30.0s`, `interval=2.0s`, `debounce=2.0s`) in `data/test_outputs/quota3/measure_step2.py`. No repo source files modified.
- **Verification**: At `interval=2.0s` on `run180`: `(A) 14` (`4.67/min`), `(B) 13` (`4.33/min`), `(C) 14` (`4.67/min`), ratio `A/C = 1.00x`; on `test.mp4`: `(A) 6`, `(B) 6`, `(C) 6` (`12.0/min`). Since `A <= 1.5 * C`, debouncing is not needed under `min_gap=5.0s`.

### Entry 162 — Quota 3, step 1: valid failing-before AssertionError proof on old worker
- **Date**: 2026-12-03
- **Change**: Verified `backend/tests/test_quota2_change_based.py` against the pre-Quota-2 `VLMWorker` (`2f28eaf`) while keeping `vlm_min_gap_sec`/`vlm_heartbeat_sec` on `Settings`, then restored `HEAD` `backend/app/vlm/worker.py`.
- **Verification**: All 4 tests failed with `AssertionError` on call counts against `2f28eaf` (`4 failed in 3.10s`, exit `1`); after restoring `HEAD` `worker.py` (`git diff` empty), all 4 passed (`4 passed in 3.57s`, exit `0`).

### Entry 161 — Quota 2, step 3: full pytest, frontend build, and clean environment check
- **Date**: 2026-12-03
- **Change**: Verified full backend test suite, frontend TypeScript and production build, and clean runtime environment after Quota 2 changes.
- **Verification**: `pytest -q` passed (`111 passed in 226.98s`, exit code `0`); `npx tsc --noEmit` exited `0`; `npm run build` exited `0`; no repo processes running and ports `8000, 5173, 8554, 8888` not listening; `data/godseye.db` untouched.

### Entry 160 — Quota 2, step 1: trigger describe_scene per source on change, min gap, and heartbeat
- **Date**: 2026-12-03
- **Change**: Added `vlm_min_gap_sec = 5.0` and `vlm_heartbeat_sec = 30.0` to `backend/app/config.py` (`Settings`), keeping `vlm_interval_sec = 2.0` as the loop check cadence. Updated `VLMWorker` in `backend/app/vlm/worker.py` (`__init__`, `_describe_source_once`) to trigger `describe_scene` per source immediately on first frame, then only on `vlm_heartbeat_sec` or when (person count changed or a new `entered`/`left`/`count_changed` event occurred) AND `vlm_min_gap_sec` elapsed, updating the last-attempt timestamp on every attempt including errors; added `answer_query` stub to `CountingFakeProvider` in `backend/tests/test_quota2_change_based.py`.
- **Verification**: Ran `pytest tests/test_quota2_change_based.py -q`; observed `4 passed in 3.63s` (exit code `0`).

### Entry 159 — Quota 2, step 2: add failing change-based VLM trigger tests
- **Date**: 2026-12-03
- **Change**: Added `backend/tests/test_quota2_change_based.py` covering static heartbeat cadence, person-count change + `vlm_min_gap_sec` gating, new `entered` event triggering, and failing-provider `min_gap` backoff without crashing, using a counting fake `VLMProvider` and throwaway SQLite DBs.
- **Verification**: Ran `pytest tests/test_quota2_change_based.py -q` before the implementation; observed `4 failed, 4 errors` (exit code `1`, `Settings` lacks `vlm_min_gap_sec`).

### Entry 158 — Quota 1, step 5: final checks and clean sign-off
- Verified zero stray repo processes (`data/test_outputs/quota1/step5_env_check.txt`, exit `0`) and zero listeners on ports `3000`, `5173`, `8000`, `8554`, `8888`.
- Verified real DB `E:\GodsEye\data\godseye.db` untouched (`872448` bytes, `LastWriteTime : 12/2/2026 3:16:07 PM`).
- Re-verified `npx tsc --noEmit` and `npm run build` (`✓ built in 3.46s`, `step5_frontend_build.txt`, exit `0`).
- Re-verified full backend pytest suite (`107 passed in 173.06s (0:02:53)`, `step5_pytest.txt`, exit `0`) with `0` real Gemini requests (`counts_after.txt`: `TOTAL | 0`) and `0` shutdown `EventBus subscriber error` logs.

### Entry 157 — Quota 1, step 4: diagnose shutdown EventBus error (test-teardown only, no app change)
- **Symptom Investigated:** `EventBus subscriber error (candidate_event): cannot schedule new futures after shutdown` at `backend/app/events/bus.py:91` -> `backend/app/main.py:107` (`await asyncio.to_thread(target.write_bytes, jpeg_bytes)`) -> `concurrent/futures/thread.py:170` logged after `106 passed in 312.19s` in Viewport 4.
- **Root-Cause Diagnosis (`data/test_outputs/quota1/step4_diag.py` & `step4_diag.txt`):**
  - **Normal server shutdown cannot hit this:** During normal `uvicorn` shutdown (`uvicorn/server.py:281-312`), `await self.lifespan.shutdown()` runs `backend/app/main.py:165-170` (`vlm_worker.stop()` -> `manager.shutdown_all()` -> `await event_bus.stop()` -> `await db.close()`) to completion *before* `server.serve()` returns and *before* `asyncio.Runner.close()` (`asyncio/runners.py:72`) calls `loop.shutdown_default_executor()`. Confirmed in `step4_diag.txt` Cases 1 & 2 with `40` queued `candidate_event`s: normal `uvicorn` shutdown (`thread.is_alive=False`, `join_elapsed=0.109s`, `errors=[]`) and `TestClient` exit (`errors=[]`) both finished with zero errors.
  - **Why it happened in test teardown:** Playwright regression tests launch `uvicorn.Server` on a `daemon=True` thread and tear down with `server.should_exit = True; thread.join(timeout=10)`. If `lifespan`/worker shutdown exceeds the 10s join timeout (e.g., blocked by 30s FFmpeg RTSP connect timeouts or slow VLM calls), pytest continues and exits (`106 passed`) while the daemon thread is still alive. As Python enters interpreter shutdown / executor teardown while `EventBus._dispatch_loop` is still handling queued `candidate_event`s at `main.py:107`, `executor.submit()` raises `RuntimeError: cannot schedule new futures after shutdown`, reproduced verbatim in `step4_diag.txt` Case 3 (`thread.py:170`).
- **Action Taken:** None in `backend/app/` or tests (verified test-teardown-only; `0` occurrences in clean Step 3 full runs `step3_counts_run.txt` and `step3_pytest_full.txt`).

### Entry 156 — Quota 1, step 3: replace real Gemini calls in pytest with deterministic offline fake
- **Changes (`backend/pyproject.toml`, `backend/tests/conftest.py`):**
  - Registered `live_gemini` pytest marker in `backend/pyproject.toml`.
  - Added session + per-test `autouse` fixtures in `backend/tests/conftest.py` replacing `create_vlm_provider("gemini")` (across `factory`, `app.main`, and `routes_settings`) and `GeminiVLMProvider.{health_check, probe_health, describe_scene, answer_query}` with `FakeGeminiVLMProvider` (`provider_name="gemini"`, deterministic offline health, scene description, and grounded chat Q&A responses), restoring real methods only when `@pytest.mark.live_gemini` is set.
  - Guarded `VLMWorker._describe_source_once` in `conftest.py` when `settings.vlm_interval_sec >= 60.0` so seeded-narration tests (`vlm_interval_sec=300.0`) do not get an extra `t=0` live description row that used to be suppressed only by live 429 failures.
  - Left `backend/app/` completely unchanged (`0` app edits). (Non-pytest scripts under `data/test_outputs/` that directly import `app.main` or call `genai.Client` remain outside pytest scope per Step 3 constraints.)
- **Existing VLM/Gemini Tests Verified Intact:**
  - `tests/test_milestones_b_c.py` (`test_vlm_provider_factory_creates_all_adapters` keeps `provider_name == "gemini"` and delegates `claude`/`qwen_local` to real factory; `test_background_vlm_health_probe_and_nonblocking_api_health`, `test_vlm_description_uses_frame_capture_timestamp_despite_latency`, `test_vlm_receives_clean_unannotated_frame` keep assertions intact).
  - `tests/test_milestone_f_g.py` (chat grounding/retry/fallback/privacy tests) & `tests/test_ui_polish_playwright.py` / `tests/test_warmup1_startup.py` (explicit test stubs) kept intact.
  - All `28` previously Gemini-calling Playwright/API integration test items (including `test_uimin_step3_status_header`, `test_narration1_history`, `test_viewport2_fit`, `test_viewport4_clipping`, and `test_no_real_gemini`) ran on `FakeGeminiVLMProvider`.
- **Verification:** `tests/test_no_real_gemini.py` passed (`1 passed in 5.54s`, exit `0`); full `pytest -p count_plugin -q` -> `107 passed in 170.56s` with `counts_after.txt` `TOTAL | 0`; plain full `pytest -q` -> `107 passed in 196.01s`, exit `0`.

### Entry 155 — Quota 1, step 2: add failing test for default zero real Gemini requests
- **Test Added:** `backend/tests/test_no_real_gemini.py` (`test_default_settings_make_zero_real_gemini_requests`).
- **Mechanism:** Boots `app.main.app` on a free port with default `vlm_provider="gemini"`, throwaway DB/thumbnails dir, `vlm_interval_sec=0.5`, connected `test.mp4` file source, seeded events/narrations, and `POST /api/chat/ask`, while spying on `google.genai._api_client.BaseApiClient.{_async_request_once, _request_once}` and outbound `httpx.{AsyncClient, Client}.send`.
- **Pre-fix Run (`data/test_outputs/quota1/step2_test_before.txt`, exit `1`):** Failed as expected after recording 5 attempted POST requests to `https://generativelanguage.googleapis.com/v1/models/gemini-3.5-flash-lite:generateContent` (`probe_health`, `describe_scene`, and `routes_chat.ask_video_chat` retry).

### Entry 154 — Quota 1, step 1: count baseline Gemini API calls and locate call sites
- **Context / Problem:** Pytest runs were exhausting the 500 req/day Gemini free tier because tests booting the FastAPI lifespan run `GeminiVLMProvider` (`VLMWorker.run_health_probe_once` and `_describe_source_once`) by default.
- **Measured Call Sites:**
  - `backend/app/vlm/providers/gemini.py`: `GeminiVLMProvider.probe_health` (`lines 80-129`, `generate_content` at `99, 106` via `VLMWorker.run_health_probe_once` `backend/app/vlm/worker.py:91`), `GeminiVLMProvider.describe_scene` (`lines 131-190`, `generate_content` at `159, 168` via `VLMWorker._describe_source_once` `backend/app/vlm/worker.py:245`), and chat LLM `GeminiVLMProvider.answer_query` (`lines 192-232`, `generate_content` at `212, 224` via `backend/app/api/routes_chat.py:577, 589, 612, 618`).
- **Baseline Pytest Count (`data/test_outputs/quota1/counts.txt`, `-p count_plugin`, `106 passed in 188.73s`):** `TOTAL | 39` attempted Gemini requests across 28 test cases (`test_uimin_step3_status_header`: 5, `test_ui_polish_playwright`: 3, `test_uimin_step1_timeline_scroll`: 3, `test_narration1_history`: 2, `test_polish3_step1`: 2, `test_uimin_step2_stopped_metrics`: 2, `test_uireset_step3_webcam_reuse`: 2, and 21 tests with 1 each).
- **Non-pytest Scripts Calling Gemini / Booting Default `GeminiVLMProvider`:**
  - Direct `genai.Client` script: `data/test_outputs/model_compare/run_model_compare.py` (`lines 94, 104, 132`).
  - Helper scripts importing `app.main` (`backend/app/main.py:89` creates `GeminiVLMProvider` when started): `data/test_outputs/narration1/{step1_measure_scroll.py:20, step4_screenshots.py:22}`, `data/test_outputs/polish2/{step2_asgi_server.py:5, step3_asgi_server.py:4, step4_gods_asgi.py:4}`, `data/test_outputs/polish3/step1_asgi_server.py:4`, `data/test_outputs/polish4/{step1_asgi_server.py:4, step4_asgi_server.py:4}`, `data/test_outputs/uimin/step2_probe.py:20`, `data/test_outputs/uireset/serve_spa.py:19`, `data/test_outputs/video1/{step1_measure.py:20, step2_screenshot.py:22}`, `data/test_outputs/viewport1/measure.py:24`, `data/test_outputs/viewport2/{measure.py:24, step1_breakdown.py:23}`, `data/test_outputs/viewport3/measure.py:23`, `data/test_outputs/viewport4/measure.py:23`.
  - Non-app / non-test scripts under `backend/`: `NONE` (`data/test_outputs/quota1/step1_backend_other_py.txt`).

### Entry 153 — Viewport 4, step 4: final checks and clean sign-off
- Verified zero stray repo processes (`step4_processes.txt`) and zero listeners on ports `3000`, `5173`, `8000`, `8554`, `8888` (`step4_ports.txt`: `EMPTY`).
- Verified `data\godseye.db` untouched (`872448` bytes, `LastWriteTime : 12/2/2026 3:16:07 PM`, `step4_db_check.txt`).
- Re-verified `npx tsc --noEmit` (`EMPTY`, exit `0`), `npm run build` (`✓ built in 6.49s`, exit `0`), and full backend test suite `python -m pytest -q` (`106 passed in 312.19s (0:05:12)`, exit `0`).

### Entry 152 — Viewport 4, step 3: 11-viewport proof table and screenshots
- Copied `data\test_outputs\viewport3\measure.py` to `data\test_outputs\viewport4\measure.py` and measured all 11 viewports (`6` narrations + `35` events; `cardClippingPx = 0` at every viewport):
  | viewport | mode (bounded/flow) | overflowPx | video px | card-clipping px | stat row fully visible after scrolling | timeline fully visible after scrolling |
  |---|---|---:|---:|---:|---|---|
  | `1366x650` | `flow` | `130` | `299` | `0` | `true` | `true (scrollIntoView; top -3 at bottom)` |
  | `1366x620` | `flow` | `146` | `285.19` | `0` | `true` | `true (scrollIntoView; top -19 at bottom)` |
  | `1280x600` | `flow` | `157` | `276` | `0` | `true` | `true (scrollIntoView; top -30 at bottom)` |
  | `1536x640` | `flow` | `135` | `294.39` | `0` | `true` | `true (scrollIntoView; top -8 at bottom)` |
  | `1440x700` | `flow` | `103` | `322` | `0` | `true` | `true` |
  | `1920x700` | `flow` | `103` | `322` | `0` | `true` | `true` |
  | `1280x720` | `bounded` | `0` | `240` | `0` | `true` | `true` |
  | `1440x900` | `bounded` | `0` | `414` | `0` | `true` | `true` |
  | `1920x1080` | `bounded` | `0` | `496.8` | `0` | `true` | `true` |
  | `1366x768` | `bounded` | `0` | `287` | `0` | `true` | `true` |
  | `1000x700` | `flow` | `639` | `322` | `0` | `false (bottom scroll; visible at top: 565 <= 700)` | `true` |
- Saved dark screenshots `live_1366x650.png` and `live_1280x720.png` under `data\test_outputs\viewport4\`; verified layout visually (unclipped 4-tile stat row at `1366x650` with single `html` scroll; bounded single-screen fit at `1280x720`).

### Entry 151 — Viewport 4, step 2: apply min-height 720px media query in LiveMonitorPage.tsx
- **What & Why:**
  - Updated `frontend/src/pages/LiveMonitorPage.tsx` (CSS classes only; no JS, no color/font/backend/other-page changes) using Tailwind's `lg:[@media(min-height:720px)]:` variant so the bounded viewport-fit layout activates only at `width >= 1024px` AND `height >= 720px`, while heights `< 720px` stay in natural flow (`shrink-0` video card & video container keeping `min-h-[240px]` and `max-h-[46vh]`, `h-[520px]` Live Event Timeline card matching `< lg`, single `html` scroll).
- **Verification:** `npx tsc --noEmit` (`0`), `npm run build` (`✓ built in 16.65s`, exit `0`), and `pytest tests/test_viewport4_clipping.py tests/test_viewport2_fit.py tests/test_narration1_history.py tests/test_uimin_step1_timeline_scroll.py -q` passed (`18 passed in 150.32s (0:02:30)`, exit `0`); protected test files diff = `EMPTY`.

### Entry 150 — Viewport 4, step 1: add small-height flow and card-clipping tests before fix
- Added `backend/tests/test_viewport4_clipping.py` (`test_live_monitor_no_card_clipping_and_mode_switch`, reusing `viewport2_server` fixture from `test_viewport2_fit.py` without modifying any existing test) covering `1366x650`, `1366x620`, `1280x600`, `1536x640`, `1440x700`, `1920x700`, `1280x720`, `1440x900`, and `1920x1080` with 6 narration rows and 35 timeline events.
- Verified before fix (`step1_test_before.txt`, exit `1`): `6 failed, 3 passed in 35.17s` — all 6 viewports with height `< 720` failed on nested video-card clipping (`statRow` bottom `483 > videoCardBottom 379..479`), while `1280x720`, `1440x900`, and `1920x1080` passed.

### Entry 149 — Viewport 3, step 4: small-viewport clipping measurements
- Measurement-only run (`data\test_outputs\viewport3\measure.py`, no changes to `frontend/src`, `backend/app`, or existing tests) across 8 viewports (`1366x650`, `1366x620`, `1280x600`, `1536x640`, `1440x700`, `1920x700`, `1024x768`, `1000x700`) with 6 narration rows and 35 timeline events (`measure.txt`, `live_<W>x<H>.png`):
  | viewport | overflowPx | video px | video bottom | stat row bottom | narration bottom | timeline bottom | clippedPx (max over the four) | buttons inside | status |
  |---|---:|---:|---:|---:|---:|---:|---:|---|---|
  | `1366x650` | `0` | `240` | `429` | `483` | `634` | `634` | `0` | `true` | `OK` |
  | `1366x620` | `0` | `240` | `399` | `483` | `604` | `604` | `0` | `true` | `OK` |
  | `1280x600` | `0` | `240` | `379` | `483` | `584` | `584` | `0` | `true` | `OK` |
  | `1536x640` | `0` | `240` | `419` | `483` | `624` | `624` | `0` | `true` | `OK` |
  | `1440x700` | `0` | `240` | `479` | `483` | `684` | `684` | `0` | `true` | `OK` |
  | `1920x700` | `0` | `240` | `479` | `483` | `684` | `684` | `0` | `true` | `OK` |
  | `1024x768` | `0` | `287` | `547` | `530` | `752` | `752` | `0` | `true` | `OK` |
  | `1000x700` | `639` | `322` | `582` | `565` | `787` | `1323` | `623` | `true` | `FAIL` |
- Observed fact from `measure.txt` and screenshots: at `1366x650`, `1366x620`, `1280x600`, `1536x640`, `1440x700`, and `1920x700`, `statRowBottom` (`483`) is greater than `videoCardBottom` (`379`–`479`) inside the `overflow-hidden` video card; at `1000x700` (below `lg`), `overflowPx = 639` and `maxClippedPx = 623` (`narCardClippedPx = 87`, `tlPanelClippedPx = 623`).

### Entry 148 — Viewport 2, step 5: final checks and clean sign-off
- Verified zero stray repo processes (`step5_processes.txt`) and zero listeners on ports `3000`, `5173`, `8000`, `8554`, `8888` (`step5_ports.txt`: `EMPTY`).
- Verified `data\godseye.db` untouched (`872448` bytes, `LastWriteTime : 12/2/2026 3:16:07 PM`, `step5_db_check.txt`).
- Re-verified `npx tsc --noEmit` (`EMPTY`, exit `0`), `npm run build` (`✓ built in 4.21s`, exit `0`), and full backend test suite `python -m pytest -q` (`97 passed in 191.85s (0:03:11)`, exit `0`).

### Entry 147 — Viewport 2, step 4: 7-viewport proof measurements and screenshots
- Ran `data\test_outputs\viewport2\measure.py` across 7 viewports against production build; all 7 report `overflowPx: 0` with `narListClientHeight: 120`, `narDomRows: 6`, `blankBelowTimelinePx: 17`, and `scrollableAncestors == 1` (timeline inner `div` only):
  - `1920x950`: `overflowPx=0`, `video=437 px` (`46.0%`), `narList=120 px`, `blank=17 px`, `scrollableAncestors=1`
  - `1536x730`: `overflowPx=0`, `video=249 px` (`34.11%`), `narList=120 px`, `blank=17 px`, `scrollableAncestors=1`
  - `1440x780`: `overflowPx=0`, `video=299 px` (`38.33%`), `narList=120 px`, `blank=17 px`, `scrollableAncestors=1`
  - `1366x768`: `overflowPx=0`, `video=287 px` (`37.37%`), `narList=120 px`, `blank=17 px`, `scrollableAncestors=1`
  - `1280x720`: `overflowPx=0`, `video=240 px` (`33.33%`), `narList=120 px`, `blank=17 px`, `scrollableAncestors=1`
  - `1440x900`: `overflowPx=0`, `video=414 px` (`46.0%`), `narList=120 px`, `blank=17 px`, `scrollableAncestors=1`
  - `1920x1080`: `overflowPx=0`, `video=496.8 px` (`46.0%`), `narList=120 px`, `blank=17 px`, `scrollableAncestors=1`
- Saved screenshots `live_<W>x<H>.png` under `data\test_outputs\viewport2\`; verified `live_1366x768.png` and `live_1920x1080.png` show single-screen fit with no outer scrollbars and flush bottom alignment between `Scene narration` and `Live Event Timeline`.

### Entry 146 — Viewport 2, step 3: fit Live Monitor via flex min-h-0 and bounded desktop max-h
- **What & Why:**
  - Updated `frontend/src/pages/LiveMonitorPage.tsx` (without touching `AppShell.tsx` or any other page) so Live Monitor bounds desktop height to `lg:max-h-[calc(100vh-2.75rem)]` (`2.75rem` = `AppShell.tsx:137` `h-11` header), makes the header (`shrink-0`), grid (`lg:min-h-0 flex-1 lg:grid-rows-[minmax(0,1fr)]`), left column (`flex min-h-0 flex-col gap-3`), video card (`flex min-h-0 shrink flex-col`), status/stat rows (`shrink-0`), and narration card (`shrink-0`) cooperate under CSS Flexbox without any magic `481` constant, and gives the video container `h-[46vh] min-h-[240px] max-h-[46vh] shrink`.
  - On tall viewports video keeps `46vh`; on shorter desktop viewports it shrinks cleanly down to `min-h-[240px]` to absorb remaining vertical space without overflowing `document.documentElement` or adding a second scrollbar while keeping `"Scene narration"` (`6` rows, `max-h-[120px]`) and `"Live Event Timeline"` (`lg:inset-0` single internal scroll) untouched.
- **Verification:** `npx tsc --noEmit` (`0`), `npm run build` (`0`), and `pytest tests/test_viewport2_fit.py tests/test_narration1_history.py tests/test_uimin_step1_timeline_scroll.py -q` passed (`9 passed in 40.86s`, `step3_test_after_exit.txt`: `0`; `test_uimin_step1_timeline_scroll.py` diff = empty).

### Entry 145 — Viewport 2, step 2: add Viewport 2 fit tests before fix
- **What & Why:**
  - Updated `backend/tests/test_narration1_history.py` assertion to `min(0.40 * height, 230) <= diag["videoHeight"] <= 0.46 * height + 1` so smaller viewports can shrink video height to fit without overflowing while staying at least `min(0.40 * height, 230)` and at most `46vh`.
  - Added `backend/tests/test_viewport2_fit.py` (`test_live_monitor_fits_viewport` across `1920x950`, `1536x730`, `1440x780`, `1366x768`, `1280x720`, `1440x900`, `1920x1080` with 6 narrations and 35 events, reusing `_seed_events_and_narrations` unchanged) asserting `docScrollHeight <= docClientHeight + 2`, `len(scrollableAncestors) == 1`, `blankBelowTimeline <= 24`, `narRows == 6`, and `videoHeight >= 230`.
- **Verification (before fix):** `pytest tests/test_viewport2_fit.py tests/test_narration1_history.py -q` failed cleanly at the 4 small viewports (`4 failed, 4 passed in 46.07s`, `step2_test_before_exit.txt`: `1` — `1536x730: 817>730`, `1440x780: 840>780`, `1366x768: 834>768`, `1280x720: 812>720`).

### Entry 144 — Viewport 2, step 1: diagnose 1366x768 non-video height breakdown
- **What & Why:** Diagnosed the ~`481 px` non-video vertical chrome at `1366x768` (`data/test_outputs/viewport2/breakdown.txt`, no code changes). Total `docScrollHeight = 834 px` (`overflowPx = 66 px`) splits into `353.27 px` video container ([LiveMonitorPage.tsx:644](frontend/src/pages/LiveMonitorPage.tsx), `h-[46vh] max-h-[46vh]`) and `480.73 px` non-video height (`44 px` [AppShell.tsx:137](frontend/src/components/shell/AppShell.tsx) header + `67 px` [LiveMonitorPage.tsx:576](frontend/src/pages/LiveMonitorPage.tsx) header row + `16 px` `space-y-4` gap + `133 px` video card chrome/status/stat row + `12 px` `space-y-3` gap + `193 px` narration card + `16 px` `pb-4`).
- **Root Cause:** [AppShell.tsx:42,136,172](frontend/src/components/shell/AppShell.tsx) uses unbounded `min-h-screen` and [LiveMonitorPage.tsx:575](frontend/src/pages/LiveMonitorPage.tsx) has no desktop viewport height bound, while [LiveMonitorPage.tsx:644](frontend/src/pages/LiveMonitorPage.tsx) pins `h-[46vh]` regardless of remaining vertical space.

### Entry 143 — Viewport 1, step 3: measurements
- **What & Why:** Ran measurement-only Playwright pass (`data/test_outputs/viewport1/measure.py`, no source or test edits) against the built `frontend/dist` bundle with `test.mp4` connected, `vlm_interval_sec=300.0`, throwaway DB, and `_seed_events_and_narrations(..., event_count=35, desc_count=8)` across 5 desktop viewports (`1920x950`, `1536x730`, `1440x780`, `1366x768`, `1280x720`), capturing `measure.txt` and dark screenshots `live_<W>x<H>.png`.
- **Result Table (`OK` requires `overflowPx <= 2`, `video >= 40%`, `blank band <= 24`):**
  | Viewport | `overflowPx` | `video %` | `narListClientHeight` | `blank band` | `scrollableAncestors` | Status |
  |---|---:|---:|---:|---:|---:|---|
  | `1920x950` | `0` | `46.0%` | `120` | `17` | `1` | `OK` |
  | `1536x730` | `87` | `46.0%` | `120` | `17` | `2` | `FAIL` |
  | `1440x780` | `60` | `46.0%` | `120` | `17` | `2` | `FAIL` |
  | `1366x768` | `66` | `46.0%` | `120` | `17` | `2` | `FAIL` |
  | `1280x720` | `92` | `46.0%` | `120` | `17` | `2` | `FAIL` |

### Entry 142 — Video 1, step 2: Final verification, 1440x900 dark screenshot, and clean port sign-off
- **What & Why:** Closed out `"Video 1"` after restoring `46vh` video container height and `120px` narration list max height by verifying zero lingering repo processes or listeners, confirming clean TypeScript/Vite builds, passing all `90` tests in `pytest -q`, and capturing the `1440x900` dark AFTER screenshot of Live Monitor running with 6 narrations.
- **Verification:** `step2_processes.txt` (`NO_REPO_PROCESSES_RUNNING`), `step2_ports.txt` (`PORT CHECK RAN: 0 listeners across ports 3000, 5173, 8000, 8554, 8888`, `PORTS_EXIT=0`), `step2_tsc_exit.txt` (`0`), `step2_build_exit.txt` (`0`), `step2_pytest.txt` (`90 passed in 162.25s (0:02:42)`, `step2_pytest_exit.txt` `0`), and `data/test_outputs/video1/after/live_running_6_narrations_1440x900_dark.png` (`step2_screenshots_exit.txt`: `0`); `data\godseye.db` remained untouched (`LastWriteTime` `12/2/2026 3:16:07 PM`).

### Entry 141 — Video 1, step 1: Restore 46vh video container height and bound narration list to 120px
- **What & Why:**
  - Restored `frontend/src/pages/LiveMonitorPage.tsx` video container to `h-[46vh] max-h-[46vh]` (replacing `aspect-video max-h-[34vh]`, so the container reaches `46vh` at both `1440x900` = `414px` and `1920x1080` = `496.8px` instead of being capped at `391.86px` by `aspect-video` inside `max-w-6xl`, while `<canvas className="max-h-full max-w-full object-contain" />` preserves video aspect ratio).
  - Reduced the `"Scene narration"` scroll container `max-h` from `220px` to `120px` (`max-h-[120px]` — `220px` overflowed `1440x900` at `935px` and `130px` overflowed at `905px`; `120px` yields `docScrollHeight == docClientHeight` at both `1440x900` and `1920x1080` with `blankBelowTimelinePx == 17`).
  - Extended `backend/tests/test_narration1_history.py` (`test_scene_narration_last_6_current_run_and_layout_fit`) to assert `videoHeight >= 0.40 * height` at both `1440x900` and `1920x1080`, and widened `narListMaxHeight` lower bound from `180` to `120` to match `max-h-[120px]`.
- **Verification (test-first):** Failed before fix on `34vh` (`step1_test_before_exit.txt`: `1` — `Video container height too small at 1440x900: 306 < 360.0`); after fix, `npx tsc --noEmit` (`0`), `npm run build` (`0`), `step1_measure_120px.txt` (`1440x900`: `900/900`, video `414px`, narration `120px`, blank `17px`; `1920x1080`: `1080/1080`, video `496.8px`, narration `120px`, blank `17px`), and `test_narration1_history.py` + `test_uimin_step1_timeline_scroll.py` passed (`2 passed in 29.79s`, `step1_test_after_exit.txt`: `0`).

### Entry 140 — Narration 1, step 4: Final verification, screenshots, and clean port sign-off
- **What & Why:** Closed out `"Narration 1"` across Steps 1–3 by verifying zero lingering repo processes or listeners, confirming clean frontend TypeScript/Vite builds, re-running the full backend + Playwright suite (`90 passed in 161.18s`), and capturing `1440x900` dark and light AFTER screenshots of Live Monitor (running with 6 current-run narrations) and Sources (stopped vs connected metrics).
- **Verification:** `step4_processes.txt` (`NO_REPO_PROCESSES_RUNNING`), `step4_ports.txt` (`PORT CHECK RAN: 0 listeners across ports 3000, 5173, 8000, 8554, 8888`, `PORTS_EXIT=0`), `step4_tsc_exit.txt` (`0`), `step4_build_exit.txt` (`0`), `step4_pytest.txt` (`90 passed in 161.18s`, `step4_pytest_exit.txt` `0`), and `data/test_outputs/narration1/after/*.png` (`step4_screenshots_exit.txt`: `0`); `data\godseye.db` remained untouched (`LastWriteTime` `12/2/2026 3:16:07 PM`).

### Entry 139 — Narration 1, step 3: Show dashes for Cap/Det/Tracks when source is not connected
- **What & Why:**
  - Updated `frontend/src/pages/SourcesPage.tsx` so each source card renders `"Cap: –"`, `"Det: –"`, and `"Tracks: –"` whenever `src.state !== "connected"` (`!isLive`), matching Live Monitor's stopped-metric behaviour instead of displaying `0.0 fps` and `0` for stopped/offline cameras, while continuing to render live numeric values when connected.
- **Verification (test-first):** Added `backend/tests/test_narration1_sources_dash.py` (`test_sources_stopped_metrics_display_dashes`) comparing a connected file source and a stopped RTSP source on `/sources` at `1440x900`. Failed before fix (`step3_test_before_exit.txt`: `1` — `Expected 'Cap: –' in stopped source card, got ... Cap: 0.0 fps Det: 0.0 fps Tracks: 0`); after fix, `npx tsc --noEmit` (`0`), `npm run build` (`0`), and `pytest tests/test_narration1_sources_dash.py -q` passed (`1 passed in 18.41s`, `step3_test_after_exit.txt`: `0`).

### Entry 138 — Narration 1, step 2: Add start.ps1/start.bat single-command launcher and update README
- **What & Why:**
  - Added `start.ps1` (with `-NoBrowser` switch) and `start.bat` at repo root to launch backend (`backend\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000`) and frontend (`npm run dev` on `http://127.0.0.1:5173`) together from one command, redirecting logs to `data\logs\backend.log` and `data\logs\frontend.log`.
  - Checks ports `8000` and `5173` upfront without killing existing processes (refuses with a clear error message if busy), polls `http://127.0.0.1:8000/api/health` and `http://127.0.0.1:5173` for HTTP `200` up to `120 s` (printing the last 20 log lines on early exit or timeout), opens `http://127.0.0.1:5173` unless `-NoBrowser`, prints `"GodsEyE is running at http://127.0.0.1:5173 - press Ctrl+C to stop"`, and stops both process trees cleanly in `finally` on exit.
  - Updated `README.md` (`Running GodsEyE`) to document `.\start.ps1` / `start.bat` as the primary launch command with a brief `"Manual start (two terminals): ..."` option.
- **Verification:** Verified with throwaway `GODSEYE_DB_PATH` (`data\test_outputs\narration1\tmp_step2.db`, leaving `data\godseye.db` untouched): `-NoBrowser` reached `http://127.0.0.1:5173` in `6.62 s` and `http://127.0.0.1:8000/api/health` in `27.2 s` (banner at `27.71 s`), created both log files, and left `0` listeners on `8000`/`5173` after stopping (`step2_start_ok_exit.txt`: `0`). Busy-port test on `8000` exited `1` with `"Error: Port(s) 8000 already in use. Stop the existing process and try again."` while keeping the existing listener alive (`blocker_still_alive=True`, `step2_busy_port_exit.txt`: `1`).

### Entry 137 — Narration 1, step 1: Show last 6 current-run scene narrations in bounded scrollable list
- **What & Why:**
  - Added named constant `NARRATION_HISTORY = 6` in `frontend/src/pages/LiveMonitorPage.tsx` and updated `LiveMonitorPage` so `"Scene narration"` fetches up to `6` descriptions for the active source (`from_ts_ms = runStartedMs` using existing `GET /api/descriptions` `from_ts_ms` support) and keeps the latest `6` newest-first across live `/ws/feed` `"description"` updates (ignoring other sources, items older than `runStartedMs`, and duplicate IDs).
  - Each row renders `firstSentence(item.summary)` alongside a monospace relative age (`formatDescriptionAge(item.timestamp_ms, nowMs)`) with provider/model/latency in its `title` attribute, keeping `"AI-generated"` once in the panel header; stopping or disconnecting clears the list back to `"Waiting for scene description..."`.
  - Bounded the narration list cleanly (`min-h-0 max-h-[220px] divide-y divide-border/50 overflow-y-auto pr-1`) and constrained the video preview (`max-h-[34vh]`) so with 6 narrations and 30+ timeline events `document.documentElement.scrollHeight == clientHeight` at both `1440x900` (`900 == 900`) and `1920x1080` (`1080 == 1080`), leaving `test_uimin_step1_timeline_scroll.py` passing unchanged (`blankBelowTimelinePx = 17`, single scroll ancestor `["div"]`).
- **Verification (test-first):** `backend/tests/test_narration1_history.py` failed before edit (`1 failed in 13.92s` — `Expected 6 narration rows at 1440x900, got 1`); after edits `npx tsc --noEmit` (`0`), `npm run build` (`0`), and `test_narration1_history.py` + `test_uimin_step1_timeline_scroll.py` + `test_uimin_step4_live_minimal.py` + `test_ui_polish_playwright.py` all passed (`6 passed in 59.77s`).

### Entry 136 — UI Minimal, step 7: Final verification, port check, and regression sign-off
- **What & Why:** Closed out "UI Minimal" after Steps 0–6 by stopping any lingering repo processes, verifying 0 open listeners across ports `3000, 5173, 8000, 8554, 8888`, re-running frontend TypeScript check and Vite production build, and re-running the full backend + Playwright test suite (`88 passed in 152.23s`).
- **Verification:** `step7_processes.txt` (`NO_REPO_PROCESSES_RUNNING`), `step7_ports.txt` (`PORT CHECK RAN`, `0 listeners across ports 3000, 5173, 8000, 8554, 8888`, `PORTS_EXIT=0`), `step7_tsc_exit.txt` (`0`), `step7_build_exit.txt` (`0`), `step7_pytest.txt` (`88 passed in 152.23s`, `step7_pytest_exit.txt` `0`).

### Entry 135 — UI Minimal, step 6: Verify UI minimalism, Playwright suite, contrast, and screenshots
- **What & Why:**
  - Updated ONLY lines `236` and `238` in `backend/tests/test_ui_polish_playwright.py`: `Latency:` is now verified via `[title*='Latency:']` tooltip attributes and the runtime indicator via `[data-testid='runtime-status-indicator']` (`title` contains `VLM:`, visible text is `"Ready"` / `"AI offline"` / `"Connecting"`), keeping `"AI-generated"` and `\d+ (s|min|h) ago` intact. Also extended `Step1`/`Step2` Playwright connection wait deadlines to `45s` (`test_uimin_step1_timeline_scroll.py`, `test_uimin_step2_stopped_metrics.py`) so OpenCV's `30s` FFmpeg RTSP teardown after `test_ui_polish_playwright.py` never starves `test.mp4` startup in full-suite runs.
  - Ran full `pytest -q` (`88 passed in 154.50s`, exit `0`, including `test_ui_polish_playwright.py` `2 passed in 26.33s`, `test_uireset2_step1_theme.py`, and `test_uireset_step3_webcam_reuse.py`).
  - Re-ran `metrics.py after` across `1440x900` and `1920x1080` in Dark and Light modes: `uppercase=0` and `emoji=0` on all views; `live_empty` `386 → 112` chars (`-71.0%`), `live_running` `1519 → 547` (`-64.0%` at `1440x900`) and `1609 → 514` (`-68.1%` at `1920x1080`), `live_stopped` `1745 → 348` (`-80.1%`), `events` `1650 → 1403` (`-15.0%`), `sources` `551 → 412` (`-25.2%`), `modules` `1377 → 1157` (`-16.0%`), `settings` `703 → 513` (`-27.0%`); monospace restricted strictly to telemetry numbers, timestamps, IDs, coordinates, env keys, and paths/URIs.
  - Ran WCAG contrast audit (`data/test_outputs/uimin/step6_contrast_audit.py`) across all 7 screens in Dark and Light modes: Dark `152/152` pass (`fail=0`, min ratio `6.91`), Light `192/192` pass (`fail=0`, min ratio `5.02`); visually inspected all 7 dark `after` screenshots at `1440x900`.

### Entry 134 — UI Minimal, step 5: Apply minimal typography and icon cleanup across all pages
- **What & Why:**
  - Removed uppercase CSS labels (`uppercase`, `tracking-wider`, `tracking-widest`), decorative emojis (`0` hits), and `font-mono` on prose/labels/nav links across `BrandMark.tsx`, `Primitives.tsx`, `Sidebar.tsx`, `EventsSearchPage.tsx`, `SettingsPage.tsx`, `SourcesPage.tsx`, and `ModulesPage.tsx` (active UI scan: `emoji_hits=0`, `label_hits=0`, down from `label_hits=32`).
  - Renamed `"GODSEYE"` brand text to `"GodsEyE"` (`Plus Jakarta Sans` semibold), kept icons strictly on sidebar navigation links, theme toggle, and icon-only buttons (`Edit source`, `Delete source`, `Close dialog`), flattened nested border boxes in `EventsSearchPage.tsx` and `SettingsPage.tsx`, shortened page subtitles to `<= 8` words, and changed module/source status badges to sentence/lowercase text (`Enabled`/`Disabled`, `{src.state}`/`{src.kind}`).
  - Verified clean TypeScript check (`npx tsc --noEmit`, exit `0`), production build (`npm run build`, exit `0`), and Playwright suite (`test_uimin_step1_timeline_scroll.py`, `test_uimin_step2_stopped_metrics.py`, `test_uimin_step3_status_header.py`, `test_uimin_step4_live_minimal.py`, `test_uireset2_step1_theme.py`, `test_uireset_step3_webcam_reuse.py`: `8 passed in 61.48s`, exit `0`).

### Entry 133 — UI Minimal, step 4: Minimize Live Monitor content and filter timeline to current run
- **What & Why:**
  - Exposed `started_at` (ISO-8601 UTC millisecond string) on `SourcePublic` (`backend/app/capture/base.py`) set in `SourceManager._start_workers_locked` and cleared in `_stop_workers_locked` (`backend/app/capture/manager.py`), mirrored on `SourceItem` (`frontend/src/types/api.ts`).
  - Updated `LiveMonitorPage.tsx` so: (1) Live Event Timeline filters both initial `fetchEvents` (`from_ts_ms`) and live `/ws/feed` events to `selectedSource.id` and `>= started_at` when running, showing `"No events yet"` when stopped or empty without pulling historical SQLite rows (which remain on Events page); (2) timeline cards show only plain-language titles (`"Person entered"`, `"Person left"`, `"Count changed 0 → 1"`, `"Person stationary 10 s"`, or module equivalents from real `object_class`/`metadata`), timestamp, and thumbnail without `core.event_engine · conf` or `#track_id`; (3) Scene narration shows only the latest single sentence, small `"AI-generated"` label, and time-ago counter with provider/model/latency moved into `title` attributes, removing `Recent Scene Notes`; (4) stopped video box displays `"Stopped"` without `"WS Idle"` / `"WS Binary Live"`; (5) the 4 telemetry stats render directly in a flat row under the video (no nested border cards); (6) the empty state displays plain foreground heading `"What are we watching today?"` (no gradient), one 6-word subtitle, and `"Add other source"` + `"Start webcam"` without eyebrow pill or shortcut grid.
  - Updated `backend/tests/test_uimin_step1_timeline_scroll.py` so its 35+ seeded events have current timestamps while running instead of simulating a stopped feed.
- **Verification (test-first):** `backend/tests/test_uimin_step4_live_minimal.py` failed before edits (`2 failed`); after edits `npx tsc --noEmit` (`0`), `npm run build` (`0`), and `test_uimin_step4_live_minimal.py` + `test_uimin_step1_timeline_scroll.py` + `test_uimin_step2_stopped_metrics.py` + `test_uimin_step3_status_header.py` all passed (`6 passed in 63.86s`). Note: `test_ui_polish_playwright.py` lines `236, 238` remain queued for Step 6a.

### Entry 132 — UI Minimal, step 3: Replace floating fixed status pill with non-overlapping header bar
- **What & Why:** Removed the `fixed top-3 right-3 z-40` overlay pill in `frontend/src/components/shell/AppShell.tsx` (which floated over page content and displayed two decorative icons plus raw `CUDA:0 · yolo11n.pt | VLM: gemini (healthy)` text). Replaced it with an in-flow top header row (`<header className="flex h-11 shrink-0 items-center justify-end gap-2 px-6">`) containing a compact status dot + `"Ready"` / `"AI offline"` indicator (`data-testid="runtime-status-indicator"`) alongside `<ThemeToggle />`, keeping full device/model/VLM info inside its `title` attribute. Adjusted `LiveMonitorPage.tsx` top padding (`pt-0 pb-3`) and empty-state wrapper (`flex-1`) to keep total desktop height within `1440x900` with zero scroll overflow.
- **Verification (test-first):** `backend/tests/test_uimin_step3_status_header.py` failed before fix (`1 failed in 25.67s` — `Legacy fixed top-3 right-3 still exists on / at 1440x900`); after fix `npx tsc --noEmit` (`0`), `npm run build` (`0`), and `test_uimin_step3_status_header.py`, `test_uimin_step1_timeline_scroll.py`, `test_uimin_step2_stopped_metrics.py`, `test_uireset2_step1_theme.py` all passed (`5 passed in 57.89s`). Note: `test_ui_polish_playwright.py` line `238` still checks `div.fixed.top-3.right-3` until updated in Step 6a.

### Entry 131 — UI Minimal, step 2: Clear stale telemetry metrics when stopped or disconnected
- **What & Why:** Audited both API (`GET /api/sources`) and frontend (`LiveMonitorPage.tsx`). While `POST /api/sources/{id}/stop` cleared `entry.capture`/`entry.pipeline`, `SourceManager._to_public` (`backend/app/capture/manager.py:105-106`) still returned unmasked `pipe.active_tracks` and summed `dropped_frames` whenever `state != "connected"` and workers existed (e.g. `reconnecting`/`error`). Meanwhile `LiveMonitorPage.tsx:161-165` retained stale `latestHeader` from the closed WebSocket stream and rendered `11.9` / `13.0` / `1` on Live Monitor tiles after Stop.
- **Fix:** Gated `active_tracks` and `dropped_frames` on `is_connected` in `SourceManager._to_public` (`backend/app/capture/manager.py:105-106`), cleared `latestHeader` whenever disconnected/unmounted in `LiveMonitorPage.tsx`, and rendered `"–"` on all 4 telemetry tiles (`Capture FPS`, `Detection FPS`, `Active Tracks`, `Dropped Frames`) whenever `selectedSource.state !== "connected"`.
- **Verification (test-first):** `backend/tests/test_uimin_step2_stopped_metrics.py` failed on both layers before fix (`2 failed in 12.82s` — `Stale active_tracks for state=stopped: 3`, UI showed `'11.9'` instead of `'–'`); after fix `2 passed in 22.51s`, `npx tsc --noEmit` (`0`), `npm run build` (`0`), full `pytest -q` (`85 passed in 111.45s`).

### Entry 130 — UI Minimal, step 1: Fix blank space and double vertical scroll in Live Event Timeline
- **Diagnosis (exact elements/classes/`file:line`):**
  1. **Blank band inside timeline card (`207.6 px` empty region at both `1920x1080` and `1440x900`):** In `frontend/src/pages/LiveMonitorPage.tsx:575`, `<div className="grid grid-cols-1 gap-6 lg:grid-cols-12">` defaults to `align-items: stretch`, stretching the timeline `<Card className="flex flex-col p-4 lg:col-span-4">` (`LiveMonitorPage.tsx:718`) to match the left column (`889.6 px`). Inside that card, `LiveMonitorPage.tsx:729` hard-capped the scroll list with `max-h-[620px]` (`className="sidebar-scrollbar mt-3 max-h-[620px] flex-1 space-y-2 overflow-y-auto pr-1"`), stopping it at `620 px` while the parent `Card` stretched to `889.6 px` (`207.6 px` empty black void beneath the scroll area).
  2. **Double vertical scrollbars at `1440x900`:** `LiveMonitorPage.tsx:531` (`pt-14 pb-10 space-y-6`) plus unconstrained `aspect-video` (`LiveMonitorPage.tsx:602`) and narration spacing stretched the left column to `1079 px` at `1440x900` (`document.documentElement.scrollHeight = 1079` vs `clientHeight = 900`), producing both outer `<html>` page scrolling and inner `div.overflow-y-auto` timeline scrolling (`scrollableCount = 2`; additionally `AppShell.tsx:113` `<main>` has `overflow-x-hidden` computing `overflow-y: auto` with `AppShell.tsx:169` `min-h-screen`).
- **Fix:** Wrapped the right column in `<div className="lg:relative lg:col-span-4">` with `<Card className="flex h-[520px] flex-col p-4 lg:absolute lg:inset-0 lg:h-auto">` and removed `max-h-[620px]` in favor of `min-h-0 flex-1 overflow-y-auto` (`frontend/src/pages/LiveMonitorPage.tsx`), matching the left column height exactly with zero blank region, and tightened container/video height (`pt-12 pb-4 space-y-3`, `max-h-[34vh]`) so the desktop workspace fits inside `1440x900` with a single vertical scroll container.
- **Verification (test-first):** `backend/tests/test_uimin_step1_timeline_scroll.py` failed before fix (`1 failed in 31.03s` — `Double vertical scrollbars at 1440x900: 2 <= 1`); after fix `1 passed in 24.85s`, `npx tsc --noEmit` (`0`), `npm run build` (`0`), full `pytest -q` (`83 passed in 94.50s`).

### Entry 129 — UI Minimal, step 0: Baseline UI screenshots, metrics, and pytest count
- **What & Why:** Collected baseline pytest count (`82` tests) and created `data/test_outputs/uimin/metrics.py` to capture dark-mode screenshots at both `1440x900` and `1920x1080` across Live Monitor (empty, running with `test.mp4`, and stopped), Events, Sources, Settings, and Modules, along with visible character count, uppercase element count, unique computed `fontFamily` set, monospace element count, and emoji count.
- **Baseline Metrics (`1440x900` / `1920x1080`):** Live empty `386` / `386` chars (`3` uppercase, `7` mono); Live running `1519` / `1609` chars (`5` uppercase, `62` mono); Live stopped `1745` / `1728` chars (`5` uppercase, `68`/`63` mono); Events `1650` / `1660` chars (`2` uppercase, `82` mono); Sources `551` / `552` chars (`6` uppercase, `23` mono); Modules `1377` / `1378` chars (`13` uppercase, `29` mono); Settings `703` / `703` chars (`11` uppercase, `28` mono); `2` font families (`Plus Jakarta Sans`, `JetBrains Mono`), `0` emojis. Note: `live_stopped` already showed stale `12.3` / `12.5` / `1` telemetry values in the baseline capture.

### Entry 128 — Warmup 1, step 6: Final cleanup, port verification, and regression suite
- **What & Why:** Closed out Warmup 1 after Steps 1–5 by verifying zero lingering repo processes, confirming 0 open listeners across ports `3000, 5173, 8000, 8554, 8888`, re-running frontend `tsc --noEmit` and `npm run build` (confirming `frontend/tsconfig.tsbuildinfo` remains untracked and ignored), and running the full backend pytest suite (`82` tests).
- **Verification:** `step6_processes.txt` (`NO_REPO_PROCESSES_RUNNING`), `step6_ports.txt` (`PORT CHECK RAN`, `PORTS_EXIT=0`, `0 listeners`), `step6_tsc_exit.txt` (`0`), `step6_build_exit.txt` (`0`), `step6_pytest.txt` (`82 passed in 67.18s`, `STEP6_PYTEST_EXIT=0`).

### Entry 127 — Warmup 1, step 5: Verify after-fix dropped_frames across cold backend starts
- **What & Why:** Re-ran the exact 3-run Case A (no browser) and 3-run Case B (Playwright Live Monitor open) benchmark (`data/test_outputs/warmup1/step2_baseline_drops.py step5`, cold backend & throwaway DB per run) after adding startup detector warm-up.
- **Results:** Final `dropped_frames` dropped from `138, 45, 41` to `0, 0, 0` in Case A and from `76, 73, 97` to `1, 1, 1` in Case B. Wall time from backend start to first nonzero `detection_fps` improved from `39.032s, 19.407s, 15.250s` to `11.203s, 11.688s, 12.750s` (Case A) and from `30.328s, 26.453s, 31.141s` to `14.500s, 13.016s, 14.860s` (Case B), while steady-state `capture_fps` and `detection_fps` remained ~12 FPS.

### Entry 126 — Warmup 1, step 4: Run one dummy blank-frame detector warm-up at startup
- **What & Why:** Extracted shared `_predict_frame` and added `YoloByteTracker.warmup()` in `backend/app/perception/detector.py` (`np.zeros((self._imgsz, self._imgsz, 3), dtype=np.uint8)` reading the configured `settings.yolo_imgsz = 640`), then invoked `await asyncio.to_thread(detector.warmup)` inside `lifespan` (`backend/app/main.py`) wrapped in a `try/except` that logs a single `WARNING` and lets startup continue if warm-up fails. Running one dummy model pass before `SourceManager` starts absorbs first-frame CUDA/YOLO predictor initialization cost without running ByteTrack or creating events, tracks, thumbnails, or SQLite rows.
- **Verification (test-first):** Wrote `backend/tests/test_warmup1_startup.py` first (`test_app_startup_runs_one_warmup_inference_without_side_effects`, `test_app_startup_continues_when_warmup_raises_warning`, `test_yolo_tracker_warmup_uses_blank_imgsz_frame_without_tracker_update`) and confirmed all 3 failed before edits (`3 failed in 13.68s`); after implementation all 3 passed (`3 passed in 7.49s`), `npx tsc --noEmit` (`0`), `npm run build` (`0`), and full `pytest -q` passed.

### Entry 125 — Warmup 1, step 3: Locate YoloByteTracker model load, GPU move, and first inference
- **What & Why:** Audited `backend/app/main.py`, `backend/app/perception/detector.py`, `backend/app/perception/pipeline.py`, and `backend/app/config.py` with zero code changes to pinpoint where the model initializes and first runs CUDA inference.
- **Locations:** `YoloByteTracker()` instantiated in `lifespan` (`backend/app/main.py:76`); `YOLO(model_path)` loaded and moved to `cuda:0` (`backend/app/perception/detector.py:59,61`); configured input size `settings.yolo_imgsz = 640` (`backend/app/config.py:39`, `detector.py:46`); first real inference triggered on the first captured packet in `PerceptionPipeline._run_loop` (`backend/app/perception/pipeline.py:178`) -> `self._model.predict(...)` (`backend/app/perception/detector.py:134-141`).

### Entry 124 — Warmup 1, step 2: Measure baseline startup dropped_frames across cold backend starts
- **What & Why:** Ran 3 cold-start runs each for Case A (no browser) and Case B (Playwright Live Monitor open) using `data/test_outputs/warmup1/step2_baseline_drops.py` (copied from `uireset2/step4_dropped_diag.py`) with `test.mp4` (`12 fps`) and throwaway SQLite DBs, sampling `/api/sources` once per second for 15 s without changing any code.
- **Verification:** Baseline final `dropped_frames` / wall time from backend start to first nonzero `detection_fps`: Case A `138 (39.032s), 45 (19.407s), 41 (15.250s)`; Case B `76 (30.328s), 73 (26.453s), 97 (31.141s)`. Steady-state `detection_fps` settled near ~12 FPS with zero additional drops once cold first-frame inference finished.

### Entry 123 — Warmup 1, step 1: Untrack and gitignore frontend/tsconfig.tsbuildinfo
- **What & Why:** Removed `frontend/tsconfig.tsbuildinfo` from git tracking (`git rm --cached`) and added it to `.gitignore` because `tsc -b` inside `npm run build` rewrites this incremental build cache on every build, causing noisy working-tree diffs.
- **Verification:** Rebuilt `frontend` (`npx tsc --noEmit` exit `0`, `npm run build` exit `0`), confirmed `frontend/tsconfig.tsbuildinfo` exists on disk while `git --no-pager status` reports a clean working tree (`nothing to commit, working tree clean`).

### Entry 122 — UI Reset 2, step 5: Final checks, port cleanup, and regression verification
- **What & Why:** Closed out UI Reset 2 after Steps 1–4 by checking and ensuring zero lingering repo processes, verifying 0 listeners across ports `3000, 5173, 8000, 8554, 8888`, and re-running the full frontend type-check (`npx tsc --noEmit`), production Vite build (`npm run build`), and complete backend test suite (`pytest -q`).
- **Verification:** `step5_processes.txt` (`NO_REPO_PROCESSES_RUNNING`), `step5_ports.txt` (`PORT CHECK RAN`, `PORTS_EXIT=0`, `0 listeners`), `step5_tsc_exit.txt` (`0`), `step5_build_exit.txt` (`0`), `step5_pytest.txt` (`79 passed in 78.25s`, `STEP5_PYTEST_EXIT=0`).

### Entry 121 — UI Reset 2, step 4: Diagnose dropped_frames as warm-up-only CaptureWorker.latest_slot overwrites
- **What & Why:** Audited all `dropped_frames` / `dropped_count` sites (`backend/app/capture/base.py:95,101-108,119,127-128,199`, `worker.py:37,358`, `pipeline.py:49,120,157-161,221-224,244,279,299`, `manager.py:84-88,106`, `routes_streams.py:25`, `overlay.py:31,129`) and sampled `test.mp4` (`12 fps`, `frame_skip=1`) once per second for `30 s` without changing any application code. Without a browser, `dropped_frames` rose `0 -> 8` in `t=0..1s` and stayed flat at `8` through `t=30s`. With Playwright Live Monitor open, `dropped_frames` rose `0 -> 11 -> 20 -> 32 -> 37` across `t=0..4s` while `detection_fps` warmed up (`0.0` until `t=4s`), then stayed flat at `37` through `t=30s`.
- **Conclusion:** Drops occur exclusively during cold startup warm-up in `CaptureWorker.latest_slot` (`LatestSlot.put()` when `CaptureWorker` produces frames every `~83.3 ms` while `PerceptionPipeline` runs initial YOLO/CUDA warm-up and initial frame/thumbnail work), not steady-state streaming and not browser-side WS delivery (`annotated_slot` has `track_drops=False`). No code changes made.

### Entry 120 — UI Reset 2, step 3: Restore Modules page and Sources card link without adding sidebar navigation
- **What & Why:** Moved `frontend/src/_parked/ModulesPage.tsx` back to `frontend/src/pages/ModulesPage.tsx`, added `/modules` routing with `?source=<id>` query parsing and sync in `frontend/src/App.tsx`, added `data-source-id` and a `"Modules"` button on every source card in `frontend/src/pages/SourcesPage.tsx`, and replaced all legacy CSS variables and hardcoded colors in `ModulesPage.tsx` with Arch-Nemesis semantic classes (`border-border`, `border-line-strong`, `bg-page-bg`, `bg-surface-input`, `text-foreground`, `text-muted-foreground`, `fill="var(--brand-accent)" fillOpacity={0.22}`). Kept `frontend/src/components/shell/Sidebar.tsx` untouched with only the 4 navigation links (`Live Monitor`, `Events`, `Sources`, `Settings`) and kept `TriggersPage` parked in `frontend/src/_parked/TriggersPage.tsx` with `/triggers` falling back to Live Monitor.
- **Verification:** Updated `backend/tests/test_ui_polish_playwright.py:291-325` before editing the frontend and confirmed it failed (`TimeoutError` waiting for `"Modules"` button), confirmed 0 legacy color/var grep hits on `ModulesPage.tsx`, passed `npx tsc --noEmit` (`0`), `npm run build` (`0`), `pytest tests/test_ui_polish_playwright.py -q` (`2 passed in 31.74s`), full `pytest -q` (`79 passed in 70.60s`), and captured `1440x900` dark & light screenshots (`data/test_outputs/uireset2/step3_modules_dark.png`, `step3_modules_light.png`).

### Entry 119 — UI Reset 2, step 2: Improve light-mode hero headline gradient start contrast
- **What & Why:** Updated ONLY the light-mode hero headline gradient start color in `frontend/src/pages/LiveMonitorPage.tsx:448` from `from-[#E87532]` (`2.77:1` on `#F7F6F2`, below WCAG 3.0 large-text threshold) to `from-[#C95F2B]` (`3.77:1` on `#F7F6F2`, passing WCAG large text `>= 3.0:1`) while keeping `to-[#B94E25]` (`4.65:1`), all dark-mode tokens/gradients, and `frontend/src/styles/tokens.css` untouched. **Deliberate deviation from Arch-Nemesis:** darkened only the light-mode hero second-line start stop `#E87532` -> `#C95F2B` specifically for WCAG large-text contrast compliance without altering any shared CSS variable or theme token.
- **Verification:** Copied audit script to `data/test_outputs/uireset2/step2_visual_audit.py` (original `uireset/step4_visual_audit.py` unchanged), ran `npx tsc --noEmit` (`0`), `npm run build` (`0`), visual contrast audit (`Dark: min_ratio=6.91, <4.5 count=0`; `Light: min_ratio=3.77 at 60px grad1 #C95F2B, <4.5 count=1, all normal text >= 4.65`), and full `pytest -q` (`79 passed in 72.84s`).

### Entry 118 — UI Reset 2, step 1: Verify dark/light theme persistence and pre-mount initialization
- **What & Why:** Added Playwright verification (`backend/tests/test_uireset2_step1_theme.py`) proving that with empty `localStorage["arch-theme"]` every main page (`/`, `/events`, `/sources`, `/settings`) boots in `"dark"` (`<html class="dark">`), toggling sets `localStorage["arch-theme"] == "light"` and computes `#F7F6F2` (`rgb(247, 246, 242)`), reloading keeps `"light"` already on `<html>` pre-React (`document.readyState === "interactive"` with empty `#root` and at `DOMContentLoaded`), and toggling back sets `"dark"` and `#111111` (`rgb(17, 17, 17)`). Verified `public/theme-init.js` works via a temporary mutation test (`"arch-theme"` -> `"x-theme"`, built `dist`, confirmed `TimeoutError` failure) and reverted it cleanly.
- **File:Line Citations:** `frontend/public/theme-init.js:3-14`, `frontend/index.html:2,7`, `frontend/src/lib/useTheme.ts:5,16-39,65-76`, `frontend/src/components/ui/ThemeToggle.tsx:9-32`, `frontend/src/components/shell/AppShell.tsx:81,110`.
- **Verification:** `pytest tests/test_uireset2_step1_theme.py -q` (`1 passed`), temporary mutation fail (`1 failed`), clean revert (`git diff` empty), `npx tsc --noEmit` (`0`), `npm run build` (`0`), full `pytest -q` (`79 passed in 69.63s`).

### Entry 117 — UI Reset, step 6: Final cleanup, port check, and regression verification
- **What & Why:** Closed out UI Reset after Steps 1–5 by stopping any lingering repo processes, verifying zero listeners on ports `3000, 5173, 8000, 8554, 8888`, and re-running the full frontend type-check, production Vite build, and complete backend pytest suite.
- **Verification:**
  - Repo process cleanup (`step6_processes.txt`): `NO_REPO_PROCESSES_RUNNING`.
  - Port check (`step6_ports.txt`): `LISTENER_COUNT=0` (`STEP6_PORTS_EXIT=0`).
  - Frontend type-check & build: `npx tsc --noEmit` (`EMPTY`, `STEP6_TSC_EXIT=0`) and `npm run build` (`2177` modules transformed, `built in 3.88s`, `STEP6_BUILD_EXIT=0`).
  - Backend full suite: `pytest -q` -> `78 passed in 55.99s` (`STEP6_PYTEST_EXIT=0`, `step6_pytest.txt`).

### Entry 116 — UI Reset, step 5: Verify real webcam flow and reuse in new UI
- **What & Why:** Tested the rebuilt UI against the live physical webcam (`index 0`) on an isolated throwaway database (`step5_webcam_test.py`, `STEP5_EXIT=0`): clicked `"Start webcam"`, waited `20 s`, captured `step5_webcam_20s.png` showing live YOLO overlay (`#2 person 0.90`), 4 metrics tiles, `Live Event Timeline` thumbnails, and live Gemini scene narration (`2 s ago`, `Latency: 1173 ms`), then clicked `"Stop"` and `"Start webcam"` again to verify single-webcam reuse.
- **How & Findings:** At `t=20s`: `total_sources=1`, `webcam_count=1`, `state=connected`, `capture_fps=15.13`, `detection_fps=15.4`, `active_tracks=1`, `dropped_frames=45`, `driver_props=[(-1.0, 'YUY2', -6.0, -1.0)]` (`step5_webcam.txt`). After clicking `"Stop"` and `"Start webcam"` again: `total_sources=1`, `webcam_count=1` reusing the exact same source ID (`capture_fps=16.4`, `detection_fps=17.22`, `last_error=None`).

### Entry 115 — UI Reset, step 4: Verify Arch-Nemesis visual parity, CSS tokens, pixel cleanup, and contrast
- **What & Why:** Captured 1440x900 dark and light screenshots of GodsEyE across Live Monitor (empty & streaming `test.mp4`), Events, Sources, and Settings alongside Arch-Nemesis (`/` and `/history`), ran automated CSS variable, green-pixel cluster, and WCAG contrast audits (`step4_visual_audit.py`), and inspected every side-by-side PNG (`step4_visual_review.txt`). Exposed `--radius-md` directly in `:root` (`tokens.css`) and tightened the status-pill pipe contrast (`AppShell.tsx`) so GodsEyE matches Arch-Nemesis at 0 token diffs (`58/58` vars) with `>= 4.65:1` contrast across all GodsEyE text.
- **How & Findings:** Token check: `TOTAL_VARS=58 DIFF_COUNT=0` (`step4_token_comparison.txt`). Pixel check excluding `<canvas>`/`<img>`: `ANY_SAT20_CLUSTER_GT_1PCT=False`, max cluster `0.1836%` (`step4_pixel_check.txt`). Contrast check (`step4_contrast_summary.txt`): Dark mode `138` elements, `<4.5 count=0`, `min_ratio=6.91`; Light mode `157` elements, `<4.5 count=1`, `min_ratio=2.77` strictly from Arch-Nemesis's own light gradient stop `#E87532` (`watching today?`). Verified `npx tsc --noEmit` (`STEP4_TSC_EXIT=0`), `npm run build` (`2177` modules built in `5.47s`, `STEP4_BUILD_EXIT=0`), and `pytest -q` (`78 passed in 64.67s`, `STEP4_PYTEST_EXIT=0`).

### Entry 114 — UI Reset, step 3: Simplify Live Monitor, clean Sidebar, and enforce single webcam reuse
- **What & Why:** Cut Live Monitor actions down to only `"Start webcam"` (replaced by `"Stop"` while running) and `"Add other source"` (inline modal supporting `file` / `rtsp` sources that starts and switches the feed immediately), removed the source selector strip, `WebSocket / MJPEG / Start Feed` row, `Frame #` 5th tile, and Sidebar `"YOUR WORKSPACE"` search/source list, and enforced single `(kind="webcam", uri="0")` reuse in both backend (`SourceManager.create_source` + `routes_sources.py`) and UI (`LiveMonitorPage.tsx` + deduped `SourcesPage.tsx`).
- **How & Findings:** Added `backend/tests/test_uireset_step3_webcam_reuse.py` first and observed it fail before the backend change (`STEP3_REUSE_BEFORE_EXIT=1`, duplicate webcam IDs), then verified it pass after (`STEP3_REUSE_AFTER_EXIT=0`, `1 passed in 12.68s`). Verified `npx tsc --noEmit` (`STEP3_TSC_EXIT=0`), `npm run build` (`2177` modules built in `2.90s`, `STEP3_BUILD_EXIT=0`), and full `pytest -q` (`78 passed in 60.11s`, `STEP3_PYTEST_EXIT=0`).

### Entry 113 — UI Reset, step 2: Replace palette with Arch-Nemesis dark/light tokens and add ThemeToggle
- **What & Why:** Replaced GodsEyE's dark-green palette and hard-coded emerald/teal/lime classes/gradients across `frontend/` with Arch-Nemesis's exact dark (`:root`/`.dark`) and light (`html.light`) design tokens, typography/radius variables, neutral studio dot/line grids, status semantics (`--status-success*`, `--status-warning*`, `--status-error*`, `--destructive`), and added `ThemeToggle` (`localStorage` key `"arch-theme"`, defaults to `"dark"`, pre-paint `theme-init.js`).
- **How & Findings:** Updated `frontend/src/styles/tokens.css`, `frontend/index.html`, `frontend/public/theme-init.js`, `frontend/src/lib/useTheme.ts`, `frontend/src/components/ui/ThemeToggle.tsx`, `BrandMark.tsx`, `Primitives.tsx`, `AppShell.tsx`, `Sidebar.tsx`, and all pages (`LiveMonitorPage.tsx`, `SourcesPage.tsx`, `EventsSearchPage.tsx`, `SettingsPage.tsx`, plus `_parked/` pages) so zero non-Arch green/gradient tokens remain (`step2_green_search_after.txt`, `step2_removed.txt`). Verified `npx tsc --noEmit` (`STEP2_TSC_EXIT=0`, `step2_tsc.txt`), `npm run build` (`2177` modules built in `4.43s`, `STEP2_BUILD_EXIT=0`, `step2_build.txt`), and `pytest -q` (`77 passed in 61.96s`, `STEP2_PYTEST_EXIT=0`, `step2_pytest.txt`).

### Entry 112 — UI Reset, step 1: Extract Arch-Nemesis tokens and capture dark/light baseline
- **What & Why:** Extracted every colour, typography, radius, shadow, background, and theme-toggle token from `reference/arch-nemesis/apps/web` (`globals.css`, `layout.tsx`, `public/theme-init.js`, `useTheme.ts`, `ThemeToggle.tsx`, `AppShell.tsx`) for both dark (`#111111` / `#0d0d0d` / `#fafafa` / `#b7c6c2`) and light (`#F7F6F2` / `#F1F0EC` / `#171717` / `#E87532`) modes (`step1_arch_tokens.txt`), and recorded runtime computed CSS variable values and screenshots from Arch-Nemesis running on a throwaway port in Chromium (`step1_arch_computed.txt`, `data/test_outputs/uireset/arch/`).
- **How & Findings:** Arch-Nemesis defaults to `dark`, stores `"dark" | "light"` under `localStorage` key `"arch-theme"`, toggles `html.dark` / `html.light`, mounts `ThemeToggle` at `fixed top-3 right-3 z-40`, and uses `--destructive` (`oklch(0.704 0.191 22.216)` dark / `oklch(0.577 0.245 27.325)` light) + `rose` for errors and `emerald-700`/`emerald-400` badges for success. Probe exited cleanly (`STEP1_PROBE_EXIT=0`, `77` existing pytest tests counted in `step0_pytest_count.txt`). `reference/` stayed read-only and unstaged.

### Entry 111 — Tracks 2, step 4: Final verification and clean port/repo state
- **What & Why:** Closed out Tracks 2 after Steps 1–3 with process/port cleanup, final backend and frontend checks, and git state verification.
- **Verification:**
  - Stopped lingering repo processes (`mediamtx`, `ffmpeg`, `uvicorn`, plus lingering repo Vite `node.exe` PID `2416` on `5173`) and checked ports `3000, 5173, 8000, 8554, 8888` (`step4_ports.txt`): `PORT CHECK RAN`, `0 listeners`, `LISTENER_COUNT=0`, `PORT_CHECK_EXIT=0`.
  - Final backend suite: `pytest -q` -> `77 passed in 58.93s` (`STEP4_PYTEST_EXIT=0`, `step4_pytest.txt`).
  - Final frontend checks: `npx tsc --noEmit` (`EMPTY`, `STEP4_TSC_EXIT=0`, `step4_tsc.txt`), `npm run build` (`✓ built in 4.47s`, `STEP4_BUILD_EXIT=0`, `step4_build.txt`).
  - `backend/.env`, `data/godseye.db`, `data/`, and `reference/` remain untouched and unstaged; all Tracks 2 artifacts stored under `data/test_outputs/tracks2/`.

### Entry 110 — Tracks 2, step 3: Compare CSV replay invariant and test.mp4
- **What & Why:** Compared `detections_run180.csv` replay and a live `data/sample_videos/test.mp4` (`loop_file=False`) FILE run after Step 2 class-flip hysteresis against the Tracks 1 Step 3 baseline (`data/test_outputs/tracks1/step3_after_events.txt` and `step3_testmp4.txt`).
- **How & Findings:**
  - CSV replay (`step3_csv_comparison.txt`, `STEP3_CSV_EXIT=0`): Replayed `3,132` frames (`t0_mono=2437.218000`); `person entered` `4 -> 5`, `person left` `4 -> 4`, `count_changed` `9 -> 9`, `max person count` `3 -> 3`. Removed unpaired `Person count changed from 2 to 3` at frame `3208` (`213.39 s`) and added paired `chair #42 left scene` + `person #42 entered scene` + `Person count changed from 2 to 3` at frame `3213` (`213.66 s`, `3rd` consecutive `person` frame). Track `#51` stayed `cat` (its 1-frame `person` blip at frame `3223` did not flip). Invariant `person_count == entered - left` held on all `3,132` frames (`final=1 == 5 - 4`).
  - `test.mp4` FILE run (`step3_testmp4.txt`, `step3_testmp4_comparison.txt`, `STEP3_TESTMP4_EXIT=0`, `30.49 s`): `entered=6`, `left=3`, `count_changed=8`, `object_stationary=0`, `max_person_count=3` — matching Tracks 1 Step 3 counts (`6, 3, 8, 0, 3`).

### Entry 109 — Tracks 2, step 2: Require confirm_hits frames for class flips and emit left/entered
- **What & Why:** Single-frame class flips on an active track in `EventEngine.process_detections` previously overwrote `entry.class_name` immediately (`det.confidence >= entry.best_conf` or `person` `>= 0.45`), changing `curr_persons` and emitting `count_changed` without paired `left` or `entered` events.
- **How:**
  - `backend/app/events/engine.py`: Added `pending_class: str | None = None` and `pending_class_hits: int = 0` to `TrackStateEntry` and extracted `_build_left_event` so confirmed class-flip exits and grace-window expiries build identical `left` events.
  - Same-class detections reset `pending_class` and `pending_class_hits`; differing-class detections accumulate `pending_class_hits` consecutively (resetting on missed frames) and only switch `entry.class_name` once `pending_class_hits >= confirm_hits`.
  - When an unconfirmed track flips (`not entry.entered_emitted`), `consecutive_hits` resets on mismatched frames and swaps cleanly upon reaching `confirm_hits`. When a confirmed track flips (`entry.entered_emitted`), `EventEngine` emits `left` for the old class, clears `entered_emitted` and suppression state, resets `first_seen_ts` and stationary timers, switches to the new class with `consecutive_hits = confirm_hits`, and evaluates Pass 2 (`_active_container_id` and re-association) in the same step so the new class emits `entered` paired with `count_changed`.
  - `backend/tests/test_tracks2_class_flip.py` & `backend/tests/test_tracks1_containment.py`: Adjusted chair-entry `count_changed(total)` expectation in Tests 1–2 and updated `test_csv_replay_suppresses_subbox_person_track4` to expect `#42` in `person_entered` (`[1, 43, 44, 46, 42]`) now that confirmed flip `#42` emits `entered`.
- **Verification:** `pytest tests\test_tracks2_class_flip.py -v` -> `5 passed in 0.52s` (`STEP2_PYTEST_AFTER_EXIT=0`, `step2_pytest_after.txt`); `pytest -q` -> `77 passed in 69.72s (0:01:09)` (`STEP2_PYTEST_ALL_EXIT=0`, `step2_pytest_all.txt`); `npx tsc --noEmit` (`EMPTY`, `STEP2_TSC_EXIT=0`, `step2_tsc.txt`); `npm run build` (`✓ built in 5.63s`, `STEP2_BUILD_EXIT=0`, `step2_build.txt`).

### Entry 108 — Tracks 2, step 1: Add failing class-flip EventEngine and CSV invariant tests
- **What & Why:** Created `backend/tests/test_tracks2_class_flip.py` with five tests covering single-frame and `confirm_hits`-frame class flips plus the frame-by-frame `person_count == entered - left` invariant on `data/test_outputs/detect_trace/detections_run180.csv` before modifying `EventEngine`.
- **Verification (`step1_pytest_before.txt`, `STEP1_PYTEST_BEFORE_EXIT=1`):** All `5` tests failed on current `EventEngine` (`5 failed in 0.84s`): single-frame `chair->person` (`Test 1`) and `person->dog` (`Test 3`) mutating count immediately, `confirm_hits=3` flips (`Tests 2, 4`) failing to suppress first-frame mutation or emit paired `left`/`entered`, and CSV replay (`Test 5`) breaking at frame `3208` (`2650.609s`) with `person_count=3 != entered(4) - left(2)`.

### Entry 107 — Tracks 1, step 5: Final verification and clean port/repo state
- **What & Why:** Closed out Tracks 1 after Steps 1–4 with final process/port cleanup, full backend and frontend checks, and git state verification.
- **Verification:**
  - Stopped any lingering repo processes (`mediamtx`, `ffmpeg`, `uvicorn`) and checked ports `3000, 5173, 8000, 8554, 8888` (`step5_ports.txt`): `PORT CHECK RAN`, `0 listeners`, `LISTENER_COUNT=0`, `PORT_CHECK_EXIT=0`.
  - Final backend suite: `pytest -q` -> `72 passed in 63.55s (0:01:03)` (`STEP5_PYTEST_EXIT=0`, `step5_pytest.txt`).
  - Final frontend checks: `npx tsc --noEmit` (`EMPTY`, `STEP5_TSC_EXIT=0`, `step5_tsc.txt`), `npm run build` (`✓ built in 3.34s`, `step5_build.txt`, `STEP5_BUILD_EXIT=0`).
  - `backend/.env`, `data/godseye.db`, `data/`, and `reference/` remain untouched and unstaged; all Tracks 1 artifacts stored under `data/test_outputs/tracks1/`.

### Entry 106 — Tracks 1, step 4: Analyze track class flips (analysis only)
- **What & Why:** Evaluated whether class changes on a single `track_id` (found in Step 1c: `2` of `14` tracks, `track_id=42` `chair`/`person`/`dog` and `track_id=51` `cat`/`person`) cause an event-integrity bug.
- **Finding & Proposed Fix (not implemented):** Yes — `engine.py:203-209` mutates `entry.class_name` in place after `entered_emitted` is already `True`, causing `curr_persons` (`engine.py:342-344`) to increment (`2->3` on track `#42` at `213.39 s`) and emit `count_changed` without any `person #42 entered` event. Smallest fix (3 sentences, unimplemented): require `confirm_hits` consecutive frames of a new class before switching `entry.class_name`, emit `"left"` for `old_class` and reset `entered_emitted`/stationary state when a confirmed class flips so `"entered"` emits for `new_class`, keeping count changes 1-to-1 with entered/left events.

### Entry 105 — Tracks 1, step 3: Compare CSV replay and test.mp4 after containment rule
- **What & Why:** Verified that the Step 2 containment rule removes the false `person #4` duplicate pair in `detections_run180.csv` without suppressing any real person in `detections_run180.csv` or `data/sample_videos/test.mp4`.
- **How:**
  - Replayed `detections_run180.csv` (`step3_after_events.txt`): `person entered` `5 -> 4`, `person left` `5 -> 4`, `count_changed` `11 -> 9`, `max person count` `3 -> 3`. Only false pair `person #4` entered (`27.72 s`, frame `421`) + left (`38.25 s`, frame `579`) disappeared; all real/non-contained person entries/exits (`#1`, `#43`, `#44`, `#46`) stayed intact.
  - Re-ran `data/sample_videos/test.mp4` (`loop_file=False`, `30.54 s`) on throwaway DB `step3_testmp4.db` (`step3_testmp4.txt`): `entered=6`, `left=3`, `count_changed=8`, `object_stationary=0`, `max_person_count=3` — matching Step 1b (`entered=6`, `left=3`, `count_changed=8`, `max_person_count=3`) with no real person suppressed.

### Entry 104 — Tracks 1, step 2: Same-class containment suppression in EventEngine
- **What & Why:** Duplicate sub-box detections (like `person #4` inside `person #1` in `detections_run180.csv` with IoU `0.40-0.47` but containment `intersection / candidate_area` `0.815-1.0`) created false `entered`, `count_changed`, and `left` events for one person.
- **How:**
  - Added named setting `containment_overlap_threshold: float = 0.85` to `Settings` (`backend/app/config.py`) and `EventEngine.__init__` (`backend/app/events/engine.py`).
  - Shared `_bbox_intersection` and `_bbox_area` helpers to implement `_bbox_containment(inner, outer) = intersection / area(inner)`.
  - In `EventEngine.process_detections`, evaluate candidate confirmation largest-box-first and call `_active_container_id`: a candidate track of class `C` (`not entry.entered_emitted`) overlapping an active seen confirmed track of the same class `C` with containment `>= 0.85` stores `suppressed_by_track_id` and resets `consecutive_hits = 0` (emitting neither `entered`, `count_changed`, nor `left`). Suppression holds while that container remains within `disappear_grace_sec` and containment stays `>= min(0.5, threshold)` (preventing momentary border jitter around `0.815-0.825` from escaping), while requiring `other_id in seen_ids` to initiate suppression so `test_left_repro.py` gap re-association still works seamlessly. Once the container is absent for `>= disappear_grace_sec` (or cleanly separates), the candidate promotes and emits `entered` once after `confirm_hits` consecutive uncontained frames.
  - Added `backend/tests/test_tracks1_containment.py` (7 tests) proving 4 failed before (`4 failed, 3 passed in 0.77s`) and all 7 pass after (`7 passed in 0.44s`), with full suite `72 passed in 69.41s`, `tsc --noEmit` (`STEP2_TSC_EXIT=0`), and `npm run build` (`STEP2_BUILD_EXIT=0`).

### Entry 103 — Tracks 1, step 1: Baseline EventEngine CSV replay, test.mp4 loop, and class-flip count
- **What & Why:** Measured baseline `EventEngine` behavior before adding any duplicate-sub-box rule so Step 2 and Step 3 have exact before/after numbers.
- **How:**
  - Replayed `data/test_outputs/detect_trace/detections_run180.csv` (3,132 frames) through default `EventEngine()` (`step1_baseline_events.txt`): `entered=5` (`#1`, `#4`, `#43`, `#44`, `#46`), `left=5`, `count_changed=11`, `object_stationary=4`, `max_person_count=3`. Duplicate sub-box `person #4` emitted false `entered #4` at `27.72 s` (`count 1->2`) and `left #4` at `38.25 s` (`count 2->1`).
  - Ran `data/sample_videos/test.mp4` once (`loop_file=False`, `30.33 s`) on throwaway DB `step1_testmp4.db` (`step1_testmp4_baseline.txt`): `entered=6`, `left=3`, `count_changed=8`, `object_stationary=0`, `max_person_count=3`.
  - Audited CSV class flips (`step1_class_flips.txt`): `2` of `14` track IDs change classes (`track_id=42` `chair`/`person`/`dog`, `track_id=51` `cat`/`person`). `EventEngine` counts `curr_persons` from stored `TrackStateEntry.class_name` (`engine.py:271-273`), initialized on first sighting (`engine.py:130`) and updated only when `det.confidence >= entry.best_conf` or upgrading to `person` with `det.confidence >= 0.45` (`engine.py:145-151`).

### Entry 102 — Polish 4, step 5: Final verification and clean port/repo state
- **Context:** Close out Polish 4 after Steps 1–4.
- **Verification:**
  - Cleaned stray repo processes (`mediamtx`, `ffmpeg`, `uvicorn`) and checked ports `3000, 5173, 8000, 8554, 8888` (`step5_ports.txt`): `PORT CHECK RAN`, `0 listeners`, `LISTENER_COUNT=0`, `PORT_CHECK_EXIT=0`.
  - Final backend test suite: `pytest -q` -> `65 passed in 64.96s` (`STEP5_PYTEST_EXIT=0`, `step5_pytest.txt`).
  - Final frontend checks: `npx tsc --noEmit` (`STEP5_TSC_EXIT=0`, `step5_tsc.txt` empty), `npm run build` (`vite build`, `✓ built in 4.79s`, `STEP5_BUILD_EXIT=0`, `step5_build.txt`).
  - `backend/.env`, `data/godseye.db`, `data/`, and `reference/` remain untouched and unstaged; all Polish 4 artifacts stored under `data/test_outputs/polish4/`.

### Entry 101 — Polish 4, step 4: Expose raw webcam driver properties in GET /api/sources and Sources card
- **Context:** Real webcam runs (`index 0`) show ~10 FPS capture (`last_read_ms` ~95 ms), and prior sessions lacked visibility into raw OpenCV driver properties (FPS, FOURCC pixel format, exposure, auto-exposure).
- **Changes made:**
  - `backend/app/capture/base.py`: Added optional `driver_fps: Optional[float]`, `driver_fourcc: Optional[str]`, `driver_exposure: Optional[float]`, `driver_auto_exposure: Optional[float]` to `SourcePublic`.
  - `backend/app/capture/worker.py`: Added `_decode_fourcc`, `_safe_prop_float`, and `_refresh_driver_props` reading `CAP_PROP_FPS`, `CAP_PROP_FOURCC`, `CAP_PROP_EXPOSURE`, and `CAP_PROP_AUTO_EXPOSURE` once on webcam open and every `>= 30.0` s when `kind == "webcam"` (cleared to `None` when not connected; never called in the hot loop and never mutating driver settings).
  - `backend/app/capture/manager.py`: Exposed `driver_*` fields in `_to_public` only when `cap is not None and is_connected and cfg.kind == "webcam"`, `None` otherwise.
  - `frontend/src/types/api.ts` & `frontend/src/pages/SourcesPage.tsx`: Added optional `driver_*` fields to `SourceItem` and rendered a compact monospace row (`Driver FPS:`, `FOURCC:`, `Exp:`, `AutoExp:`) on connected `webcam` cards.
  - `backend/tests/test_polish4_step4_webcam_driver_props.py`: Added fake-`VideoCapture` unit tests verifying 8 total `cap.get` calls across open + 31s refresh, zero `cap.set` calls on those properties, and `null` values for non-webcam sources.
- **Verification:**
  - Fake `VideoCapture` tests: `2 passed in 11.64s` (`step4_unit_and_build.txt`).
  - Live `20 s` webcam index `0` run (`step4_webcam_20s.py`, `step4_webcam_20s.txt`, `step4_sources_card.png`): `state=connected`, `capture_fps=10.21`, `detection_fps=9.92`, `640x480`, `driver_fps=-1.0`, `driver_fourcc="YUY2"`, `driver_exposure=-6.0`, `driver_auto_exposure=-1.0`; `SourcesPage` card rendered `Driver FPS: -1 FOURCC: YUY2 Exp: -6 AutoExp: -1`.
  - Full backend + frontend checks: `pytest -q` -> `65 passed in 57.05s` (`STEP4_PYTEST_EXIT=0`), `npx tsc --noEmit` (`STEP4_TSC_EXIT=0`), `npm run build` (`STEP4_BUILD_EXIT=0`).

### Entry 100 — Polish 4, step 3: Inspect available run180 thumbnails and report missing 198-214s frames
- **What:** Searched `data/test_outputs/detect_trace/` and `data/thumbnails/` for original video or frames covering `198-214 s` and `27.6-35.2 s` of `detections_run180.csv`, rendered CSV person boxes (`1, 4`) onto the `6` surviving thumbnails in `data/thumbnails/` (`data/test_outputs/polish4/step3_images/`), visually inspected all `6` images, and documented the `NOT DONE` gap for `200-214 s` (`step3_analysis.txt`, no code change).
- **How:**
  - Verified no original video exists in `detect_trace/` (`Video files: []`) and no frames exist at `198, 200, 202, 205, 208, 210, 212, 214 s` (`NOT DONE`; a new recording run is needed for tracks `43-46, 42, 51`).
  - Visually inspected surviving event/description thumbnails: `fid_421_event.jpg` (`27.72 s`) proves **(2) duplicate tracks** (`person #1` and `person #4` both sit on the same single seated person with raised arms); `fid_433_event.jpg`, `fid_443_desc.jpg`, `fid_495_desc.jpg`, and `fid_579_event.jpg` (`28.52-38.25 s`) show only that same 1 person under `#1`; `fid_3002_event.jpg` (`199.61 s`) proves **(4) someone leaving the frame** (empty chair detected as `chair #42` with purple clothing exiting the right border right after `track 1` ended at `198.47 s`).
  - Verdict: **(2) duplicate tracks** and **(4) someone leaving the frame** are directly observed in saved frames, alongside inferred **(1) ID switches** during the un-saved `211.9-214.3 s` re-entry sequence (`NOT DONE` visually); **(3) real different people** is ruled out.
- **Why:** Ground track-ID root causes in actual saved pixels without running unrequested webcam recordings.

### Entry 99 — Polish 4, step 2: Prove real RTSP password enforcement against authenticated MediaMTX
- **What:** Verified against authenticated MediaMTX (`cam` / `TestPass123`, FFmpeg publisher from `data/sample_videos/test.mp4`) that wrong password `(a)` never reaches `connected` over `25 s`, while correct credentials reach `state=connected` cleanly (`data/test_outputs/polish4/step2_auth_proof.txt`, `STEP2_RUN_EXIT=0`).
- **How:**
  - Wrong password (`WrongPass999`): `wrong_password_states_25s` stayed `['connecting', 'reconnecting', ...]` (`state=reconnecting`, `reconnect_attempts=4`, `last_error='Could not connect to RTSP stream'`, `capture_fps=0.0`, `uri=rtsp://***:***@127.0.0.1:54733/x`).
  - Correct password (`TestPass123`): reached `state=connected`, `reconnect_attempts=0`, `last_error=None`, `capture_fps=12.34`, `width=768`, `height=432`, `uri=rtsp://***:***@127.0.0.1:54733/x`.
- **Why:** Confirm that MediaMTX authentication genuinely rejects wrong passwords and allows only valid credentials into `connected` state.

### Entry 98 — Polish 4, step 1: Audit failed RTSP connections for leaks and add regression pytest
- **What:** Tested three failed RTSP connection modes against authenticated MediaMTX (`cam`/`TestPass123`) + FFmpeg for `25 s` each—`(a)` wrong password (`WrongPass999`), `(b)` wrong path (`/nopath`), and `(c)` unused port—audited all `7` public/runtime surfaces for leaks (`step1_results.txt`), documented the wrong-password UX, and added `backend/tests/test_polish4_step1_failed_leaks.py`.
- **How:**
  - States at `25 s`: `(a)` `reconnecting` (`reconnect_attempts=4`, `last_error='Could not connect to RTSP stream'`), `(b)` `reconnecting` (`reconnect_attempts=5`, `last_error='Could not connect to RTSP stream'`), `(c)` `connecting` (`reconnect_attempts=0`, `last_error=None`, waiting on OpenCV's internal `30 s` timeout).
  - Leak counts (`TestPass123` / `WrongPass999` / `***:***`): `backend_log` (`0 / 0 / 0`), `GET /api/sources` (`0 / 0 / 3`), `GET /api/health` (`0 / 0 / 0`), `GET /api/events` (`0 / 0 / 0`), `Sources page HTML` (`0 / 0 / 3`), `browser console` (`0 / 0 / 0`), `Live Monitor WS` (`0 / 0 / 0`).
  - UX finding for wrong password `(a)`: UI shows `RECONNECTING`, masked URI `rtsp://***:****@127.0.0.1:<port>/x`, and `Last notice: Could not connect to RTSP stream`, which does NOT distinguish bad credentials from a missing path or unreachable host.
  - Regression suite (`step1_pytest.txt`): `1 passed in 9.36s` (`PYTEST_STEP1_EXIT=0`), full `pytest -q` `63 passed`.
- **Why:** Prove failed RTSP connects (wrong password, wrong path, closed port) never expose raw credentials and lock that guarantee with a regression pytest.

### Entry 97 — Polish 3, step 4: Final verification and clean port/repo state
- **What:** Verified all test ports (`3000, 5173, 8000, 8554, 8888`) have zero open listeners (`data/test_outputs/polish3/step4_ports.txt`), ran the full backend and frontend verification suite (`data/test_outputs/polish3/step4_verify_checks.txt`), and verified clean git state (`data/test_outputs/polish3/step4_git.txt`).
- **How:**
  - Port check (`step4_ports.txt`): `PORT CHECK RAN`, `0 listeners`, `LISTENER_COUNT=0`, `PORT_CHECK_EXIT=0`.
  - Full checks (`step4_verify_checks.txt`): `62 passed in 55.89s` (`PYTEST_EXIT=0`), `npx tsc --noEmit` (`TSC_EXIT=0`), `npm run build` (`BUILD_EXIT=0`).
- **Why:** Confirm zero lingering processes or port conflicts and a green test/type/build baseline after completing Steps 1–3.

### Entry 96 — Polish 3, step 3: Benchmark webcam index 0 across configs A/B/C and explain FPS-exposure behavior
- **What:** Benchmarked real webcam index `0` for `3 x 90 s` (`18` samples every `5 s` per config) comparing Config A (default `CaptureWorker`), Config B (`640x480`, `30` FPS, `MJPG`), and Config C (`Config B + CAP_PROP_AUTO_EXPOSURE=0.75`), measuring `capture_fps`, `detection_fps`, mean frame brightness (`0-255`), and OpenCV `CAP_PROP_*` properties (`step3_webcam_summary.txt`, `step3_bench_abc.log`).
- **How:**
  - Config A (`YUY2 640x480`, `fps=-1.0`, `ae=-1.0`, `exp=-6.0`): `avg capture_fps = 32.62` (`min 28.78`, `max 36.44`, `0` rows `< 9 FPS`, `avg det_fps = 29.92`, `avg brightness = 55.67`, `read_p95 ~ 47.5 ms`).
  - Config B (`MJPG 640x480`, `fps=30.0`, `ae=-1.0`, `exp=-6.0`): `avg capture_fps = 31.01` (`min 29.54`, `max 32.84`, `0` rows `< 9 FPS`, `avg det_fps = 30.34`, `avg brightness = 53.26`, `read_p95 ~ 47.6 ms`). Note: probing DirectShow property ordering (`step3_probe_mjpg2.txt`) showed `WIDTH`/`HEIGHT`/`FPS` must be set before `FOURCC=MJPG`, otherwise `CAP_DSHOW` reverts to `YUY2`.
  - Config C (`MJPG 640x480`, `CAP_PROP_AUTO_EXPOSURE=0.75`): `avg capture_fps = 10.09` (`min 9.92`, `max 10.26`, `0` rows `< 9 FPS`, `avg det_fps = 10.13`, `avg brightness = 132.36`, `read_p95 ~ 113.3 ms`).
  - Overall Pearson `r(capture_fps, mean_brightness)` across all `54` rows = `-0.9869` (`A: 0.2507`, `B: 0.0301`, `C: 0.2297`).
  - Verdict: `< 9 FPS` drop under Config A was `NOT REPRODUCED`, and Config B (`31.01 FPS`) was NOT faster than Config A (`32.62 FPS`), so no opt-in webcam setting or code change was added.
- **Why:** Explain why low-light / auto-exposure webcam runs slow down (long shutter integration time lifts frame brightness ~2.4x while capping `cap.read()` near ~10 FPS) without forcing unnecessary driver overrides when default `CAP_DSHOW` already runs ~32.6 FPS.

### Entry 95 — Polish 3, step 2: Analyze person track IDs in 180s trace (read-only)
- **What:** Analyzed all `2,919` `person` rows across `8` track IDs (`[1, 4, 42, 43, 44, 45, 46, 51]`) in `data/test_outputs/detect_trace/detections_run180.csv` without modifying any code (`data/test_outputs/polish3/step2_person_tracks.txt`, `STEP2_EXIT=0`).
- **How:**
  - Measured `max person rows in any single frame = 2` (`frame_id=534`; `18 / 2901` person frames).
  - Found only one overlapping pair: `tracks 1` (`0.00-198.47 s`, `2,849` rows) and `4` (`27.59-35.25 s`, `22` rows) share `18` frames with `mean_iou=0.4412` (`0.4024-0.4726`), where `track 4` (`(299, 208, 637, 479)`) is a cropped right-side sub-box inside `track 1` (`(65, 146, 647, 479)`).
  - Found all remaining tracks (`1 -> 43 -> 44 -> 45 -> 46 -> 42 -> 51`) have `0` shared frames: sequential ID switches of `0.25-1.28 s` separated by `0.12-0.41 s` (`2-6` frames) after `track 1` dropped at `198.47 s` (`fid=2985`) and a single person returned near the right edge (`200.81-214.31 s`).
  - Verdict: NOT several real people; combines **(2) duplicate simultaneous tracks on the same person** (`1` & `4`) and **(1) ID switches on one continuous/returning person** (`1 -> 43..51`).
  - Proposed minimal fix (no code change): pass YOLO NMS `iou=0.45` in `YoloByteTracker.track_frame()` (`backend/app/perception/detector.py`) and/or suppress same-class duplicate new tracks overlapping an active track (`IoU >= 0.35`) in `EventEngine`; widen ByteTrack `match_thresh` (`0.70 -> 0.85`) and `track_buffer` (`45 -> 90`) and/or lower `EventEngine.reassociate_iou_threshold` (`0.50 -> 0.25`) to reduce ID switches.
- **Why:** Confirm why multiple `person` track IDs appeared in the 180 s webcam trace before choosing tracker or event-engine adjustments.

### Entry 94 — Polish 3, step 1: Preserve RTSP credentials locally across restart while masking public outputs
- **What:** Updated `upsert_source` in `backend/app/db/repositories.py` to store the configured RTSP URI (including local credentials) in SQLite instead of `mask_uri_credentials(cfg.uri)`, added masked connect logging in `backend/app/capture/worker.py`, added `backend/tests/test_polish3_step1.py`, updated `backend/tests/test_step5_db_masking.py`, `backend/tests/test_polish2_step3_rtsp.py`, and `docs/SOURCES.md`, and verified live authenticated MediaMTX restart + 20 s leak audit.
- **How:**
  - Fail-before test (`data/test_outputs/polish3/step1_fail.txt`): `test_rtsp_credentials_preserved_across_restart_while_api_masked` failed before the fix (`1 failed in 17.80s`: `assert 'rtsp://***:***@127.0.0.1:8554/x' == 'rtsp://cam:TestPass123@127.0.0.1:8554/x'`).
  - Pass-after targeted tests (`data/test_outputs/polish3/step1_pass.txt`): `3 passed in 19.24s`, `PASS_EXIT=0`.
  - Live authenticated MediaMTX (`cam`/`TestPass123`) restart E2E (`step1_mediamtx_e2e.txt`, `E2E_EXIT=0`): created source (`state=stopped`) -> Start (`state=connected`, `capture_fps=17.47`) -> restarted backend (`state=stopped`, `enabled=False`) -> Start again (`state=connected`, `capture_fps=12.39`), all public URIs rendered as `rtsp://***:***@127.0.0.1:49864/x`.
  - 20 s leak audit (`step1_leak_table.txt`): `TestPass123 count` was `0` across `backend_log` (`***:***` count `2`), `GET /api/sources` (`0` vs `1`), `GET /api/health` (`0` vs `0`), `GET /api/events` (`0` vs `0`), and `Sources page HTML` (`0` vs `1`), while SQLite `-wal` bytes held `3` occurrences locally.
  - Full checks (`step1_verify_checks.txt`): `62 passed`, `npx tsc --noEmit` & `npm run build` exit `0`.
- **Why:** Masking credentials in SQLite broke authenticated RTSP reconnects across backend restarts (`401 Unauthorized`). Storing the URI locally in SQLite while masking every API, WebSocket, log, health, event, and UI output restores restart persistence safely.

### Entry 93 — Polish 2, step 6: Auto-build missing frontend/dist in Playwright test and finalize verification
- **What:** Updated `backend/tests/test_ui_polish_playwright.py` with `_ensure_frontend_dist` (automatically runs `npm run build` when `frontend/dist` is absent, or skips explicitly via `pytest.skip` when `GODSEYE_SKIP_DIST_BUILD=1` or `npm` is unavailable) plus `test_ensure_frontend_dist_skips_when_missing_and_build_disabled`, verified all three dist states (`step6_dist_test.txt`), confirmed zero open port listeners (`step6_ports.txt`), and ran final verification (`step6_verify_checks.txt`).
- **How:**
  - Executed `step6_dist_test.txt`: Case A missing `frontend/dist` (`dist_exists_before=False`) automatically built `dist` via `npm run build` and passed (`2 passed in 61.01s`, `CASE_A_EXIT=0`, `dist_exists_after=True`); Case B present `frontend/dist` passed (`2 passed in 26.83s`, `CASE_B_EXIT=0`); Case C missing `frontend/dist` with `GODSEYE_SKIP_DIST_BUILD=1` skipped the E2E test explicitly while passing the guard test (`1 passed, 1 skipped in 8.88s`, `CASE_C_EXIT=0`).
  - Confirmed `0 listeners` (`LISTENER_COUNT=0`, `PORT_CHECK_EXIT=0`) on ports `3000, 5173, 8000, 8554, 8888` (`step6_ports.txt`).
  - Final full run (`step6_verify_checks.txt`): `61 passed in 62.77s`, `npx tsc --noEmit` & `npm run build` exit `0` (`FINAL_CHECK_EXIT=0`).
- **Why:** Ensure Playwright UI tests never fail due to a missing `frontend/dist` folder on clean checkouts while keeping clean skip diagnostics and zero lingering daemon listeners.

### Entry 92 — Polish 2, step 5: Verify EventEngine track continuity and replay 180s trace across grace periods
- **What:** Renamed `test_event_engine_box_moved_half_width_during_gap` to `test_event_engine_new_track_id_half_width_shift_limitation` in `backend/tests/test_step6_polish.py`, added `test_event_engine_same_track_id_half_width_shift_after_gap`, replayed `data/test_outputs/detect_trace/detections_run180.csv` across `disappear_grace_sec = 3.0, 5.0, 8.0` (`step5_grace_table.txt`, `step5_grace_summary.txt`), and left `backend/app/events/engine.py` untouched ("no behaviour change").
- **How:**
  - Verified `backend/tests/test_step6_polish.py` (`6 passed in 0.61s`, `STEP5_TEST_EXIT=0` in `step5_tests.txt`): when ByteTrack retains `track_id=1` after a `1.5 s` gap with a half-width box shift, `EventEngine` emits only `["entered", "count_changed"]` (no `left` or duplicate `entered`), while a new `track_id=2` with `IoU=0.333 < 0.50` documents the known re-association threshold limit.
  - Replayed all `3132` frames of `detections_run180.csv`: `chair` dropped from `(6 entered, 5 left)` at `3.0 s` to `(5, 4)` at `5.0 s` and `(4, 3)` at `8.0 s`; `person` changed from `(5, 5)` at `3.0 s` to `(5, 4)` at `5.0 s` and `(5, 3)` at `8.0 s`; `cat` stayed `(1, 0)`. `5.0 s` removes the spurious `chair #2/#3` re-entry pair around `+20-21 s` while still recording `person #1/#4/#43/#44` leaving, whereas `8.0 s` misses two late `person` departures (`#44`, `#46`) near EOF and adds 8 s lag.
  - Full checks: `60 passed in 91.55s`, `tsc --noEmit` & `vite build` exit `0` (`step5_verify_checks.txt`).
- **Why:** Keep `EventEngine` continuity tests accurate without masking ByteTrack ID-switch limitations, and measure offline grace-period tradeoffs empirically before changing defaults.

### Entry 91 — Polish 2, step 4: Classify layout diffs, align real geometry with Arch-Nemesis, and re-capture side-by-side images
- **What:** Root-caused the `NOT FOUND` sidebar selector on 4/5 pairs (`step4_sidebar_reason.txt`), classified all 22 `GT2:` rows from `polish/step2_layout_after.txt` (`step4_classification.txt`), fixed all `REAL` layout mismatches across `Sidebar.tsx`, `LiveMonitorPage.tsx`, `SourcesPage.tsx`, `EventsSearchPage.tsx`, and `SettingsPage.tsx`, re-ran `compare_layout_v2.py` across all 5 pairs (`step4_layout_after.txt`), and visually inspected the 5 fresh side-by-side PNGs (`step4_visual_notes.txt`).
- **How:**
  - Explained why `#app-sidebar` returned `NOT FOUND` on 4/5 pairs: `#app-sidebar` is conditionally rendered only when `!isCollapsed` and defaults to collapsed (`true`) on initial route load on both Arch-Nemesis and GodsEyE (`step4_sidebar_reason.txt`). Updated `compare_layout_v2.py` to click the sidebar toggle after taking each collapsed screenshot so `#app-sidebar` is measured on all 5 pairs -> `(0, 0, 0, 0)` diff (`256x900`) on every pair.
  - Fixed all `REAL` layout diffs: matched `Sidebar.tsx` header divider (`mb-2 pb-3 border-b`), `space-y-1.5`, and sticky `h-screen` `<aside>`; matched `LiveMonitorPage.tsx` empty hero `leading-[1.12]`, `max-w-2xl` 1-line subtitle, and `mt-8`/`my-7` spacing (eliminating `dy=19.6px` and `dh=4.8px` on `home_empty` & `home_sidebar_open`, and bringing `home_sidebar_open.card_grid` to `(0, 0, 0, 0)`); added `min-h-screen p-6 sm:p-10` on `SourcesPage.tsx` and `SettingsPage.tsx`; and matched `EventsSearchPage.tsx` to Arch History's outer `py-12 md:py-16` + inner `max-w-3xl` container (`(0, 0, 0)` x/y/w diff) and `text-2xl md:text-3xl` (`30px`, `h=36px`, `(0, 0, 0, 0)` diff).
  - Verified `0` remaining `REAL` diffs > `2 px` in `step4_layout_after.txt` (all `17` remaining `GT2:` rows are strict `CONTENT` or `STATE` differences). Full checks: `59 passed in 70.36s`, `tsc --noEmit` & `vite build` exit `0`.
- **Why:** Ensure container widths, header sizes, sidebar alignment, and viewport rhythm match Arch-Nemesis pixel-for-pixel wherever content and page state align.

### Entry 90 — Polish 2, step 3: Verify RTSP credential masking with active running source
- **What:** Verified credential redaction with an active credentialed RTSP source (`rtsp://cam:***@127.0.0.1:8554/nopath`) running 20 s against a throwaway DB, added regression test `backend/tests/test_polish2_step3_rtsp.py`, and recorded `step3_password_table.txt`.
- **How:**
  - Ran `step3_rtsp_probe.py` for 20 s on a free port (`step3_server.log`, `step3_password_table.txt`) and scanned 7 surfaces: `backend_log` (`0` plaintext / `0` masked), `GET /api/sources` (`0` / `1`), `GET /api/health` (`0` / `0`), `GET /api/events` (`0` / `0`), `Sources` page rendered HTML via Playwright (`0` / `1`), SQLite `.db` bytes (`0` / `0`), and SQLite `-wal` bytes (`0` / `1`).
  - Confirmed `0` plaintext leaks across log, API, HTML, and new WAL SQLite bytes (note: historical rows created in `data/godseye.db` before `upsert_source` added masking in Entry 84 remain in `data/godseye.db`, though `GET /api/sources` masks them on read). Added `backend/tests/test_polish2_step3_rtsp.py` (`1 passed in 8.26s`, `STEP3_TEST_EXIT=0`).
  - Full checks: `59 passed in 59.62s`, `tsc --noEmit` & `vite build` exit `0` (`step3_verify_checks.txt`).
- **Why:** Confirm that active RTSP connection attempts, API responses, HTML views, logs, and WAL DB files never expose embedded credentials while preserving automated test coverage.

### Entry 89 — Polish 2, step 2: Measure real webcam FPS over 60s and verify live canvas output
- **What:** Executed a 75 s real-webcam telemetry and UI capture run (`15 s` warmup + `60 s` sampling every `5 s`, `12` samples) against a throwaway SQLite DB on free port `59112` (`data/test_outputs/polish2/step2_webcam_run.py`), producing `step2_webcam.csv`, `step2_webcam_live.png`, and `step2_summary.txt`.
- **How:**
  - All `12` samples remained in `connected` state (`active_tracks=1`, `dropped_frames=28`). From `step2_webcam.csv`: average `capture_fps=9.37` (min `7.43`, max `10.24`) and average `detection_fps=9.40` (min `7.51`, max `10.33`).
  - Captured Live Monitor via Playwright at `t=30 s` (`step2_webcam_live.png`): `<canvas>` measured `640x480` with `307200 / 307200` non-zero pixels (`meanBrightness=153.83`), showing `#1 person 0.86` detection, live event timeline entries, and Gemini scene narration. Stopped and deleted the test source (`delete_status=204`) and shut down the throwaway server cleanly.
- **Why:** Confirm end-to-end live webcam capture, YOLO+ByteTrack detection, WebSocket binary canvas rendering, and Gemini narration work together stably after source persistence and UI changes.

### Entry 88 — Polish 2, step 1: Reload persisted sources on startup (stopped) and ensure complete DB deletion
- **What:** Added `SourceManager.restore_source` in `backend/app/capture/manager.py`, wired `backend/app/main.py` lifespan to restore persisted sources from SQLite via `await repo.list_sources()` in `"stopped"` state without auto-starting workers, added explicit `events`, `descriptions`, and `source_modules` cleanup in `GodsEyeRepository.delete_source` (`backend/app/db/repositories.py`), and added 5 integration tests in `backend/tests/test_polish2_step1.py`.
- **How:**
  - Verified unfixed restart probe (`step1_restart_probe.py unfixed`): before restart `GET /api/sources` returned 1 source (`458a47bb-...`); after restart on the same throwaway DB, it returned `[]` (`unfixed_before_count=1 unfixed_after_count=0`).
  - Wrote `backend/tests/test_polish2_step1.py` covering startup persistence (`stopped`, `enabled=False`, `start_source` not called) plus `DELETE /api/sources/{id}` across SQLite-only (`204`), unknown id (`404`), in-memory+SQLite (`204`), and history cleanup leaving `0` rows in `sources`, `events`, `descriptions`, `events_fts`, `descriptions_fts` while preserving thumbnail files on disk. Verified fail-before (`1 failed, 4 passed` in `step1_persist_fail.txt`) and pass-after (`5 passed in 8.70s` in `step1_persist_pass.txt`).
  - Re-ran restart probe (`step1_restart_probe.py fixed`): `fixed_after_count=1 states=['stopped']` (`step1_after_restart_fixed.txt`). Read `data/godseye.db` read-only (`step1_real_db_sources.txt`): 7 rows present (1 legacy credentialed draft from 2026-11-27 whose URI is masked on read via `SourceManager._to_public`, plus 6 webcam rows). Full verification: `58 passed in 53.12s`, `tsc --noEmit` & `vite build` exit `0`.
- **Why:** Sources created before a server restart must remain visible in the UI/API (stopped so cameras don't capture unexpectedly on boot), and deleting a source must clean all DB/FTS records whether loaded in memory or only in SQLite without deleting evidence thumbnails.

### Entry 87 — Polish, step 7: Final verification and clean port/repo state
- **What:** Verified zero background processes or open listeners on ports `3000, 5173, 8000, 8554, 8888`, ran full backend `pytest`, TypeScript check (`tsc --noEmit`), and Vite production build (`npm run build`), and confirmed clean `git status` and `origin/main` push state.
- **How:** Stopped all test servers, confirmed `0 listeners` across `3000, 5173, 8000, 8554, 8888` (`step7_ports.txt`), ran full `pytest -q` including `test_ui_polish_playwright.py` and `test_step6_polish.py` (`53 passed in 73.96s`, `PYTEST_EXIT=0`), `npx tsc --noEmit` (`TSC_EXIT=0`), and `npm run build` (`BUILD_EXIT=0`). Checked `git status` and `git diff --cached --stat` to ensure `backend/.env`, keys, `data/`, and `reference/` remain untracked/unstaged before pushing.
- **Why:** Close out the "Polish" batch cleanly with all tests green, no lingering daemon listeners, and synchronized `origin/main`.

### Entry 86 — Polish, step 6: Add worker FPS cap, EventEngine gap tests, and update requirements
- **What:** Added `backend/tests/test_step6_polish.py` (fake-clock `CaptureWorker` 1 s sliding window cap test + 4 `EventEngine` gap cases) and added missing direct imports (`python-dotenv`, `torch`, `playwright`) to `backend/requirements.txt`. Left `backend/app/events/engine.py` unchanged ("no behaviour change").
- **How:**
  - Verified `test_capture_worker_1s_sliding_window_cap_at_restart_and_after_stall` across stall (`0.450 s`), EOF loop restart, and phase-edge sleep jitter: failed with `14 <= 13` when `emit_window` cap was temporarily removed (`step6_cap_fail.txt`, `STEP6_FAIL_EXIT=1`) and passed with cap restored (`step6_cap_pass.txt`, `STEP6_PASS_EXIT=0`).
  - Executed the 4 `EventEngine` gap tests (`CASE1_EVENTS`..`CASE4_EVENTS` in `step6_cap_pass.txt`): `2.5 s` same-ID gap stayed tracked with only initial `entered` + `count_changed`; `3.5 s` same-ID gap emitted `left` at `3.4 s` and re-entered at `4.2 s`; half-width box shift (`IoU=0.333 < 0.5`) created track `#2` at `2.2 s` and expired `#1` at `3.4 s`; `< 3.0 s` gap + 3 confirm frames stayed entered without extra events. No behaviour change needed.
  - Compared `backend/app` and `backend/tests` AST imports against `backend/requirements.txt`, added missing `python-dotenv>=1.0.0,<2.0.0`, `torch>=2.5.0,<3.0.0`, and `playwright>=1.50.0,<2.0.0`, then installed CPU `torch`/`torchvision` + `requirements.txt` in a clean temp venv under `data/tmp/venv` (`53 tests collected in 16.97s`, `COLLECT_EXIT=0`) and deleted `data/tmp`. Full `.venv` suite passed (`53 passed in 72.35s`, `PYTEST_EXIT=0`).
- **Why:** Prove the capture FPS cap and `EventEngine` grace-period/re-association logic are locked down by unit tests and ensure fresh venv installs from `backend/requirements.txt` cover all runtime and test imports.

### Entry 85 — Polish, step 5: Audit WCAG contrast and pixel hues, fix separator contrast
- **What:** Audited alpha-composited WCAG contrast ratios (`step5_contrast.csv` / `step5_contrast.txt`) and dominant non-background HSV pixel hues (`step5_hues.txt`) across 5 views (`home_empty`, `home_active`, `sources`, `events_chat_open`, `settings`), and updated the status-pill divider in `frontend/src/components/shell/AppShell.tsx`.
- **How:** Initial audit of `152` visible text elements found `5` instances below `4.5:1` (`min_ratio=1.91`, the `|` separator in `AppShell.tsx` using `--border-strong`). Replaced `text-[var(--border-strong)]` with `text-[var(--text-secondary)]/75` + `aria-hidden="true"`, rebuilt (`tsc -b && vite build`, exit 0), and re-audited: `total_elements=152`, `min_ratio=7.15`, `count_below_4_5=0`, `count_below_wcag_threshold=0`. Pixel clustering across all 5 PNGs (masking raw video canvas and `/api/media/` frame thumbnails where noted in `step5_hues.txt`) confirmed `0.0%` orange (`15-45 deg`) and top UI swatches centered in emerald green (`140-160 deg`).
- **Why:** Eliminate low-contrast chrome elements and verify the rebuilt UI adheres strictly to high-contrast emerald green tokens with zero leftover orange or neutral-grey accents.

### Entry 84 — Polish, step 4: Add close-other-apps camera guidance and verify webcam states
- **What:** Updated `formatWebcamError` and the disconnected-feed fallback text in `frontend/src/pages/LiveMonitorPage.tsx`, and verified webcam index `99` error handling, `/api/health` latency under error, and live webcam index `0` streaming via `run_step4.py`.
- **How:** Added explicit guidance to close other apps using the camera alongside enabling `"Let desktop apps access your camera"` in `Windows Settings > Privacy & security > Camera`. Rebuilt frontend (`tsc -b && vite build`, exit 0). Ran `run_step4.py`: webcam index `99` entered `reconnecting` with the full message (`step4_cam99_error.png`), 5 `/api/health` checks returned in `1.71–24.42 ms` (`ui_navigation_ms=58.31`), and clicking `Start webcam` connected webcam index `0` at `640x480` with live YOLO detections (`step4_cam0_live.png`) before clean teardown.
- **Why:** Users hitting a busy or permission-blocked camera on Windows need actionable guidance without blocking backend `/api/health` or freezing the UI.

### Entry 83 — Polish, step 3: Verify rebuilt UI flows with Playwright and add UI regression test
- **What:** Exercised all 10 live product checks in Chromium Playwright (`run_step3.py`) against a throwaway DB (`step3_test.db`) and added `backend/tests/test_ui_polish_playwright.py`.
- **How:** Seeded `data/sample_videos/test.mp4`, verified WebSocket live stream canvas pixels (`768x432`, `82703` non-zero samples, `363` green box samples, `capture_fps=12.31`, `detection_fps=13.02`), timeline updates (`30 -> 32` in `3.07 s`), Gemini narration (`AI-generated`, `5 s ago`, `Latency: 2705 ms`), Events & Search `"entered"` filtering (`37/37` cards + `37/37` loaded keyframe thumbnails), grounded Q&A citations (`2` IDs verified in SQLite + click highlight), zero-LLM `"No matching evidence found in the recorded events"`, degraded deterministic fallback (`Generated from recorded events (AI unavailable)` via local 503 stub), RTSP password masking (`***:***`, zero `secretpass`), `yolo_conf` persistence across reload (`0.35 -> 0.4`), and absence/redirect of `/modules` and `/triggers`. Also fixed an unrelated selector bug during test authoring so settings inputs resolve by label.
- **Why:** Prove all Milestone A–C and UI-rebuild flows still work end-to-end in the rebuilt UI and lock them in with an automated regression test.

### Entry 82 — Polish, step 2: Align layout geometry and fix inner-page clipping
- **What:** Compared rendered DOM geometry and side-by-side screenshots against `reference/arch-nemesis`, fixed sidebar row sizing, home empty-state centering, and inner-page max-width/clipping in `Sidebar.tsx`, `LiveMonitorPage.tsx`, `SourcesPage.tsx`, `EventsSearchPage.tsx`, and `SettingsPage.tsx`.
- **How:** Ran `compare_layout.py --stage before` (`ROWS WITH RECT DIFF > 2 PX: 25`), then updated sidebar item height/gap (`h-8`, `space-y-2`), made the home empty studio wrapper full-bleed (`flex min-h-screen w-full flex-col items-center justify-center px-6 py-12`), aligned inner pages to `max-w-4xl p-6 md:p-10`, stacked `API KEY STATUS` rows in `SettingsPage.tsx` (`space-y-2`), and widened `Source Type` (`sm:col-span-2`) in `SourcesPage.tsx`. Re-ran `compare_layout.py --stage after` (`ROWS WITH RECT DIFF > 2 PX: 22` remaining only on domain-specific copy/controls), `tsc --noEmit` + `npm run build` (exit 0), and `pytest -q` (`47 passed in 52.19s`, `PYTEST_EXIT=0`).
- **Why:** Match Arch-Nemesis proportions cleanly and eliminate the `Configured` badge clipping and `Local webcam` select truncation seen in the first visual pass. Side-by-side PNG observations: in `sbs_home_empty.png`, the centered pill, 2-line headline, dark emerald grid background, launcher box, 3 quick-action cards, and workflow footer align across both apps. In `sbs_sidebar_open.png`, the open `256px` sidebar aligns at `32px` row height and cleanly shifts the hero center without horizontal overflow. In `sbs_sources_vs_estimator.png` and `sbs_settings_vs_advisor.png`, the `max-w-4xl` cards now fit cleanly with `Local webcam` and `Configured` completely unclipped. In `sbs_events_vs_history.png`, the `Ask the Video` panel, FTS5 filter row, and `Events` / `AI Descriptions` empty state sit at matched page width and top header spacing.

### Entry 81 — Polish, step 1: Clean sample sources from real DB and audit routes_health usage
- **What:** Backed up `data\godseye.db` to `data\godseye.db.bak_polish`, updated `DELETE /api/sources/{source_id}` (`routes_sources.py:70-89`) so persisted SQLite source rows can also be deleted via the API when not loaded into `SourceManager`, deleted the 4 leftover `test.mp4` / `Lobby Sample Feed` rows via `DELETE /api/sources/{id}`, audited `test_video` in `routes_health.py:20`, and saved `docs\SOURCES.md`, `decision.md` entries 66–73, and `git log --oneline -20` under `data\test_outputs\polish\`.
- **How:** Inspected all 11 source rows in `data\godseye.db` (`step1_sources.txt`), copied `data\godseye.db` (`872448` bytes) to `data\godseye.db.bak_polish`, ran `step1_delete_api.py` against uvicorn (`port 8011`) to delete only the 4 rows (`Camera A (Loiter + Zone)`, `Camera B (No Modules)`, `Batch3Test`, `Lobby Sample Feed`) via HTTP `DELETE /api/sources/{id}` leaving 7 rows (`step1_sources_after.txt`), verified `test_video` at `routes_health.py:20` IS used at `routes_health.py:71-72` to populate `extra["sample_test_video_exists"]` and `extra["sample_test_video_path"]` (left unchanged), and verified `pytest`, `tsc --noEmit`, and `npm run build`.
- **Why:** Safely remove stale `test.mp4` / `"Lobby Sample Feed"` records from the live database through the API, fix API deletion for persisted-only source rows, and document existing health diagnostics.

### Entry 80 — UI rebuild, step 7: Final server cleanup, port verification, and test suite pass
- **What:** Verified all temporary dev/backend servers were stopped cleanly, checked open ports (`3000`, `5173`, `8000`, `8554`, `8888`), and ran the full backend `pytest`, TypeScript `tsc --noEmit`, and Vite production build checks (`step7_final_checks.txt`).
- **How:** Cancelled all background daemon tasks (`uvicorn`, `vite`, and `next dev`), confirmed `step7_ports.txt` is empty via `Get-NetTCPConnection`, and ran full `pytest` (47 passed), `npx tsc --noEmit`, and `npm run build` (`vite build`) after final edits, then verified git status/commits before pushing to `origin main`.
- **Why:** Leave the workspace clean with zero orphaned background listeners and verified passing checks across backend and rebuilt frontend.

### Entry 79 — UI rebuild, step 6: Verify rebuilt UI, contrast, routes, and webcam flow
- **What:** Verified the rebuilt UI visually and programmatically (`data\test_outputs\ui_rebuild\godseye_after\`, `side_by_side\`, `step6_compare.txt`, and `step6_verify.txt`) with Arch-Nemesis and GodsEyE running side by side.
- **How:** Captured rebuilt screenshots for `/`, expanded sidebar, `/sources`, `/events`, `/settings`, and active `"Start webcam"` flow, generated 5 Arch-Nemesis | GodsEyE comparison images, re-ran `compare_styles.py --stage after` (confirming parity on sidebar default collapsed state, `256px` width, `28px` item height, `60px/600` hero `h1`, `24px/700` inner `h1`, `14px` card radius, `shadow-card`, `32px` button geometry, and `studioFadeUp` animation), verified 0 console/page errors, verified fresh DB has 0 sources, verified `/modules` and `/triggers` render neither page, verified `"Start webcam"` opens `kind="webcam"` `uri="0"` cleanly at `640x480` (`10.09` cap FPS, `10.73` det FPS), confirmed 0 forbidden orange/neutral colors in active source, and computed WCAG 2.1 contrast across all 10 palette pairs (minimum `7.21:1`). Also adjusted inner-page top padding (`pt-14`) and `Card`/`Sidebar` selectors so the fixed top-right status pill clears header controls cleanly.
- **Why:** Confirm that both computed CSS metrics and visual appearance match Arch-Nemesis in the green palette with accessible contrast and working webcam-first behavior.

### Entry 78 — UI rebuild, step 5: Make webcam primary, hide Modules and Triggers, and remove sample seeding
- **What:** Simplified the frontend around webcam-first monitoring, removed sample-video defaults (`Lobby Sample Feed` and `data/sample_videos/test.mp4`), and hid Modules and Triggers by parking `ModulesPage.tsx` and `TriggersPage.tsx` under `frontend\src\_parked\`.
- **How:** Moved `ModulesPage.tsx` and `TriggersPage.tsx` to `frontend\src\_parked\` and excluded `src/_parked` in `frontend\tsconfig.json` while keeping backend routers untouched. Removed `/modules` and `/triggers` from `Sidebar.tsx` and `App.tsx`, replaced sample-video defaults in `LiveMonitorPage.tsx` and `SourcesPage.tsx` with `"Start webcam"` (creates/starts `kind="webcam"`, `uri="0"` with friendly Windows Camera Privacy guidance if opening fails), `"Add other source"`, and `"Local webcam"` / `"IP camera / RTSP"` / `"Web stream URL"` / `"Video file"` choices, and hid the legacy module dropdown on `EventsSearchPage.tsx`. Verified `npx tsc --noEmit`, `npm run build`, and full backend `pytest` pass.
- **Why:** Match the owner's streamlined webcam-first workflow cleanly without deleting backend trigger/module code or breaking existing tests.

### Entry 77 — UI rebuild, step 4: Rebuild shell, tokens, typography, and pages to match Arch-Nemesis in green
- **What:** Rebuilt the GodsEyE frontend visual architecture (`tokens.css`, `BrandMark.tsx`, `Primitives.tsx`, `Sidebar.tsx`, `AppShell.tsx`, `App.tsx`, `LiveMonitorPage.tsx`, `SourcesPage.tsx`, `EventsSearchPage.tsx`, `SettingsPage.tsx`) to match Arch-Nemesis proportions, typography, borders, shadows, and layout while keeping 100% of the green palette.
- **How:** Replaced `#A3E635` accents with the strict green palette (`#04120C` canvas, `#0A2418` panel/card/sidebar, `#0F3320` surface, `#10B981` primary accent, `#22C55E` bright indicator, `#ECFDF5`/`#86EFAC` text, `0.12`/`0.24` hairline borders, and `--shadow-card`). Switched desktop sidebar (`#app-sidebar`, 256px) to default collapsed with persistent `localStorage`, fixed `top-3` floating toggle and status pill, 28px nav item rows, geometric hexagon-eye `BrandMark`, centered hero studio (`60px/600` gradient `h1`) on empty `/`, and consistent `max-w-5xl` Arch-Nemesis inner-page headers (`← Back to Live Monitor` + `24px/700` `h1` + mono subtitles). Verified `npx tsc --noEmit` and `npm run build` pass.
- **Why:** Bring GodsEyE's visual hierarchy, restraint, spacing, and typography into full structural parity with Arch-Nemesis ahead of product simplification in step 5.

### Entry 76 — UI rebuild, step 3: Measure computed CSS differences against Arch-Nemesis
- **What:** Measured real `getComputedStyle()` metrics side by side between Arch-Nemesis (`http://localhost:3000`) and current GodsEyE (`http://127.0.0.1:5173`) and recorded the full comparison table in `data\test_outputs\ui_rebuild\step3_compare.txt`.
- **How:** Ran Playwright `compare_styles.py --stage before` across desktop home (`/`), `/estimator`, and `/sources`, comparing sidebar default state, sidebar width/background/border/item height/font, page background/grid, hero and inner `h1` fonts, card background/border/radius/shadow, button styling, gaps, and keyframe animations. Key measured gaps: desktop sidebar default open vs Arch-Nemesis collapsed (`False` vs `True`), sidebar item height (`32px` vs `28px`), hero `h1` size/weight (`30px/700` vs `60px/600`), inner `h1` size (`30px` vs `24px`), card elevation shadow (`none` vs subtle `shadow-sm`) and heavy emerald border/slab surface (`0.22` alpha `#0F3320`) vs subtle card elevation (`#0A2418` + `0.10-0.12` alpha hairline), and sticky top header bar vs fixed `top-3` floating controls.
- **Why:** Ground the visual rebuild in objective DOM measurements so step 4 fixes exact layout, typography, border, spacing, and animation parity while switching all accents to green.

### Entry 75 — UI rebuild, step 2: Capture current GodsEyE UI before rebuilding
- **What:** Captured baseline screenshots (1440x900) of every existing GodsEyE page and shell state under `data\test_outputs\ui_rebuild\godseye_before\`.
- **How:** Started GodsEyE backend (`uvicorn` on 127.0.0.1:8000 with isolated `ui_test.db` and `GODSEYE_VLM_PROVIDER=claude`) and Vite dev server (`127.0.0.1:5173`), then captured 7 screenshots via Playwright (`before_home.png`, `before_sources.png`, `before_modules.png`, `before_events.png`, `before_triggers.png`, `before_settings.png`, `before_home_collapsed.png`). Fixed test env `GODSEYE_VLM_INTERVAL_SEC` from 3600 to 60 so `GET /api/settings` validation (`<= 60`) returned HTTP 200.
- **Why:** Preserve a visual "before" snapshot of the current UI (including sample-video defaults, visible Modules/Triggers routes, and current forest-green cards/sidebar layout) to measure against Arch-Nemesis in step 3 and verify the rebuild in step 6.

### Entry 74 — UI rebuild, step 1: Capture Arch-Nemesis reference UI and inventory pages
- **What:** Started the read-only Arch-Nemesis web app (`reference\arch-nemesis\apps\web`) locally on port 3000 and captured desktop screenshots (1440x900) of its pages and states under `data\test_outputs\ui_rebuild\arch\`.
- **How:** Ran `npm run dev -- --port 3000` in `reference\arch-nemesis\apps\web` without altering any reference files, then used headless Chromium Playwright (`capture_arch.py` over `http://localhost:3000`) to capture 10 screenshots (`arch_home_empty_dark.png`, `arch_home_sidebar_open.png`, `arch_home_light.png`, `arch_history_empty.png`, `arch_history_active.png`, `arch_sidebar_active.png`, `arch_estimator.png`, `arch_models.png`, `arch_models_advisor.png`, `arch_admin.png`) alongside existing `reference\screenshots\arch_01..07*.png`, and inspected all 9 app routes (`/`, `/history`, `/models`, `/models/advisor`, `/models/[...repoId]`, `/estimator`, `/design/[id]`, `/admin`, `/admin/designs/[id]/[n]`).
- **Why:** Establish a real, visually verified reference baseline of Arch-Nemesis's layout, collapsible sidebar (`256px`), typography (`Plus Jakarta Sans` + `JetBrains Mono` + gradient hero display), dot/line studio grid backgrounds, cards, buttons, and spacing before capturing and measuring GodsEyE's current UI.

### Entry 73 — Sources 2, step 8: Verify cleanup, full pytest suite, tsc, and Vite build

- **What**: Confirmed zero active test processes (`mediamtx`, `ffmpeg`, `uvicorn`, `vite`, test runners) and zero listeners on ports `8000`, `8554`, `8555`, `8556`, and `5173` (`data/test_outputs/sources2/step8_ports.txt`), then verified full backend and frontend suites.
- **How**: Ran `pytest` (`47 passed in 32.85s`, saved in `step8_pytest.txt`), `npx tsc --noEmit` (`TSC_EXIT=0`), and `npm run build` (`BUILD_EXIT=0`, saved in `step8_frontend.txt`), plus final `git status` and `git log --oneline -10` (`step8_git.txt`).
- **Why**: Confirms all 39 pre-existing tests plus 8 new tests pass after the final code edit, the TypeScript/Vite build compiles cleanly, and no background test processes remain.

### Entry 72 — Sources 2, step 7: Update docs/SOURCES.md with profiled limits, auth, reconnect, and concurrency results

- **What**: Updated `docs/SOURCES.md` with exact measurements from Steps 1–6: Step 2 high-resolution before/after `detection_fps` and `drop_delta` (`1080p30` `18.49 -> 28.10`, `4K30` `8.55 -> 18.26`, `720p30` `30.00`), Step 3 zeroed FPS on reconnect, Step 4 external MJPEG HTTP ~13 FPS diagnosis, Step 5 MediaMTX auth and zero-leak SQLite masking result, and Step 6 three-source 720p30 concurrency table (`14.58 / 14.51 / 14.55`, total `43.63` FPS).
- **How**: Replaced batch 1 placeholder wording in `docs/SOURCES.md` using verified outputs from `data/test_outputs/sources2/` and explicitly noted what remains untested (e.g., `1080p60` post-Step 2, real LAN IP cameras, screen capture, YouTube).
- **Why**: Keeps `docs/SOURCES.md` strictly accurate and aligned with current code and measured hardware limits.

### Entry 71 — Sources 2, step 6: Benchmark 3 concurrent 720p30 file sources and verify detector fairness

- **What**: Ran three simultaneous `1280x720` 30 fps `file` sources (`h264_1280x720_30fps.mkv`) for 60 s with VLM off (`data/test_outputs/sources2/test_step6_concurrent.py`, output `step6_concurrent.txt` and `step6_concurrent.csv`), without changing application code.
- **How**: Averaged steady-state `t=10..60 s` per-source metrics and inspected detector locking across `main.py:76-82`, `manager.py:114-121`, `pipeline.py:53,141`, and `detector.py:47,133-141,158`.
- **Why**: All 3 sources stayed `connected` at full capture FPS (`29.87`, `30.07`, `29.87`) and split YOLO inference fairly via `YoloByteTracker._infer_lock` (`avg_det_fps` of `14.58`, `14.51`, `14.55`, total `43.63` FPS, `drop_delta` `667`/`679`/`668`, `cpu=44.5%`, `gpu=66.5%`, `mem=225MiB`) with no source starvation (`min_det_fps` `9.90–9.95` across all three). Note that `self._infer_lock` serializes one frame at a time through `YOLO.predict()`, capping total multi-stream throughput around `~43–44` FPS at `720p` while per-source `BYTETracker` instances stay independent.

### Entry 70 — Sources 2, step 5: Test real RTSP authentication and mask credentials persisted in SQLite

- **What**: Configured local MediaMTX v1.21.4 with mandatory internal authentication for both publish and read, tested valid vs wrong RTSP credentials end-to-end (`data/test_outputs/sources2/test_step5_auth.py`), and fixed a credential leak found in the SQLite `sources` table (`repositories.py:15,92`) with `backend/tests/test_step5_db_masking.py` (`1 failed` before -> `1 passed` after).
- **How**: Verified valid credentials connected cleanly (`state=connected`, `1280x720`, `cap_fps=31.64`), while wrong password entered `reconnecting` with `last_error="Could not connect to RTSP stream"`, retry intervals `[3.8, 5.87, 6.31] s` (before fix: `[4.8, 2.64, 7.01] s`), and `/api/health` max `27.0 ms` (`mean=4.7 ms`, `< 2000 ms`). Auditing before the fix found raw `user:pass@` persisted in SQLite `sources.uri`; updating `GodsEyeRepository.upsert_source` to persist `mask_uri_credentials(cfg.uri)` reduced `Select-String` matches across `backend_run.log`, API JSON, SQLite `sources`, and frontend `/api/*` proxy responses to `0` (`step5_selectstring.txt`).
- **Why**: Ensures persisted source rows in SQLite cannot expose camera passwords on disk, matching the masking already enforced in API responses and logs.

### Entry 69 — Sources 2, step 4: Diagnose MJPEG-over-HTTP ~13.76 FPS limit as external to GodsEyE

- **What**: Measured the local `http://127.0.0.1:8556/mjpeg` stream without GodsEyE (`data/test_outputs/sources2/test_step4_mjpeg.py`, output `step4_mjpeg.txt`) using four checks: producer rate, raw `urllib` multipart HTTP client, standalone `ffmpeg`, and plain `cv2.VideoCapture` loop.
- **How**: Ran 10 s producer/HTTP measurements and 20 s `ffmpeg` (`-f null -`) and `cv2.VideoCapture(CAP_FFMPEG)` read loops against the same test MJPEG broadcaster.
- **Why**: While the `ffmpeg image2pipe` producer generated `30.00 FPS` (`300 frames in 10.00 s`), every external HTTP consumer saw the same ~13 FPS ceiling: raw `urllib` HTTP client `13.36 FPS` (`134 frames in 10.03 s`), `ffmpeg` alone `12.94 FPS` (`266 frames in 20.56 s`), and plain `cv2.VideoCapture` `13.20 FPS` (`264 frames in 20.00 s`, mean `read_ms=75.75 ms`). This matches GodsEyE's `13.76 FPS`, proving the limit sits in the Python HTTP test server/loopback MJPEG transport rather than GodsEyE app code, so no app fix was made.

### Entry 68 — Sources 2, step 3: Zero stale capture_fps and detection_fps when not connected

- **What**: Fixed `SourceManager._to_public` (`manager.py:89-103`) to return `capture_fps=0.0` and `detection_fps=0.0` whenever `state != "connected"`, and reset `self.capture_fps = 0.0` inside `CaptureWorker._set_state` (`worker.py:81-86`) on disconnect so reconnect recovery does not blend stale EMA peaks.
- **How**: Added `backend/tests/test_step3_stale_fps.py` (`2 failed` before -> `2 passed in 2.63s` after) and re-ran the 15 s RTSP kill-and-restart test with MediaMTX + `ffmpeg -re -stream_loop -1` (`data/test_outputs/sources2/test_step3_reconnect.py`, saved in `step3_reconnect.txt` and `step3_reconnect.csv`).
- **Why**: Every sample during `reconnecting` (`t=0.00..18.12 s`) reported `cap_fps=0.00` and `det_fps=0.00` instead of the old frozen `45.28`/`24.68`, and after publisher restart at `t=15.09 s` the stream reconnected at `t=19.14 s` and resumed at `~31–32` FPS cleanly.

### Entry 67 — Sources 2, step 2: Downscale >1280 px frames before YOLO and encode overlays/JPEGs lazily

- **What**: Reduced high-resolution pipeline latency in `detector.py`, `overlay.py`, `pipeline.py`, `routes_streams.py`, `base.py`, and `vlm/worker.py`, verified by `backend/tests/test_step2_highres_opt.py` (`2 failed, 1 passed` before -> `3 passed` after; full suite `44 passed in 32.55s`) and exact detection-count parity on `data/sample_videos/test.mp4` (`768x432`, 360 frames, before & after both `{'chair': 1, 'dog': 4, 'person': 216}`).
- **How**: Downscaled frames wider than `max_stream_width` (`1280`) once via `cv2.INTER_AREA` inside `YoloByteTracker.track_frame` and scaled boxes back to source coordinates (leaving `<=1280` inputs such as `720p` and `test.mp4` unchanged), moved resize ahead of `.copy()` and drawing inside `render_overlay_and_encode`, skipped per-frame overlay/JPEG work in `PerceptionPipeline` when zero WS/MJPEG stream consumers exist (rendering lazily on `/snapshot`, first stream frame, or event candidates), and removed eager per-frame `encode_raw_jpeg` in favor of on-demand encoding in `VLMWorker`.
- **Why**: Over `t=10..40 s` 40 s benchmarks (`step1_profile.txt` vs `step2_profile_after.txt`), `1080p30` `avg_det_fps` jumped from `18.49` to `28.10` (`drop_delta` `282` -> `14`), `4K30` `avg_det_fps` jumped from `8.55` to `18.26` (`drop_delta` `530` -> `264`), and `720p30` held steady at `30.00` FPS (`drop_delta` `26` -> `6`).

### Entry 66 — Sources 2, step 1: Add GODSEYE_STAGE_TRACE and profile 720p, 1080p, and 4K

- **What**: Added `GODSEYE_STAGE_TRACE=1` (off by default) buffered CSV timing across capture and perception (`base.py:50-53`, `worker.py:200-203,277-286`, `detector.py:111-147`, `overlay.py:24-175`, `pipeline.py:106-262`), verified off-by-default behavior in `backend/tests/test_stage_trace.py` (`2 passed in 5.42s`), and profiled `1280x720`, `1920x1080`, and `3840x2160` 30 fps files for 40 s each (`data/test_outputs/sources2/step1_profile.txt`).
- **How**: Recorded `decode_read_ms`, `preprocess_ms`, `yolo_tracker_ms`, `overlay_draw_ms`, `jpeg_encode_ms`, `raw_jpeg_ms`, `event_engine_ms`, and `pipeline_total_ms` into `stage_<file>.csv` using `profile_stages.py` with VLM off.
- **Why**: At both 1080p (`30.378 ms` mean / `23.217 ms` p50) and 4K (`57.651 ms` mean / `45.880 ms` p50), `yolo_tracker_ms` is the single largest individual stage (passing full high-res BGR frames into Ultralytics/ByteTrack instead of downscaling once beforehand). Overlay + double JPEG encoding (`overlay_draw_ms` + `jpeg_encode_ms` + `raw_jpeg_ms`) combines to `29.383 ms` at 1080p (`47%` of `62.233 ms` total) and `67.439 ms` at 4K (`52%` of `130.816 ms` total), including unconditional `raw_jpeg` encoding on every frame.

### Entry 65 — Sources, step 8: Verify cleanup, backend pytest, and frontend build

- **What**: Stopped the test backend daemon, confirmed no test servers/ports (`8000`, `8554`, `8555`, `8556`) or worker processes (`mediamtx`, `ffmpeg`, `uvicorn`) remain active (`data/test_outputs/sources/step8_ports.txt`), and ran full backend and frontend verification.
- **How**: Ran `pytest` (`39 passed in 44.57s`, saved in `step6_full_pytest.txt`), `npx tsc --noEmit` (`TSC_EXIT=0`), and `npm run build` (`BUILD_EXIT=0`, saved in `step8_frontend.txt`), plus final `git status` and `git log --oneline -10` (`step8_git.txt`).
- **Why**: Ensures no orphaned test servers remain on local ports and confirms the HLS pacing fix and documentation left both backend and frontend clean and green.

### Entry 64 — Sources, step 7: Document source support matrix in docs/SOURCES.md

- **What**: Created `docs/SOURCES.md` summarizing accepted source types (`file`, `rtsp`, `webcam`), exact measured performance across all tested file formats, RTSP, HLS (before/after fix), MJPEG-over-HTTP, and 3-source concurrency, plus the list of untested source types.
- **How**: Recorded exact metrics from `step1_accepts.txt`, `step3_files.txt`, `step4_rtsp.txt`, `step5_http.txt`, and `step6_hls_after.txt`, along with one-sentence explanations for real IP cameras, phone IP-camera apps, screen capture, YouTube URLs, and the out-of-batch webcam note.
- **Why**: Gives users and developers a single accurate reference showing which video inputs work out of the box, expected FPS/hardware limits at higher resolutions (1080p60 / 4K), and what formats still need external bridges or new capture backends.

### Entry 63 — Sources, step 6: Pace HTTP/HLS streams by native FPS when target_fps is unset

- **What**: Fixed unthrottled HLS capture bursts in `backend/app/capture/worker.py` (`CaptureWorker._read_native_fps` and `_open_capture`) and added 3 unit tests in `backend/tests/test_sources_http_fps.py`.
- **How**: Extracted `_read_native_fps()` (returns `CAP_PROP_FPS` when in `(0, 120]`, reused across `file` and HTTP streams) and applied it for `http://`/`https://` URIs when `target_fps` is unset while leaving live `rtsp://` pacing unchanged. Verified `tests/test_sources_http_fps.py` failed before (`1 failed, 2 passed`: `assert 0.0 == 30.0`, saved in `step6_pytest_before.txt`) and passed after (`3 passed in 0.41s`, saved in `step6_pytest_after.txt`), then re-ran HLS (`http://127.0.0.1:8555/stream.m3u8`) for 40 s (`step6_hls_after.txt`).
- **Why**: HLS `.ts` segments download in chunks, so leaving `fps=0.0` caused `63.72` capture FPS, `16.39` detection FPS, and `1,252` dropped frames over `t=10..60 s` (25.0 drops/s). With native FPS pacing (`30.0`), the post-fix 40 s HLS benchmark (`t=10..40 s`) dropped burst rate to `avg_cap_fps=28.22`, raised detection throughput to `avg_det_fps=23.84`, and reduced `drop_delta` to `157` (5.2 drops/s, ~79% lower drop rate).

### Entry 62 — Sources, step 5: Test HLS and MJPEG-over-HTTP streams

- **What**: Tested HTTP-based streams without code changes (`data/test_outputs/sources/test_http.py`, output `step5_http.txt`): (1) HLS `http://127.0.0.1:8555/stream.m3u8` generated by looping `h264_1280x720_30fps.mkv` into `data/tools/hls` via `ffmpeg` and served by Python `http.server`; (2) MJPEG-over-HTTP `http://127.0.0.1:8556/mjpeg` streamed via `ffmpeg` -> `multipart/x-mixed-replace`.
- **How**: Added both URLs via `POST /api/sources` with `kind="rtsp"` (since `manager.py` accepts `http://`/`https://` under `rtsp`) and sampled `/api/sources` and CPU/GPU for 60 s each (`t=10..60 s` averages).
- **Why**: Both opened directly with OpenCV/FFmpeg (`state=connected`, `1280x720`, `distinct_errors=[]`), confirming `http://` HLS and MJPEG work out of the box without API rejection. However, HLS captured in unpaced segment bursts (`avg_cap_fps=63.72`, `avg_det_fps=16.39`, `drop_delta=1252`, `cpu_avg=39.5%`, `gpu_avg=19.3%`, `mem_avg=319MiB`) because `worker.py` does not fall back to `CAP_PROP_FPS` for `kind="rtsp"`, while MJPEG-over-HTTP averaged `13.76` capture FPS (`avg_det_fps=13.97`, `drop_delta=8`, `last_read_ms` ~51–114 ms, `cpu_avg=36.0%`, `gpu_avg=35.1%`, `mem_avg=321MiB`).

### Entry 61 — Sources, step 4: Measure RTSP stream, reconnect, URL/auth errors, and 3-source concurrency

- **What**: Tested live RTSP ingestion using local MediaMTX v1.21.4 (`127.0.0.1:8554`, `data/tools/mediamtx`) fed by `ffmpeg -re -stream_loop -1` TCP publishers (`data/test_outputs/sources/test_rtsp.py`, output `step4_rtsp.txt`).
- **How**: Ran (4) single `cam1` (`1280x720` 30 FPS) for 60 s (`t=10..60 s` average), (4a) 15 s publisher kill and restart reconnect test, (4b) bad path (`rtsp://127.0.0.1:8554/nope`) and credentialed URI masking/log leak check + `/api/health` latency, and (4c) 2 RTSP streams (`1280x720` 30 FPS + `640x360` 24 FPS) plus 1 `file` source (`640x360` 24 FPS) concurrently for 40 s.
- **Why**: Single RTSP `cam1` ran cleanly (`state=connected`, `avg_cap_fps=31.95`, `avg_det_fps=26.92`, `drop_delta=255`, `cpu_avg=68.4%`, `gpu_avg=45.7%`, `mem_avg=253MiB`). Killing ffmpeg switched `cam1` to `reconnecting` within 1.0 s (`Could not connect to RTSP stream`), and restarting ffmpeg at `t=15.11 s` restored `connected` at `t=19.14 s`. Bad path `/nope` stayed `reconnecting` with `health_ms` between `2.0` and `16.7 ms` (< 2000 ms), credentialed URI returned masked `rtsp://***:***@127.0.0.1:8554/cam1` (`secret_in_api=False`, `backend_run.log` leak=`False`; note default MediaMTX allows anonymous read so the test path accepted the connection). Under 3 concurrent sources, all 3 stayed `connected` at full capture rate (`31.47`, `26.29`, `24.97` FPS) and shared detection fairly (`13.35`, `13.45`, `13.43` FPS).

### Entry 60 — Sources, step 3: Measure all 8 media files as file sources

- **What**: Ran each of the 8 synthetic media files (`h264_640x360_24fps.mp4`, `h264_1280x720_30fps.mkv`, `mjpeg_640x480_25fps.avi`, `vp9_854x480_30fps.webm`, `h264_1920x1080_30fps.mp4`, `h264_1920x1080_60fps.mp4`, `hevc_1280x720_30fps.mp4`, `h264_3840x2160_30fps.mp4`) one at a time for 40 seconds each through GodsEyE (`loop_file=true`, VLM disabled via `GODSEYE_VLM_PROVIDER=claude` and `GODSEYE_VLM_INTERVAL_SEC=3600`, isolated DB at `data/test_outputs/sources/sources_test.db`), averaging `t=10..40 s` metrics. Output saved in `data/test_outputs/sources/step3_files.txt`.
- **How**: Executed `data/test_outputs/sources/test_files.py` against the local FastAPI backend (`127.0.0.1:8000`).
- **Why**: All 8 formats/codecs/containers opened and ran cleanly (`OK`). At 720p and below (`640x360`, `640x480`, `854x480`, `1280x720` H.264/MKV/HEVC/VP9/MJPEG), capture hit 25.40–30.86 FPS (matching source FPS) and YOLO detection kept pace at 25.41–30.30 FPS (`drop_delta` 7–79). At `1920x1080` 30 FPS (`avg_cap_fps=28.99`, `avg_det_fps=15.18`, `drop_delta=364`), `1920x1080` 60 FPS (`avg_cap_fps=45.95`, `avg_det_fps=14.59`, `drop_delta=794`), and `3840x2160` 30 FPS (`avg_cap_fps=25.29`, `avg_det_fps=6.09`, `drop_delta=497`, CPU 77.1%), capture ran slightly or noticeably below source FPS on 60 FPS / 4K and detection became the bottleneck.

### Entry 59 — Sources, step 2: Generate and probe 8 test media files
- **What:** Generated 8 looped `32.0 s` test media files (`640x360` H.264 24fps mp4, `1280x720` H.264 30fps mkv, `640x480` MJPEG 25fps avi, `854x480` VP9 30fps webm, `1920x1080` H.264 30fps mp4, `1920x1080` H.264 60fps mp4, `1280x720` HEVC 30fps mp4, and `3840x2160` H.264 30fps mp4) from `data/sample_videos/test.mp4` under `data/test_outputs/sources/media/` and saved `ffprobe` metadata to `data/test_outputs/sources/step2_probe.txt`.
- **How:** Ran `data/test_outputs/sources/make_media.py` using `ffmpeg -stream_loop -1` and `ffprobe`.
- **Why:** To provide deterministic, >=30 s synthetic sources covering container formats, codecs, resolutions up to 4K, and frame rates up to 60 fps.

### Entry 58 — Sources, step 1: Document accepted source kinds, backends, and UI options
- **What:** Audited `backend/app/capture/base.py`, `backend/app/capture/manager.py`, `backend/app/capture/worker.py`, and `frontend/src/pages/SourcesPage.tsx`, saving the exact acceptance matrix to `data/test_outputs/sources/step1_accepts.txt`.
- **How:** Inspected `SourceKind`, `_validate_source`, `_open_capture`, `mask_uri_credentials`, and the Sources UI form.
- **Why:** The API accepts `webcam` (integer index `>= 0`), `rtsp` (`rtsp://`, `rtsps://`, `http://`, `https://` opened via `CAP_FFMPEG` fallback default), and `file` (existing file opened via `cv2.VideoCapture`), while the UI exposes `"Video File"`, `"RTSP / IP Camera"`, and `"Local Webcam"`.

### Entry 57 — Detect trace, step 4: Verify full backend tests and frontend build
- **What:** Verified all `36/36` backend pytest cases pass (`39.90s`, `data/test_outputs/detect_trace/step4_pytest.txt`), `npx tsc --noEmit` exits `0` (`step4_tsc.txt`), and `npm run build` succeeds (`built in 5.48s`, `step4_build.txt`).
- **How:** Ran full pytest in `backend` and TypeScript + Vite build in `frontend`.
- **Why:** Confirmed the optional `GODSEYE_DETECT_TRACE` instrumentation and all existing Milestone A–G tests and frontend build remain green.

### Entry 56 — Detect trace, step 3: Analyze per-frame detections and replay EventEngine
- **What:** Ran `data/test_outputs/detect_trace/analyze_detect.py` on `detections_run180.csv` and `events.json`, writing `data/test_outputs/detect_trace/analysis.txt`.
- **How:** Computed frame/class counts, bottle and person gap statistics, matched `events.json` to gaps, and replayed all recorded frames through `EventEngine()`.
- **Why:** In the 180 s window (`2695` frames, `15` zero-detection frames), `person` (`2683` rows, max gap `0.281 s`, `0` gaps `> 0.5 s`) and `chair` (`142` rows) were detected, and `EventEngine()` replay agreed `100%` (`AGREE=True`) with `events.json`. However, `0` `bottle` detections occurred in this run, so the data **cannot decide** whether a `3.0 s` grace is enough for the bottle.

### Entry 55 — Detect trace, step 2: Run 180 s webcam capture with per-frame detection trace
- **What:** Passed the Step 2 brightness gate (`avg_5_means = 221.52 >= 80`, `8.27 fps` pre; `126.53`, `12.31 fps` post), ran the backend for `180 s` with `GODSEYE_CAPTURE_TRACE=1` and `GODSEYE_DETECT_TRACE=1`, and saved `api.csv`, `detections_run180.csv`, `events.json` (`26` events), `descriptions.json` (`11` descriptions), and snapshots at `t=30, 90, 150 s` under `data/test_outputs/detect_trace/`.
- **How:** Verified port `8000` had no listener, added webcam index `0` via `POST /api/sources`, ran `run_180s.py`, then stopped the backend before the post-run brightness check.
- **Why:** Recorded ground-truth per-frame detections, confidence scores, and event transitions to measure bottle/person detection gaps and replay `EventEngine`.

### Entry 54 — Detect trace, step 1: Add optional GODSEYE_DETECT_TRACE per-frame CSV log
- **What:** Added buffered per-frame detection CSV logging (`GODSEYE_DETECT_TRACE=1`, off by default) in `backend/app/perception/pipeline.py` and added two unit tests in `backend/tests/test_detect_trace.py`.
- **How:** At `PerceptionPipeline._run_loop()` (`track_frame` call), when `GODSEYE_DETECT_TRACE=1`, writes `data/test_outputs/detect_trace/detections_<run>.csv` with `buffering=1`, logging one row per detection and one empty-class row for zero-detection processed frames (`source_id,frame_id,wall_ms,mono_s,class_name,track_id,confidence,x1,y1,x2,y2`).
- **Why:** To measure exact per-frame detection gaps and confidence distributions in production without altering `EventEngine` or YOLO/ByteTrack parameters.

### Entry 53 — Left diag, step 5: Verify full backend tests and frontend build
- **What:** Verified all `34/34` backend pytest cases pass (`40.03s`, `data/test_outputs/left_diag/step5_pytest.txt`), `npx tsc --noEmit` exits `0` (`step5_tsc.txt`), and `npm run build` succeeds (`built in 9.43s`, `step5_build.txt`).
- **How:** Ran full pytest in `backend` and TypeScript + Vite build in `frontend` after the Step 4 `EventEngine` fix.
- **Why:** Confirmed the `3.0 s` grace window and `IoU >= 0.5` track re-association fix resolves spurious `"left"` events without breaking any existing Milestone A–G tests or frontend build.

### Entry 52 — Left diag, step 4: Fix EventEngine grace window and IoU track re-association
- **What:** Raised `EventEngine` default `disappear_grace_sec` from `1.5` to `3.0` s and added `reassociate_iou_threshold = 0.5` in `backend/app/events/engine.py`, plus added a 5 s real-departure and 3-hit confirmation test in `backend/tests/test_left_repro.py` (`2 passed` in `data/test_outputs/left_diag/step4_after.txt`).
- **How:** When a newly confirmed (`confirm_hits=3`) track matches an unseen confirmed track of the same `class_name` within `disappear_grace_sec=3.0 s` and `IoU >= 0.5`, `EventEngine` carries forward the track state and removes the old ID without emitting `"left"` or a duplicate `"entered"`.
- **Why:** Run A's same-ID `"left"`->`"entered"` cycles (`id=12 -> 12` at `26.44->28.50 s`, `56.41->57.47 s`, `70.18->78.25 s`, all `class=bottle`) showed cause (1): YOLO/tracker missed detections for `>= 1.5 s` near `yolo_conf=0.35`, triggering premature `"left"` events and later new-ID re-entries (`12->25`, `76->99->103`). `3.0 s` matches ByteTrack's `track_buffer=45` (`3.0 s` at `15 fps`) while still firing `"left"` when an object is gone `>= 3.0 s` (tested at `5.0 s`) and keeping the 3-hit confirmation rule intact.

### Entry 51 — Left diag, step 3: Add synthetic 15 FPS pytest reproducing spurious left event
- **What:** Added `backend/tests/test_left_repro.py` feeding `EventEngine` 3 s of `person` `track_id=1`, `1.6 s` of empty detections, and 3 s of `person` `track_id=2` at the same bbox `(100, 80, 220, 320)`, and saved the failing run to `data/test_outputs/left_diag/step3_repro.txt`.
- **How:** Ran `.venv/Scripts/python.exe -m pytest -s -v tests/test_left_repro.py`.
- **Why:** Confirmed that before any fix, `EventEngine` emits `person #1 left scene` + `count_changed (1->0)` at `t=4.467s (f=67)` and `person #2 entered scene` + `count_changed (0->1)` at `t=4.733s (f=71)`.

### Entry 50 — Left diag, step 2: Replay Run A and B event and trace logs
- **What:** Replayed `events_A/B.json`, `trace_A/B.csv`, and `api_A/B.csv` from `data/test_outputs/webcam_retest_v2/` via `data/test_outputs/left_diag/replay.py`, saving results to `data/test_outputs/left_diag/step2_replay.txt`.
- **How:** Listed all `entered`/`left` events with `track_id`, `class`, and `metadata`, measured gaps between each `"left"` and next `"entered"`, checked `api_*.csv` `active_tracks` in `[t-3s, t+3s]`, and checked whether saved artifacts contain per-frame detections.
- **Why:** In both runs, all 5 `"left"` events in Run A and all 3 `"left"` events in Run B were `class=bottle` (`active_tracks` stayed `1` around every `"left"` because the person track never left), sometimes re-entering with the same ID (`track_id=12` in Run A) and sometimes a new ID (`12->25` in A; `76->99->103` in B). The saved logs do not contain per-frame detections or track IDs, so they cannot prove whether YOLO missed frames for `>= 1.5 s` or ByteTrack dropped/switched IDs continuously.

### Entry 49 — Left diag, step 1: Inspect EventEngine and ByteTrack/YOLO settings
- **What:** Read `backend/app/events/engine.py` (lines 1–265), `backend/app/perception/detector.py` (lines 1–154), `backend/app/perception/pipeline.py` (lines 1–120), `backend/app/config.py`, and Ultralytics `bytetrack.yaml` to trace how tracks and `"left"` events work, saving excerpts to `data/test_outputs/left_diag/step1_code.txt`.
- **How:** Inspected `TrackStateEntry`, `EventEngine.process_detections()`, `YoloByteTracker._tracker_cfg`, and `settings.yolo_conf`.
- **Why:** `EventEngine` keys tracks strictly by integer `track_id` (`confirm_hits=3`, `disappear_grace_sec=1.5`) with no cross-ID box/IoU continuity, while `YoloByteTracker` runs YOLO at `yolo_conf=0.35` with ByteTrack `track_buffer=45`, `track_high_thresh=0.45`, `track_low_thresh=0.15`, `new_track_thresh=0.45`, `match_thresh=0.70`, `fuse_score=True`.

### Entry 48 — Webcam re-test v2, step 1: Record lit-room 180 s runs with brightness gate
- **What:** Repeated the two 180 s webcam runs (`Run A` monitor closed, `Run B` monitor open in Playwright Chromium) with pre/post brightness gates under `data/test_outputs/webcam_retest_v2/`. The test in Entry 47 was invalid because the image was dark.
- **How:** Verified port 8000 had no listener, ran the brightness gate (`avg_5_means = 130.82 >= 80`, `12.43 fps` pre; `183.79`, `12.00 fps` post), ran `run_phases.py` for A and B with `GODSEYE_CAPTURE_TRACE=1` and `/api/sources/{id}/snapshot` captures at `t=45, 120, 165 s`, then ran `analyze.py` with manual `PERSON`/`NO_PERSON`/`UNCLEAR` description labelling.
- **Why:** To measure sustained webcam capture, detection, and VLM agreement in a lit room. **NO COLLAPSE** occurred in either run (`t=10..180 s`): Run A averaged `15.012 fps` trace (`15.542 fps` API capture, `15.224 fps` detection, max gap `189.66 ms`); Run B averaged `15.012 fps` trace (`15.343 fps` API capture, `15.459 fps` detection, max gap `408.72 ms`) — both higher than the old dark runs (`7.500` and `7.506 fps`). Detector and manual VLM labels had `0` disagreements (`38/38` `PERSON` in A, `37/37` `PERSON` in B; `WALKING`/`SITTING_STILL` `MATCH`, `EMPTY_1`/`EMPTY_2` `MISMATCH`). No `backend/app` or `frontend` files were changed.

### Entry 47 — Webcam re-test, step 1: Record two 180 s runs (monitor closed vs open)
- **What:** Re-tested webcam index 0 (`640x480`, `CAP_DSHOW`, `30/30` frames at `6.93 fps` standalone) across two 180 s runs with `GODSEYE_CAPTURE_TRACE=1`: Run A with Live Monitor closed and Run B with Live Monitor open in Playwright Chromium.
- **How:** Ran `run_phases.py` (`60 s` countdown + `0-30 s` `EMPTY`, `30-90 s` `WALKING`, `90-150 s` `SITTING_STILL`, `150-180 s` `EMPTY`), polling `/api/sources` every `2 s`, GPU/CPU every `10 s`, and capturing `trace_A.csv`/`trace_B.csv`, `events_*.json`, `descriptions_*.json`, and `screenshot_B_t60.png`. Analyzed both runs with `analyze.py`.
- **Why:** To verify whether webcam FPS collapses after ~100 s or when the Live Monitor UI is open. **NO COLLAPSE** occurred in either run (`t=10..180 s`): Run A averaged `7.500 fps` trace (`7.540 fps` API capture, `7.586 fps` detection, max gap `208.54 ms`, `0` dropped frames); Run B averaged `7.506 fps` trace (`7.539 fps` API capture, `7.563 fps` detection, max gap `164.25 ms`, `0` dropped frames). Both runs had `0` events and `0` `active_tracks` across all phases (`EMPTY_1` and `EMPTY_2` `MATCH`, `WALKING` and `SITTING_STILL` `MISMATCH`; VLM descriptions vs detector disagreed `11/49` times in Run A and `6/42` times in Run B). Only `decision.md` and `data/test_outputs/webcam_retest/` were touched.

### Entry 46 — Model comparison, step 1: Compare clean-frame counts without detector hints
- **What:** Measured `gemini-3.5-flash-lite` (configured Model A) against `gemini-3.5-flash` (non-lite Model B) on 8 clean frames (`[5, 50, 120, 200, 240, 300, 350, 355]`, `truth_status=UNVERIFIED`) from `data/sample_videos/test.mp4` without detector counts in the prompt (`P1` production prompt minus `Detections`, `P2` integer count x2).
- **How:** Extracted clean JPEGs via `encode_raw_jpeg` (`768x432`), used the Gemini SDK settings from `backend/app/vlm/providers/gemini.py` (`prepare_vlm_jpeg` 768/70, `max_output_tokens=120`, `temperature=0.2`, `MEDIA_RESOLUTION_LOW`, `MINIMAL` thinking), and wrote raw logs, results JSONL, and analysis tables under `data/test_outputs/model_compare/`.
- **Why:** To test whether the VLM can accurately count and describe people from raw frames alone without detector-count hints. `gemini-3.5-flash-lite` succeeded on 24/24 calls (6/6 vs candidate truth on frames `5, 50, 200, 240, 350, 355`; 0 repeat disagreements; `1402.8 ms` avg latency; `0` reported on frames `120` and `300`). `gemini-3.5-flash` had `0/24` HTTP 200 calls (`5` failed after retries with `TimeoutError`/`503`/`429` Free Tier limit `20` and `19` logged as `NOT DONE` without silent fallback). No `backend/app` or `frontend` files were changed.

### Entry 45 — FPS follow-up, step 3: Record final full test and build verification
- **Date and time:** 2026-11-28 21:24 IST
- **Milestone:** FPS Follow-Up — Step 3
- **What changed:**
  - Ran the full backend test suite (`python -m pytest -q`: `32 passed in 44.53s`) and frontend type-check + production build (`npx tsc --noEmit && npm run build`: `2177 modules transformed.`, `✓ built in 13.00s`).
- **How it works:**
  - Confirmed all existing and newly tightened tests (`test_chat_retrieval_prioritizes_event_type_across_multiple_runs` asserting `20` entered events and `test_file_capture_loop_and_stall_do_not_burst_over_source_fps`) pass alongside clean TypeScript compilation and Vite bundling.
- **Why we did it this way:**
  - Verifies zero regressions across capture, perception, SQLite/chat grounding, triggers, health probe, and UI types before closing the follow-up.
- **How I can check that it works:**
  - Inspect `data/test_outputs/fps_followup/step3_pytest.txt`, `step3_frontend_build.txt`, and `step3_git.txt`.

### Entry 44 — FPS follow-up, step 2: Fix file-loop and post-stall burst pacing
- **Date and time:** 2026-11-28 21:22 IST
- **Milestone:** FPS Follow-Up — Step 2
- **What changed:**
  - Updated `CaptureWorker._run_loop()` in `backend/app/capture/worker.py`: initialized `next_due = None` instead of `time.monotonic()` before the first read, removed the `next_due = time.monotonic()` reset on `loop_file` restart, changed delayed-frame recovery from `max(next_due + frame_interval, now_mono)` to `if next_due < now_mono + 0.5 * frame_interval: next_due = now_mono + frame_interval`, and added a 1.0 s sliding `emit_window` cap (`<= ceil(target_fps) + 1` frames).
  - Added `test_file_capture_loop_and_stall_do_not_burst_over_source_fps` in `backend/tests/test_milestone_a.py` (`step2e_test_before_fix.txt` failed with `0.00 ms` bursts at stall/loop boundaries; `step2e_test_after_fix.txt` passed in `17.78 s`).
- **How it works:**
  - Across three 90 s traced runs (`step2c_analysis.txt`), overall throughput was `12.01–12.04` FPS, but resetting `next_due = time.monotonic()` at loop boundaries (`frame % 360 == 1..2`) and setting `next_due = now_mono` after stalls caused `0–10 ms` double-frame emissions (`14` frames in `1 s` windows, spiking `/api/sources` EMA `capture_fps` up to `19.72`).
  - Removing the loop reset, scheduling stalled frames at `now_mono + frame_interval`, and enforcing the 1.0 s window cap eliminated bursts: a post-fix 60 s run (`step2f_post60_analysis.txt`) measured `11.9330` FPS (`min_emit_gap_ms=47`, max `13` frames in any `1 s` window, `/api/sources` `capture_fps` max `12.63`, final `12.02`).
- **Why we did it this way:**
  - Keeps true steady-state 12 FPS pacing intact while guaranteeing neither loop restarts nor OS/decode stalls create catch-up bursts or `17+ FPS` EMA spikes.
- **How I can check that it works:**
  - Run `pytest tests/test_milestone_a.py -k test_file_capture_loop_and_stall_do_not_burst_over_source_fps -v` and inspect `data/test_outputs/fps_followup/step2f_post60_analysis.txt`.

### Entry 43 — FPS follow-up, step 1: Strictly assert all `20` `"entered"` events are retrieved
- **Date and time:** 2026-11-28 21:07 IST
- **Milestone:** FPS Follow-Up — Step 1
- **What changed:**
  - Updated `test_chat_retrieval_prioritizes_event_type_across_multiple_runs` in `backend/tests/test_milestone_f_g.py` to assert `len([item for item in spy_vlm.seen_items if item.type == "entered"]) == 20` alongside the existing 3-run presence and `<= 35` cap assertions.
- **How it works:**
  - Checked against pre-fix code (`git checkout eb19bd8^ -- backend/app/api/routes_chat.py`): the test failed with `AssertionError: assert 0 == 20` (`step1_old_code.txt`), because older `"entered"` events were crowded out by the 200 newer non-entered events.
  - Restored `backend/app/api/routes_chat.py` cleanly (`step1_restore.txt` empty `git diff`) and ran on current code (`step1_new_code.txt`): `1 passed, 11 deselected in 8.68s`.
- **Why we did it this way:**
  - Asserting at least 1 event per run could miss partial truncation inside a run; asserting the exact count of `20` guarantees every `"entered"` event (under the per-type cap of `25`) reaches the chat prompt.
- **How I can check that it works:**
  - Run `pytest tests/test_milestone_f_g.py -k test_chat_retrieval_prioritizes_event_type_across_multiple_runs -v`.

### Entry 42 — Hardening, step 7: Background VLM health probe and cached `/api/health`
- **Date and time:** 2026-11-28 12:28 IST
- **Milestone:** Hardening Batch — Step 7 (honest health check)
- **What changed:**
  - Added `vlm_key_configured`, `vlm_last_ok_at`, and `vlm_last_error` to `HealthResponse` (`backend/app/capture/base.py`), `ProviderHealth` (`backend/app/vlm/base.py`), and `HealthInfo` (`frontend/src/types/api.ts`).
  - Added `probe_health()` to `VLMProvider` (`backend/app/vlm/base.py`) and implemented a real 1-token `generate_content(..., max_output_tokens=1)` probe in `GeminiVLMProvider.probe_health()` (`backend/app/vlm/providers/gemini.py`).
  - Updated `VLMWorker` (`backend/app/vlm/worker.py`) to run `_health_probe_loop()` in the background every `60 s` and expose synchronous `get_cached_health()`, returning `"unknown"` before the first probe, `"healthy"` only if the last probe succeeded within `120 s`, and `"unhealthy"` otherwise.
  - Updated `GET /api/health` (`backend/app/api/routes_health.py`) to read `vlm_worker.get_cached_health()` without blocking.
  - Added `test_background_vlm_health_probe_and_nonblocking_api_health` in `backend/tests/test_milestones_b_c.py` (`8 passed in 12.31s`).
- **How it works:**
  - Checking only whether `GEMINI_API_KEY` was non-empty previously reported `"healthy"` even when Gemini was unreachable or quota-exhausted. Now the background probe verifies real API reachability every `60 s`, while `/api/health` stays instant by reading the cache.
- **Why we did it this way:**
  - Running the probe asynchronously in `VLMWorker` keeps `/api/health` sub-millisecond even during network outages.
- **How I can check that it works:**
  - Run `pytest tests/test_milestones_b_c.py -v` and inspect `GET /api/health` for `vlm_status`, `vlm_key_configured`, `vlm_last_ok_at`, and `vlm_last_error`.

### Entry 41 — Hardening, step 6: Arm trigger outbound spies before trigger creation
- **Date and time:** 2026-11-28 12:24 IST
- **Milestone:** Hardening Batch — Step 6 (trigger test)
- **What changed:**
  - Updated `test_trigger_rules_never_execute_outbound_calls` in `backend/tests/test_milestone_f_g.py` so network spies (`socket.socket.connect`, `socket.create_connection`, `urllib.request.urlopen`, `smtplib.SMTP`, `httpx.AsyncClient.request`, `httpx.Client.request`, plus `requests`/`aiohttp` if loaded) are armed **before** `TestClient` and `POST /api/triggers`, covering trigger creation -> `GET /api/triggers` -> `EventBus` -> sink.
- **How it works:**
  - In-process ASGI `TestClient` calls to `http://testserver` are permitted only when the `httpx.Client` transport is not `httpx.HTTPTransport` (no real TCP/TLS/external HTTP), and `socket.socketpair` is wrapped with a narrow flag for `anyio`'s Windows asyncio event-loop self-pipe; all other `socket.socket.connect` and HTTP/SMTP calls raise `AssertionError`.
  - Verified failure proof (`data/test_outputs/hardening/step6_fail_proof.txt`) by temporarily adding `urllib.request.urlopen("https://example.invalid/hook")` inside `create_trigger`, which failed immediately with `AssertionError: Unexpected outbound urllib call: https://example.invalid/hook`, then removed it and verified passing (`step6_pass.txt`: `1 passed, 11 deselected in 9.46s`).
- **Why we did it this way:**
  - Arming spies only after `POST /api/triggers` left trigger creation and listing unguarded; arming them first closes that gap while keeping in-process ASGI test requests working without real sockets.
- **How I can check that it works:**
  - Run `pytest tests/test_milestone_f_g.py -k test_trigger_rules_never_execute_outbound_calls -v`.

### Entry 40 — Hardening, step 5: Prioritize chat retrieval by event type
- **Date and time:** 2026-11-28 12:04 IST
- **Milestone:** Hardening Batch — Step 5 (chat retrieval by event type)
- **What changed:**
  - Added `_detect_target_event_types()` and `_evenly_sample_items()` in `backend/app/api/routes_chat.py`, and updated `ask_video_chat()` to query `repo.query_events(..., event_type=et, limit=100)` for matching intent (`entered`, `left`, `count_changed`, `object_stationary`).
  - Prioritized matching event types (up to `25` evenly spaced items across the time window) before filling the remaining slots up to `35` with FTS/recent context, while keeping deterministic `parse_time_window()` intact.
  - Added `test_chat_retrieval_prioritizes_event_type_across_multiple_runs` in `backend/tests/test_milestone_f_g.py` (`11 passed, 1 deselected in 8.14s`), verifying 20 `"entered"` events across 3 runs mixed with 200 other events retrieve entered events from all 3 runs.
- **How it works:**
  - Previously (`routes_chat.py:408-501`), only `count_changed` had a dedicated `event_type` query (`limit=25`), while `entered`, `left`, and `object_stationary` relied on `fts_events` (`limit=30`) + `recent_events` (`limit=20`) and were crowded out by newer `count_changed`/other events when sliced to `all_items[:35]`. Now target event types are queried directly and evenly sampled across the window.
- **Why we did it this way:**
  - Bounded `35`-item context stays fast and within prompt limits while ensuring questions like `"when did someone enter the room?"` see entries across all recent runs rather than only the newest burst.
- **How I can check that it works:**
  - Run `pytest tests/test_milestone_f_g.py -k test_chat_retrieval_prioritizes_event_type_across_multiple_runs -v`.

### Entry 39 — Hardening, step 4: Cap chat LLM attempt timeout at `8 s`
- **Date and time:** 2026-11-28 12:01 IST
- **Milestone:** Hardening Batch — Step 4 (chat timeout)
- **What changed:**
  - Reduced both `asyncio.wait_for(vlm_worker.provider.answer_query(...), timeout=...)` timeouts in `ask_video_chat()` (`backend/app/api/routes_chat.py`) from `20.0` s to `8.0` s.
  - Added `test_chat_timeout_8s_returns_degraded_deterministic_answer` in `backend/tests/test_milestone_f_g.py` (`11 passed in 30.17s`), using a fake provider that sleeps `30 s` and verifying real wall-clock completion in `~17 s` (`8 s + 1 s + 8 s`) with `degraded=True`, `is_ai_generated=False`, and cited evidence.
- **How it works:**
  - If the first LLM call hangs past `8 s`, `ask_video_chat()` waits `1 s`, retries once with an `8 s` cap, and if that also times out, returns `build_deterministic_fallback(..., degraded=True)` instead of blocking up to `41 s`.
- **Why we did it this way:**
  - Bounding worst-case chat latency to `~17 s` keeps the Ask-the-Video UI responsive during Gemini outages while still allowing one fast retry.
- **How I can check that it works:**
  - Run `pytest tests/test_milestone_f_g.py -v` and verify `test_chat_timeout_8s_returns_degraded_deterministic_answer` passes.

### Entry 38 — Hardening, step 3: Add slow-read warning and `read_ms_p95` telemetry
- **Date and time:** 2026-11-28 11:59 IST
- **Milestone:** Hardening Batch — Step 3 (slow-read logging)
- **What changed:**
  - Added `last_read_ms: float | None = None` and `read_ms_p95: float | None = None` to `SourcePublic` in `backend/app/capture/base.py` and populated them in `SourceManager._to_public()` (`backend/app/capture/manager.py`).
  - Updated `CaptureWorker` (`backend/app/capture/worker.py`) to record the last 100 `cap.read()` durations in a `deque(maxlen=100)`, compute `read_ms_p95`, and emit a `WARNING` log (with source ID, duration in ms, and frame number) when a webcam `cap.read()` exceeds `500 ms`, throttled to at most once every `10 s` per source.
  - Added `test_slow_webcam_read_logs_throttled_warning_and_updates_p95` in `backend/tests/test_milestone_a.py` (`7 passed in 12.13s`).
- **How it works:**
  - Every `cap.read()` updates `last_read_ms` and appends to `_read_ms_window` under `_state_lock`, so `/api/sources` always exposes both the latest read latency and the 95th percentile of the last 100 reads without touching disk or slowing capture.
- **Why we did it this way:**
  - Throttling warnings to 1 per 10 seconds per source prevents log flooding if a camera stalls repeatedly, while `read_ms_p95` makes camera driver slowdowns visible directly in source status JSON.
- **How I can check that it works:**
  - Run `pytest tests/test_milestone_a.py -v` and check `GET /api/sources` for `last_read_ms` and `read_ms_p95`.

### Entry 37 — Hardening, step 2: Send unannotated raw frame to Gemini VLM
- **Date and time:** 2026-11-28 11:57 IST
- **Milestone:** Hardening Batch — Step 2 (clean frame for Gemini)
- **What changed:**
  - Added `raw_jpeg_bytes: bytes | None = None` to `AnnotatedFramePacket` in `backend/app/capture/base.py`.
  - Added `encode_raw_jpeg()` in `backend/app/perception/overlay.py` to resize (if over `max_stream_width`) and JPEG-encode the raw BGR frame without bounding boxes, track pills, or HUD text.
  - Updated `PerceptionPipeline._run_loop()` (`backend/app/perception/pipeline.py`) to populate `raw_jpeg_bytes` alongside overlay-rendered `jpeg_bytes`.
  - Updated `VLMWorker._describe_source_once()` (`backend/app/vlm/worker.py`) to pass `packet.raw_jpeg_bytes or packet.jpeg_bytes` to `self.provider.describe_scene(...)`.
  - Added `test_vlm_receives_clean_unannotated_frame` in `backend/tests/test_milestones_b_c.py` (`7 passed in 6.01s`).
- **How it works:**
  - The browser WebSocket/MJPEG stream continues receiving `packet.jpeg_bytes` with emerald bounding boxes, track pills, and HUD text, while Gemini receives `packet.raw_jpeg_bytes` (still passed through `prepare_vlm_jpeg` for resolution/quality capping).
  - Verified by saving 3 live JPEGs sent to Gemini (`vlm_clean_1..3.jpg`, `23578`, `23541`, `23537` bytes, clean) and 1 browser WebSocket frame (`browser_overlay.jpg`, `29112` bytes, with overlay).
- **Why we did it this way:**
  - Burned-in green boxes, track IDs, and HUD text distract the VLM and pollute scene descriptions with overlay artifacts.
- **How I can check that it works:**
  - Run `pytest tests/test_milestones_b_c.py -v` and inspect `data/test_outputs/hardening/vlm_clean_1.jpg` vs `browser_overlay.jpg`.

### Entry 36 — Hardening, step 1: Count only real capture overwrites in `dropped_frames`
- **Date and time:** 2026-11-28 11:53 IST
- **Milestone:** Hardening Batch — Step 1 (`dropped_frames`)
- **What changed:**
  - Added `track_drops: bool = True` to `LatestSlot.__init__()` in `backend/app/capture/base.py` so slots that do not represent a real loss when no consumer is attached can opt out of incrementing `dropped_count`.
  - Updated `PerceptionPipeline` (`backend/app/perception/pipeline.py`) to initialize `self.annotated_slot = LatestSlot(track_drops=False)`.
  - Added `test_no_browser_consumer_does_not_inflate_dropped_frames` in `backend/tests/test_milestone_a.py` (`6 passed in 24.88s`).
- **How it works:**
  - `CaptureWorker`'s `raw_slot` keeps `track_drops=True`, so any captured frame overwritten before `PerceptionPipeline` reads it is still counted as a real drop.
  - `PerceptionPipeline`'s `annotated_slot` has `track_drops=False`, so running with zero browser WebSocket/MJPEG viewers no longer counts every processed frame as dropped.
  - Verified on a 30-second live run of `data/sample_videos/test.mp4` with no browser open (`data/test_outputs/hardening/step1_evidence.txt`): `dropped_frames` went from `22` (at `t=2s` during YOLO warmup) to `41` (at `t=32s`), i.e., `19` drops over 30 seconds (`~360` frames at `11.93` capture FPS).
- **Why we did it this way:**
  - Leaving `annotated_slot` drop-counting enabled made `dropped_frames` climb linearly with total frames whenever no browser was watching, hiding real capture/pipeline backpressure.
- **How I can check that it works:**
  - Run `pytest tests/test_milestone_a.py -v` and inspect `data/test_outputs/hardening/step1_evidence.txt`.

### Entry 35 — FPS diagnosis, steps 3–5: Analysis of FPS runs, `dropped_frames`, and VLM image bytes
- **Date and time:** 2026-11-28 11:47 IST
- **Milestone:** FPS Diagnosis — Steps 3–5 (Analysis & Code Audit, Diagnosis Only)
- **What changed:**
  - Documented the complete Step 3 comparative analysis (`step3_analysis.txt`) across Run A (`20.917` avg FPS, `collapse_sec=never`), Run B (`14.954` avg FPS, `collapse_sec=never`, `cap.read()` `p50=63.85ms`), and Run C (`14.792` avg FPS, `collapse_sec=never`, `cap.read()` `p50=63.86ms`).
  - Documented Step 4(a): `LatestSlot.put()` (`backend/app/capture/base.py:103-104`) increments `dropped_count += 1` whenever `_item is not None and not _consumed_by_primary`. `PerceptionPipeline` calls `annotated_slot.put()` (`pipeline.py:184`) and `VLMWorker` uses `peek_latest()` (`worker.py:85`) without `mark_consumed=True`, so when no live browser client consumes `annotated_slot.get_latest(..., mark_consumed=True)`, every processed frame increments `annotated_slot.dropped_count`, which `SourceManager._to_public()` (`manager.py:85-88`) sums into `dropped_frames`.
  - Documented Step 4(b): `PerceptionPipeline` (`pipeline.py:141-149`) passes `render_overlay_and_encode()` (`overlay.py:22-145`) bytes—with emerald bounding boxes (`overlay.py:67`), track ID pills (`overlay.py:84-107`), and HUD text (`overlay.py:109-127`) burned in—to `AnnotatedFramePacket.jpeg_bytes`, which `VLMWorker` passes to `GeminiVLMProvider.describe_scene()` (`gemini.py:88-93`) via `prepare_vlm_jpeg(..., max_side=768, quality=70)`. Saved 3 exact sent JPEGs to `data/test_outputs/fpsdiag/vlm_frame_1.jpg..3.jpg`.
- **How it works:**
  - Neither Run A, Run B, nor Run C reproduced the earlier `1.0 FPS` collapse from the previous 180 s webcam run (`05:53 UTC`, when `cap.read()` / capture FPS stayed at `1.0` after `t=120s`). In both Run B and Run C, `cap.read()` accounted for ~`63.85–63.86 ms` (`~99%` of the `64 ms` frame period) and the post-read loop added `<1 ms`, proving the earlier `1.0 FPS` drop was NOT caused by the Python post-read loop or VLM calls in steady state (though the exact trigger of the earlier `1.0 FPS` camera state—such as webcam auto-exposure in darker lighting or `CAP_DSHOW` driver state—was not reproduced in Runs A/B/C and remains an inference).
- **Why we did it this way:**
  - Separating proven trace measurements from inference avoids guessing and pinpoints both the `dropped_frames` over-counting bug and the burned-in overlay sent to Gemini for future fix work.
- **How I can check that it works:**
  - Inspect `data/test_outputs/fpsdiag/step3_analysis.txt`, `step2_cpu_and_step4_frames.txt`, and `vlm_frame_1.jpg..3.jpg`.

### Entry 34 — FPS diagnosis, step 2: Add `GODSEYE_CAPTURE_TRACE=1` and run 240s VLM-OFF (B) and VLM-ON (C) webcam traces
- **Date and time:** 2026-11-28 11:46 IST
- **Milestone:** FPS Diagnosis — Step 2 (App Capture Trace)
- **What changed:**
  - Added an env-var-guarded trace (`GODSEYE_CAPTURE_TRACE=1`, zero overhead when unset) in `backend/app/capture/worker.py` writing per-frame `frame_idx,t_rel_s,write_wall_ms,read_ms,dt_ms` to `data/test_outputs/fpsdiag/trace_<run>.csv`.
  - Executed two 240 s webcam runs on camera 0 (`640x480`) with per-second CPU% logging: Run B (`vlm_provider="claude"`, VLM OFF) and Run C (`vlm_provider="gemini"`, VLM ON).
- **How it works:**
  - Both Run B (`3,589` frames, `14.954` avg FPS) and Run C (`3,557` frames, `14.82` avg FPS) stayed steady at `14–16 FPS` for the entire 240 s with zero collapse (`collapse_sec=never`).
- **Why we did it this way:**
  - Tracing `cap.read()` duration and inter-frame intervals inside `CaptureWorker` under identical 240 s VLM-OFF and VLM-ON runs isolates whether `cap.read()` or the downstream loop stalls.
- **How I can check that it works:**
  - Inspect `data/test_outputs/fpsdiag/trace_B.csv`, `trace_C.csv`, `cpu_B_worker.txt`, and `cpu_C.txt`.

### Entry 33 — FPS diagnosis, step 1: 240-second standalone camera baseline
- **Date and time:** 2026-11-28 11:36 IST
- **Milestone:** FPS Diagnosis — Step 1 (Standalone Camera Measurement)
- **What changed:**
  - Inspected `backend/app/capture/worker.py` (`_open_capture`, lines `101–113`: `cv2.VideoCapture(index, cv2.CAP_DSHOW)` on Windows and `cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)`), ran a standalone 240 s OpenCV read loop with no YOLO and no VLM, and logged per-second FPS, 10 s `cap.read()` p50/p95/max latencies, camera properties, power plan/battery state, and `nvidia-smi` clocks/throttle reasons to `data/test_outputs/fpsdiag/step1_standalone.txt`.
- **How it works:**
  - Over 240 s standalone, camera 0 (`640x480`, `FOURCC='YUY2'`, `EXPOSURE=-6.0`) delivered `5,020` frames (`20.917` avg FPS), staying at `15–31 FPS` (`p50=32–64 ms`) with zero collapse below 5 FPS.
- **Why we did it this way:**
  - Measuring the raw `CAP_DSHOW` camera loop outside GodsEyE rules out hardware/USB/driver thermal or auto-exposure throttling before tracing the full app pipeline in Step 2.
- **How I can check that it works:**
  - Inspect `data/test_outputs/fpsdiag/step1_standalone.txt`.

### Entry 32 — Webcam test: record 180-second live webcam measurement results
- **Date and time:** 2026-11-28 11:26 IST
- **Milestone:** Webcam Measurement Run (Measurement Only, Zero Code Changes)
- **What changed:**
  - Added Entry 32 to `decision.md` recording the live webcam probe, 180-second timed run metrics, GPU telemetry, and event/description schedule audit. No application code was modified.
- **How it works:**
  - Probed indices `0..3` with OpenCV (`CAP_DSHOW` and default backend); index `0` opened at `640x480` (`frame_read=True`).
  - Registered `Webcam 0` (`kind="webcam"`, `uri="0"`) via `POST /api/sources`, confirmed `/api/health` (`vlm_status="healthy"`, `gemini-3.5-flash-lite`, `cuda:0` GTX 1650), ran a 10 s warmup + 180 s timed test (`EMPTY` / `WALKING` / `SITTING_STILL` / `EMPTY`), and queried `data/godseye.db` read-only.
  - Measured across 36 5-second samples: `avg_capture_fps=6.9575`, `lowest_5s_capture_fps=1`, `avg_detection_fps=6.7933`, `lowest_5s_detection_fps=1`, `total_dropped_frames_during_180s=1163` (`624` -> `1787`), GPU `296 MiB / 33%` at `t=60s` and `247 MiB / 9%` at `t=120s`, `8` events and `48` scene descriptions (`7` person-count mismatches where `det_person=0` while the VLM summary described a person).
- **Why we did it this way:**
  - Running a controlled, measurement-only 180 s webcam benchmark with raw file logs under `data/test_outputs/webcam/` documents real hardware camera behavior and detector-vs-VLM alignment without altering production code.
- **How I can check that it works:**
  - Inspect the raw logs under `data/test_outputs/webcam/` (`step1_camera_probe.txt`, `step2_source_and_health.txt`, `step3_metrics_5s.txt`, `step3_summary.txt`, `step3_nvidia_smi.txt`, `step4_db_query.txt`).

### Entry 31 — Batch 3 cleanup, step 5: Timestamp VLM scene descriptions at frame capture time
- **Date and time:** 2026-11-28 10:42 IST
- **Milestone:** Batch 3 cleanup — Step 5 (Description Timestamp Alignment)
- **What changed:**
  - Updated `VLMWorker._describe_source_once()` in `backend/app/vlm/worker.py` so `DescriptionRecord.timestamp_ms` and `timestamp_utc` use `packet.captured_wall_time_ms` (frame capture time) instead of calling `int(time.time() * 1000)` after `await self.provider.describe_scene(...)` (response arrival time).
  - Kept `DescriptionRecord.latency_ms` (`result.latency_ms`) as the separate response-latency field already present in the `descriptions` table.
  - Added `test_vlm_description_uses_frame_capture_timestamp_despite_latency` in `backend/tests/test_milestones_b_c.py`.
- **How it works:**
  - Previously, descriptions took ~1.6–2.6 s to arrive from Gemini and were stamped upon response arrival (`timestamp_ms` drifted ~2 s behind the inspected video frame). Now `captured_wall_time_ms` flows cleanly from `AnnotatedFramePacket` into `timestamp_ms`/`timestamp_utc`, while `latency_ms` still measures API turnaround.
- **Why we did it this way:**
  - Aligning `scene_description` timestamps with the actual moment the video frame was captured makes timeline sorting and "Ask the Video" temporal retrieval consistent with detection `events` timestamps without breaking latency telemetry.
- **How I can check that it works:**
  - Run `pytest -v` in `backend/` and inspect `descriptions` in `data/godseye.db` during a live run (`timestamp_ms` matches frame capture time while `latency_ms` records VLM response duration).

### Entry 30 — Batch 3 cleanup, step 4: Verify README sample-video setup commands in a clean folder
- **Date and time:** 2026-11-28 10:40 IST
- **Milestone:** Batch 3 cleanup — Step 4 (`README.md` Sample Video Verification)
- **What changed:**
  - Ran the exact four commands from `README.md` Section 5 (`New-Item`, `Invoke-WebRequest`, `ffmpeg`, `Remove-Item`) verbatim inside a fresh `e:\readme_video_test` folder, verified the output file with `ffprobe`, and removed `e:\readme_video_test` afterward.
- **How it works:**
  - All four commands succeeded on the first run with zero edits needed to `README.md`, producing `width=768`, `height=432`, `r_frame_rate=12/1`, and `duration=30.000000` (`360` frames, `803 KiB`).
- **Why we did it this way:**
  - Running the documented PowerShell commands verbatim outside the main repo confirmed a fresh clone can reproduce `data/sample_videos/test.mp4` without errors or missing dependencies.
- **How I can check that it works:**
  - Execute the four PowerShell commands under `### 5. Prepare Runtime data/ & Sample Test Video` in `README.md` in any empty directory and check `ffprobe`.

### Entry 29 — Batch 3 cleanup, step 3: Strip raw evidence label tokens and fix non-AI no-evidence flags
- **Date and time:** 2026-11-28 10:39 IST
- **Milestone:** Batch 3 cleanup — Step 3 (Answer Prose & Non-AI Flag Cleanup)
- **What changed:**
  - Updated `enforce_grounding()` in `backend/app/api/routes_chat.py` with `_BRACKET_LABEL_GROUP_RE` so bracketed label tokens (`[E1]`, `[E28, E29, E30]`, etc.) are resolved to real database citations when needed and stripped cleanly from the returned `answer` prose (including tidying leftover spaces before punctuation).
  - Updated the `NO_EVIDENCE_MESSAGE` short-circuit in `ask_video_chat()` (`routes_chat.py`) to set `is_ai_generated=False` with a non-AI disclaimer, and updated `frontend/src/pages/EventsSearchPage.tsx` to show `No Matching Evidence · Non-AI` when no citations exist and `is_ai_generated` is false.
  - Added `test_chat_strips_grouped_label_tokens_keeps_citations` and updated `test_chat_labels_map_to_real_event_ids` and `test_chat_no_evidence_returns_exact_message_without_llm_call` in `backend/tests/test_milestone_f_g.py`.
- **How it works:**
  - Users see clean natural-language prose free of internal `[E1]` / `[E28, E29, E30]` prompt tokens while clickable verified citation cards remain populated underneath (`7` chips verified live against SQLite `events` and captured in `data/test_outputs/chat_after_cleanup.png`).
  - Short-circuited no-evidence replies are accurately flagged `is_ai_generated: false` end-to-end because the VLM is never invoked.
- **Why we did it this way:**
  - Resolving labels before stripping keeps grounding strict while giving users readable answers and accurate AI-provenance badges.
- **How I can check that it works:**
  - Run `pytest -v` in `backend/` (`24 passed`), `npm run build` in `frontend/`, or ask `"when did someone enter the room?"` on `/events`.

### Entry 28 — Batch 3 cleanup, step 2: Return degraded deterministic chat fallback on LLM errors/timeouts
- **Date and time:** 2026-11-28 10:35 IST
- **Milestone:** Batch 3 cleanup — Step 2 (Ask-the-Video Resilience on LLM Failure)
- **What changed:**
  - Added `degraded: bool = False` to `ChatAskResponse` in `backend/app/vlm/base.py` and `frontend/src/types/api.ts`.
  - Updated `build_deterministic_fallback()` and `ask_video_chat()` in `backend/app/api/routes_chat.py` so when evidence exists and `vlm_worker.provider.answer_query()` raises an error (such as `google.genai.errors.ServerError`) or exceeds a 20 s timeout, it waits 1.0 s (`await asyncio.sleep(1.0)`), retries once, and on second failure returns HTTP `200` with the deterministic event summary, non-empty `citations`, `is_ai_generated: false`, and `degraded: true`.
  - Updated `frontend/src/pages/EventsSearchPage.tsx` to display `"Generated from recorded events (AI unavailable)"` when `chatResult.degraded` is true.
  - Replaced the old 503 expectation with `test_chat_llm_failure_with_evidence_returns_deterministic_answer` in `backend/tests/test_milestone_f_g.py`.
- **How it works:**
  - Queries with zero matching evidence still return `NO_EVIDENCE_MESSAGE` before touching the LLM. When matching events exist and Gemini transiently returns `503` or times out twice, users still get an accurate deterministic breakdown citing the matched database events instead of an error screen.
- **Why we did it this way:**
  - A single 1 s retry recovers from transient Gemini demand spikes without long UI stalls, and degrading gracefully to the deterministic event builder preserves citation accuracy and availability.
- **How I can check that it works:**
  - Run `pytest -v` in `backend/` (`23 passed`) and `npx tsc --noEmit; npm run build` in `frontend/`.

### Entry 27 — Batch 3 cleanup, step 1: Split chat grounding tests into focused test functions
- **Date and time:** 2026-11-28 10:32 IST
- **Milestone:** Batch 3 cleanup — Step 1 (Split Chat Test)
- **What changed:**
  - Refactored `backend/tests/test_milestone_f_g.py` by extracting `_run_chat_test()` and splitting `test_chat_grounding_and_no_evidence_and_failures` into five focused tests: `test_chat_grounding_mixed_ids_and_unhealthy_provider`, `test_chat_labels_map_to_real_event_ids`, `test_chat_truncated_uuid_triggers_retry_and_deterministic_fallback`, `test_chat_unmapped_label_is_dropped_valid_kept`, and `test_chat_no_evidence_returns_exact_message_without_llm_call`.
- **How it works:**
  - Each test seeds an isolated temporary SQLite database via `_seed_sample_db`, runs only its specific scenario while preserving every existing assertion, and collects/passes cleanly (`22 passed` across `backend/tests`).
- **Why we did it this way:**
  - Isolating each grounding and fallback behavior into its own named pytest function makes failures immediately pinpointable in CI and prepares cleanly for Step 2's provider-failure test.
- **How I can check that it works:**
  - Run `.venv\Scripts\python.exe -m pytest --collect-only -q` and `.venv\Scripts\python.exe -m pytest -q` in `backend/`.

### Entry 26 — Batch 3 fix, step 5: `.gitignore` rules audit
- **Date and time:** 2026-11-28 10:04 IST
- **Milestone:** Batch 3 fix — Step 5 (`.gitignore` Check)
- **What changed:**
  - Verified `git show 739fec3 -- .gitignore` and the current `.gitignore` contents. Confirmed no rules were lost other than removing the ineffective Windows-backslash `backend\.env` line and replacing the partial `data/...` rules with `data/`.
- **How it works:**
  - Confirmed all five required rules (`backend/.env`, `*.pt`, `*.onnx`, `*.log`, `data/`) remain intact in `.gitignore`.
- **Why we did it this way:**
  - Recording the audit completes the Step 1–5 commit trail cleanly with zero changes required to `.gitignore`.
- **How I can check that it works:**
  - Run `git show 739fec3 -- .gitignore` and inspect `.gitignore`.

### Entry 25 — Batch 3 fix, step 4: Model quality comparison (`gemini-3.5-flash-lite` vs `gemini-3.8-flash`)
- **Date and time:** 2026-11-28 10:03 IST
- **Milestone:** Batch 3 fix — Step 4 (Report Only, No Code Change)
- **What changed:**
  - Compared `gemini-3.5-flash-lite` and `gemini-3.8-flash` on 5 frames from `data/sample_videos/test.mp4` (`[50, 200, 240, 350, 355]`, true people counts `1, 2, 2, 3, 3` visually verified) using identical compressed frames (`<=768 px` Q70) and identical `build_scene_prompt()` text.
- **How it works:**
  - `gemini-3.5-flash-lite` succeeded on `5/5` frames (`1,452–2,163 ms`, avg `1,780.8 ms`) and reported the exact true people count on all `5/5` frames.
  - `gemini-3.8-flash` failed with `503 UNAVAILABLE` (high demand) on `4/5` frames (`50, 200, 350, 355`) and succeeded only on frame `240` at `53,812 ms`, returning a truncated sentence (`"Two people are visible near"`) after hidden thinking tokens exhausted `max_output_tokens=120`.
- **Why we did it this way:**
  - Evaluating both models under identical inputs and latency caps confirms `gemini-3.5-flash-lite` remains the right default model in `backend/.env` and `gemini.py`.
- **How I can check that it works:**
  - `gemini-3.5-flash-lite` remains active in `backend/.env` with no application code changes.

### Entry 24 — Batch 3 fix, step 3: Fresh-clone verification, README fixes, and trigger test isolation fix
- **Date and time:** 2026-11-28 10:01 IST
- **Milestone:** Batch 3 fix — Step 3 (Fresh-Clone Verification)
- **What changed:**
  - Executed a full fresh clone at `e:\fresh_clone_test\GodsEye` following `README.md` (`python -m venv`, PyTorch `cu124`, `pip install -r requirements.txt`, `.env` copy, `npm install`, `uvicorn`, Vite dev server, `yolo11n.pt` auto-download, 40 s stream producing `26` events and `13` Gemini descriptions).
  - Fixed `test_trigger_rules_never_execute_outbound_calls` in `backend/tests/test_milestone_f_g.py`: in a fresh venv without `httpx2`, `starlette.testclient.TestClient` inherits from `httpx.Client`, so arming the `httpx.Client.request` spy *before* calling `client.post("/api/triggers")` intercepted `TestClient` itself (`1 failed, 17 passed`). Moving the spy setup *after* `TestClient` creation (plus guarding `httpx2` when present) keeps the zero-outbound guarantee strict during event dispatch on both environments.
  - Updated `README.md` to document Python `3.12+` (matching `backend/pyproject.toml`), `winget install Gyan.FFmpeg`, required free ports (`8000`, `5173`), Vite `/api` and `/ws` proxying, `backend\.env` vs root `.env.example`, automatic `yolo11n.pt` first-run download, `opencv-python` vs `opencv-python-headless` cleanup option, exact `/api/health` fields, and PowerShell/`ffmpeg` commands to create `data\sample_videos\test.mp4` (removing the misleading "bundled test stream" claim since `data/` is gitignored).
- **How it works:**
  - Pulling these fixes into `e:\fresh_clone_test\GodsEye` and re-running the clone's own `pytest -v` suite verifies all 18 tests pass in a clean install.
- **Why we did it this way:**
  - Testing literally from a clean clone exposed both a real environment-dependent test harness bug (`httpx` vs `httpx2`) and every setup detail missing from `README.md`.
- **How I can check that it works:**
  - Run `git pull` and `.\.venv\Scripts\python.exe -m pytest -v` inside `e:\fresh_clone_test\GodsEye\backend` (`18 passed`), then delete `e:\fresh_clone_test`.

### Entry 23 — Batch 3 fix, step 2: Steady-state 60s FPS benchmarks across VLM and chat load
- **Date and time:** 2026-11-28 09:51 IST
- **Milestone:** Batch 3 fix — Step 2 (FPS Measurement Only)
- **What changed:**
  - Measured three 60-second steady-state runs (65 s total minus initial 5 s warmup) on looped `data/sample_videos/test.mp4` (`12.0 fps`) without modifying capture, detector, or event code:
    - **(A) VLM enabled (`gemini-3.5-flash-lite`):** `59.86 s`, `719` captured frames (`frame_id` 61 -> 780), **`12.01` avg capture FPS** (`11.91` WS FPS), lowest 5 s window `11.43 FPS` (`55-60s`).
    - **(B) VLM disabled (`PATCH /api/settings` to `vlm_provider="claude"` with blank `ANTHROPIC_API_KEY`, so `health.status="unhealthy"` short-circuits `VLMWorker._describe_source_once`):** `59.891 s`, `720` captured frames (`frame_id` 61 -> 781), **`12.02` avg capture FPS** (`11.55` WS FPS), lowest 5 s window `11.8 FPS` (`5-10s`).
    - **(C) VLM enabled + `POST /api/chat/ask` every 5 s (10 concurrent chat queries):** `59.813 s`, `719` captured frames (`frame_id` 61 -> 780), **`12.02` avg capture FPS** (`11.84` WS FPS), lowest 5 s window `11.71 FPS` (`50-55s`).
  - Investigated the earlier `8.69 FPS` (`343` frames in `39.5 s`) artifact: task logs confirm `task-1275` (`Select-Object -First 30`) exited with code `1` at `12:22:12` immediately before `task-1285` logged `WS error: no close frame received or sent` and `httpx.ConnectError`.
- **How it works:**
  - `CaptureWorker._frame_counter` (exposed as `header["frame_id"]` over WebSocket and `/api/sources`) tracks every captured frame independently of `VLMWorker` and HTTP chat requests; restoring `vlm_provider="gemini"` after Run B left configuration unchanged.
- **Why we did it this way:**
  - Discarding the first 5 s warmup isolates steady-state capture/detection performance from first-frame YOLO/CUDA kernel initialization and compares cleanly against Entry 7's `12.28 FPS` baseline.
- **How I can check that it works:**
  - All three runs averaged `12.01–12.02 FPS` with zero 5-second windows below `11.43 FPS`.

### Entry 22 — Batch 3 fix, step 1: Short evidence labels (`E1..En`), strict retry, and deterministic chat fallback
- **Date and time:** 2026-11-28 09:45 IST
- **Milestone:** Batch 3 fix — Step 1 (Ask-the-Video Citation Grounding)
- **What changed:**
  - Updated `build_qa_prompt()` and `ChatAskResponse` in `backend/app/vlm/base.py`, plus `answer_query()` in `backend/app/vlm/providers/gemini.py`, `claude.py`, and `qwen_local.py` (added `strict_retry` support and raised `max_output_tokens` from `260` to `512`).
  - Updated `backend/app/api/routes_chat.py` (`enforce_grounding`, `build_deterministic_fallback`, `_has_relevant_evidence`, and `ask_video_chat`).
  - Updated `frontend/src/types/api.ts` (`ChatAskResponse.is_ai_generated: boolean`) and `frontend/src/pages/EventsSearchPage.tsx` (`data-testid="chat-citation-chip"` and non-AI badge for deterministic fallback answers).
  - Updated and expanded `backend/tests/test_milestone_f_g.py` to test label mapping (`E1..En` -> real UUIDs), truncated-UUID retry + deterministic fallback, unmapped-label dropping (`[E999]`), and whole-word entity matching (`"when did a red car arrive?"` skips LLM).
- **How it works:**
  - Live reproduction confirmed two failures in the prior implementation: (1) asking `"when did someone enter the room?"` exceeded `max_output_tokens=260` while echoing long 36-char UUIDs, truncating the JSON mid-UUID so `enforce_grounding()` produced `citations: []`; (2) `_item_matches_terms()` used substring matching, so `"red"` matched inside `"entered"` on `"when did a red car arrive?"`.
  - `build_label_map()` assigns compact sequential labels (`E1`, `E2`, ...) to the retrieved items before building the LLM prompt, removing UUIDs from the prompt entirely. `enforce_grounding()` maps valid `[E1]` / `E1` citations back to real UUIDs and silently drops any label outside the map.
  - If retrieved evidence exists for the question and valid citations remain `0` after the initial LLM call, `ask_video_chat()` retries once with a stricter instruction; if still `0`, `build_deterministic_fallback()` constructs a non-AI summary (`is_ai_generated: false`) containing count, classes, track IDs, and timestamps alongside verified citations so questions with retrieved evidence never return `citations: []`.
  - `_has_relevant_evidence()` uses regex word-boundary matching and distinguishes action verbs (`arrive`, `enter`) from entity nouns (`red`, `car`), ensuring absent entities return `"No matching evidence found in the recorded events"` with zero LLM calls.
- **Why we did it this way:**
  - Short labels save prompt/output tokens and eliminate mid-UUID JSON truncation, while a 1-shot retry plus deterministic fallback guarantees citation completeness even when an external LLM misformats its response.
- **What we tried or rejected, and why:**
  - *Only raising `max_output_tokens` while keeping 36-char UUIDs in the prompt:* Rejected because LLMs can still mistype or truncate UUIDs, and short `E1..En` labels make prompt grounding simpler and cheaper.
- **How I can check that it works:**
  - Run `e:\GodsEye\backend\.venv\Scripts\python.exe -m pytest -v` (`18 passed`), inspect `POST /api/chat/ask` for `"when did someone enter the room?"` and `"when did a red car arrive?"`, and inspect `data/test_outputs/chat_citations.png`.

### Entry 21 — Step 5: `.gitignore` fixed to ignore `data/`; Batch 3 live evidence run
- **Date and time:** 2026-11-27 12:24 IST
- **Milestone:** Step 5 — `.gitignore` cleanup and Batch 3 evidence collection
- **What changed:**
  - Removed the ineffective last line `backend\.env` (Windows backslash form has no effect on Git's forward-slash pattern matching) and all per-subdirectory `data/...` exemption lines from `.gitignore`.
  - Added one clean `data/` line at the end, which causes Git to ignore the entire runtime data directory (thumbnails, `.ultralytics` cache, `.pw-browsers`, test outputs, SQLite database files, and sample video files) in a single rule, consistent with the intent since Entry 11.
- **How it works:**
  - The old `.gitignore` had partial coverage: `data/*.db*`, `data/thumbnails/`, `data/clips/`, `data/.ultralytics/`, `data/.pw-browsers/`, `data/test_outputs/`, and `data/sample_videos/*.mp4`. Adding `data/` replaces all of those with one rule and also silences the `data/` untracked-files warning in `git status`.
  - `git ls-files | Select-String "\.env$|\.db$|^data/"` returned no output, confirming no tracked secrets or data files remain in the index.
- **Why we did it this way:**
  - The old backslash entry `backend\.env` did nothing (Git reads forward-slash paths on Windows); the per-path `data/...` lines left `data/fresh_clone_test/`, `data/scratch/`, and future subdirectories unprotected. A single `data/` line is correct, minimal, and future-proof.
- **What we tried or rejected, and why:**
  - *Keeping the per-path `data/...` exemptions and adding more:* Rejected because it requires updating `.gitignore` every time a new subdirectory is added under `data/`.
- **How I can check that it works:**
  - Run `git status` and confirm `data/` is no longer shown as untracked. Run `git ls-files | Select-String "\.env$|\.db$|^data/"` and confirm it returns nothing.

### Entry 1 — The approved plan
- **Date and time:** 2026-11-27 09:05 IST
- **Milestone:** Planning (Pre-implementation)
- **What changed:**
  - Approved architecture, folder layout, tech stack, and milestone roadmap (no application files written in the planning step).
- **How it works:**
  - The project is split into two main folders inside `e:\GodsEye`: `backend/` (Python + FastAPI) and `frontend/` (React + Vite + TypeScript + Tailwind CSS), plus `data/` for local runtime files (SQLite database, thumbnails, sample videos) and `.env` for secret API keys.
  - **Tech stack choices (one-line reason each):**
    - *FastAPI + Uvicorn:* Native async HTTP and WebSocket support with automatic API typing.
    - *OpenCV in dedicated threads (`LatestSlot`):* Captures webcam/RTSP/files with zero frame queuing and automatic RTSP reconnects.
    - *Ultralytics YOLO (`yolo11n`) + ByteTrack:* Real-time detection and session-scoped tracking that fits in 4 GB VRAM and falls back to CPU.
    - *SQLite (WAL mode) + FTS5:* Zero-setup local database with built-in full-text search.
    - *WebSocket binary frames + MJPEG fallback:* Low-latency frame + metadata streaming without browser MJPEG connection limits.
    - *Swappable `VLMProvider` (Gemini default, Claude & Qwen2.5-VL adapters):* Decouples AI scene descriptions from the live video path behind one config-driven interface.
    - *Vite + React + TypeScript + Tailwind CSS:* Fast local single-page app without Next.js SSR overhead.
  - **Seven milestones built in three batches:**
    - *Batch 1:* `(a)` Capture + detection overlay in the browser, `(b)` Event engine + SQLite log, `(c)` Non-blocking VLM scene descriptions.
    - *Batch 2:* `(d)` Full 6-page UI (matching Arch-Nemesis layout with green design tokens), `(e)` Common detection module system + 3 example modules (`person_counter`, `loitering`, `zone_intrusion`).
    - *Batch 3:* `(f)` "Ask the video" retrieval-grounded chat, `(g)` Polish, full test suite, and `README.md`.
- **Why we did it this way:**
  - Separating capture, perception, storage, and VLM inference ensures slow AI calls never stall live video, and building in three batches lets us test each layer before adding UI complexity.
- **What we tried or rejected, and why:**
  - *Next.js:* Rejected because a local real-time control-room dashboard does not need server-side rendering, and Vite gives a simpler, faster dev loop.
  - *PostgreSQL / external search engine:* Rejected to avoid requiring users to install and run separate database services.
  - *Frame queues between threads:* Rejected because any slow consumer would cause growing video delay instead of staying real-time.
- **How I can check that it works:**
  - Each milestone in the roadmap has its own concrete acceptance test (from live browser overlays and 500 ms slow-consumer frame-drop checks in `(a)` through `pytest` and `npm run build` in `(g)`).

### Entry 2 — The privacy decisions
- **Date and time:** 2026-11-27 09:05 IST
- **Milestone:** Planning (Privacy & Safety Rules)
- **What changed:**
  - Locked in non-negotiable privacy and safety rules across backend perception, VLM prompts, database schema, and the future Triggers layer.
- **How it works:**
  - **No face recognition or identity tracking:** YOLO only predicts standard COCO object classes (`person`, `backpack`, `car`, etc.). ByteTrack assigns temporary integer IDs (`#1`, `#2`) that exist only for the current stream session and reset when a stream stops or restarts. No face embeddings, biometric tables, or cross-session person profiles are ever created.
  - **AI uncertainty labeling:** Every VLM scene description and "Ask the video" chat answer carries `is_ai_generated: true` and a visible disclaimer stating that AI descriptions may be wrong.
  - **Auditability & safe Triggers stub:** Every logged event stores an exact UTC timestamp and numeric confidence score. The Triggers layer is designed only as a data model, an empty "Coming Soon" page, and a dry-run `EventBus` subscriber—it never sends real webhooks, emails, or emergency-service calls.
- **Why we did it this way:**
  - Keeps GodsEyE safe for local monitoring without turning it into a biometric surveillance tool or risking false-positive automated emergency alerts.
- **What we tried or rejected, and why:**
  - *ReID / face-embedding trackers:* Rejected explicitly to avoid storing or matching human biometric identities.
  - *Live outbound trigger actions:* Rejected for now so no unverified event can trigger external side effects.
- **How I can check that it works:**
  - Inspect `backend/app/perception/detector.py` (uses only COCO classes and per-source `BYTETracker`), verify no face-recognition models exist in `requirements.txt`, and confirm later in Milestone `(b)/(d)` that `Triggers` only logs dry-run matches.

### Entry 3 — Setup: system tools, GPU verification, packages, and skills
- **Date and time:** 2026-11-27 09:36 IST
- **Milestone:** Setup
- **What changed:**
  - Verified existing system tools (`Python 3.12.1`, `Node.js v22.23.2`, `npm 10.9.8`, `git 2.46.1.windows.1`) and GPU (`NVIDIA GeForce GTX 1650`, Driver `610.91`, CUDA `13.3`).
  - Installed `Gyan.FFmpeg` (`9.1`) via `winget`.
  - Created `backend/.venv` and installed PyTorch CUDA (`torch 2.6.0+cu124`, `torchvision 0.21.0+cu124`) plus backend dependencies (`fastapi 0.165.0`, `uvicorn 0.54.0`, `pydantic 2.14.4`, `pydantic-settings 2.16.3`, `opencv-python-headless 4.14.0.94`, `opencv-python 5.1.0.95`, `ultralytics 8.4.220`, `lap 0.5.14`, `numpy 2.5.4`, `httpx 0.29.0`, `pytest 8.4.2`).
  - Installed frontend dependencies in `frontend/node_modules` (`react 19.3.1`, `react-dom 19.3.1`, `vite 6.4.6`, `typescript 5.9.3`, `tailwindcss 4.3.5`, `@tailwindcss/vite 4.3.5`, `@vitejs/plugin-react 4.7.0`, `@types/react 19.3.3`, `@types/react-dom 19.3.0`).
  - Searched the Antigravity Marketplace for relevant skills/plugins and recorded available built-in tools (`browser` subagent, `research` subagent, `generative_ui`) plus optional marketplace plugins (`Chrome DevTools` and `Gemini API`) for user-approved installation from cards.
  - Created `e:\GodsEye\decision.md`.
- **How it works:**
  - `backend/.venv` isolates all Python AI/server libraries so they never conflict with global Python packages. PyTorch `cu124` connects directly to the GTX 1650 GPU for fast YOLO inference.
  - `frontend/node_modules` holds the React + Vite + Tailwind toolchain used to compile and serve the browser UI.
  - `FFmpeg` provides system-level video codec/inspection support alongside OpenCV.
  - Antigravity's built-in `browser` subagent drives Chrome via DevTools for UI testing, while marketplace plugins like `Chrome DevTools` and `Gemini API` can be added with one click from their marketplace cards if desired.
- **Why we did it this way:**
  - Using `python -m venv` inside `backend/.venv` and `npm` inside `frontend/` keeps everything self-contained inside `e:\GodsEye`, and installing CUDA `cu124` PyTorch avoids slow CPU-only inference.
- **What we tried or rejected, and why:**
  - *`pnpm`:* Not installed on this machine, so we used `npm 10.9.8` which is already present.
  - *Installing marketplace plugins directly via CLI:* Antigravity marketplace plugins are added by the user via marketplace cards rather than auto-installed by the agent, so we surfaced the matching cards instead.
- **How I can check that it works:**
  - Run `nvidia-smi`, `ffmpeg -version`, `e:\GodsEye\backend\.venv\Scripts\python.exe -c "import torch; print(torch.cuda.is_available())"`, and `npm --prefix e:\GodsEye\frontend list --depth=0` to verify every tool and package is present.

### Entry 4 — Milestone (a): Capture, YOLO + ByteTrack detection, and live browser streaming
- **Date and time:** 2026-11-27 09:28 IST
- **Milestone:** Milestone (a) — Capture + Detection Overlay
- **What changed:**
  - Created `.gitignore`, `.env.example`, `backend/pyproject.toml`, `backend/requirements.txt`.
  - Created backend code: `backend/app/config.py`, `backend/app/main.py`, `backend/app/capture/base.py`, `backend/app/capture/worker.py`, `backend/app/capture/manager.py`, `backend/app/perception/detector.py`, `backend/app/perception/overlay.py`, `backend/app/perception/pipeline.py`, `backend/app/api/routes_health.py`, `backend/app/api/routes_sources.py`, `backend/app/api/routes_streams.py`, and `backend/tests/test_milestone_a.py`.
  - Created minimal neutral frontend: `frontend/package.json`, `frontend/tsconfig.json`, `frontend/vite.config.ts`, `frontend/index.html`, `frontend/src/index.css`, `frontend/src/types/api.ts`, `frontend/src/api/client.ts`, `frontend/src/components/monitor/LiveVideoViewer.tsx`, `frontend/src/pages/LiveMonitorPage.tsx`, `frontend/src/App.tsx`, `frontend/src/main.tsx`.
- **How it works:**
  - Every video source gets a `CaptureWorker` running on its own background thread. It reads frames from a webcam, RTSP camera, or video file (paced to the file's real FPS with optional looping) and writes into a 1-slot `LatestSlot` container. If a new frame arrives before the old one is processed, the old frame is overwritten and counted as dropped.
  - A `PerceptionPipeline` thread reads the newest frame from `LatestSlot`, runs YOLO (`yolo11n.pt`) every `frame_skip` frames, updates that source's ByteTrack tracker to keep persistent session-only integer track IDs, draws bounding boxes + IDs + FPS HUD onto a copy of the frame (`overlay.py`), encodes it to JPEG, and writes it into a second 1-slot `LatestSlot`.
  - FastAPI serves `/api/health`, source CRUD/control under `/api/sources`, live WebSocket binary frames at `/ws/sources/{source_id}/stream`, MJPEG fallback at `/api/sources/{source_id}/stream.mjpg`, and single snapshots at `/api/sources/{source_id}/snapshot`.
  - The React viewer decodes WebSocket binary frames (`[4-byte header length][JSON metadata][JPEG bytes]`) and renders them live, falling back to MJPEG automatically if the WebSocket fails twice.
- **Why we did it this way (including deviations from the plan):**
  - *Shared YOLO model + separate `BYTETracker` per source:* Instead of calling `model.track(persist=True)` directly on one shared YOLO object (which would mix tracker IDs across different cameras), we share one locked YOLO predictor in GPU memory and give each source its own `BYTETracker` instance. This prevents ID collisions without loading duplicate model weights into the 4 GB GPU.
  - *`quantize=16` instead of `half=True`:* Ultralytics `8.4.220` deprecated `half=True` on `predict()` and warned on every frame, so `detector.py` passes `quantize=16` on CUDA (FP16) and `quantize=32` on CPU (FP32).
  - *`YOLO_CONFIG_DIR` inside `data/.ultralytics`:* Ultralytics defaults to writing settings under Windows `AppData\Roaming`, which failed in restricted environments; pinning `YOLO_CONFIG_DIR` to `data/.ultralytics` keeps all config inside `e:\GodsEye`.
  - *WebSocket disconnect watcher task:* `routes_streams.py` runs a concurrent task listening to `websocket.receive()` alongside frame sending so client disconnects stop the stream loop immediately instead of hanging while waiting on `LatestSlot`.
- **What we tried or rejected, and why:**
  - *Single `model.track(persist=True)` across sources:* Rejected because tracker state would collide across multiple streams.
  - *Sending JSON and JPEG as two separate WebSocket messages:* Rejected because a frame and its metadata could get out of sync; packing `[headerLen][JSON][JPEG]` into one binary message keeps them atomic.
- **How I can check that it works:**
  - Start backend + frontend, open `http://127.0.0.1:5173`, add a source, and run `e:\GodsEye\backend\.venv\Scripts\python.exe -m pytest -v` inside `backend/`.

### Entry 5 — Step 0A & 0B: Environment file (`backend/.env`) and headless OpenCV cleanup
- **Date and time:** 2026-11-27 09:46 IST
- **Milestone:** Setup / Milestone (a) cleanup
- **What changed:**
  - Created `e:\GodsEye\backend\.env` with empty `GEMINI_API_KEY=` and `GEMINI_MODEL=`.
  - Updated `.gitignore` to list `backend/.env` explicitly alongside `.env`.
  - Updated `backend/app/config.py` so `Settings` loads `backend/.env` (`ENV_FILE_PATH`) and accepts unprefixed `GEMINI_API_KEY` and `GEMINI_MODEL` plus Milestone (b)/(c) config defaults.
  - Uninstalled `opencv-python`, forced a clean reinstall of `opencv-python-headless` (`5.1.0.95`), updated `backend/requirements.txt`, and re-ran all 5 Milestone (a) tests (`4 passed` sandboxed, `1 passed` WebSocket integration test).
- **How it works:**
  - `backend/app/config.py` points Pydantic `BaseSettings` directly at `backend/.env` and also provides `read_backend_env_values()` so secret API keys are read directly from `.env` without printing them to logs or committing them to Git.
  - Removing `opencv-python` (which ships GUI window dependencies) and keeping only `opencv-python-headless` avoids conflicting `cv2` DLL/package installations on servers.
- **Why we did it this way:**
  - Earlier `config.py` pointed to repo-root `.env` instead of `backend/.env`, and `ultralytics` had pulled in `opencv-python` on top of `opencv-python-headless`. Fixing both now prevents import conflicts and ensures Gemini keys in `backend/.env` are picked up cleanly.
- **What we tried or rejected, and why:**
  - *Leaving both `opencv-python` and `opencv-python-headless` installed:* Rejected because having two packages provide `cv2` causes unpredictable overwrites during upgrades.
- **How I can check that it works:**
  - Confirm `e:\GodsEye\backend\.env` exists and is ignored by `git status`, run `e:\GodsEye\backend\.venv\Scripts\python.exe -c "import cv2; print(cv2.__version__)"`, and run `pytest -v` in `backend/`.

### Entry 6 — Step 1: Real stock video (`data/sample_videos/test.mp4`)
- **Date and time:** 2026-11-27 09:48 IST
- **Milestone:** Step 1 (Media setup for Milestone A live tests)
- **What changed:**
  - Downloaded `people-detection.mp4` from `https://github.com/intel-iot-devkit/sample-videos/raw/master/people-detection.mp4` and transcoded it with `ffmpeg` to `e:\GodsEye\data\sample_videos\test.mp4`.
- **How it works:**
  - `test.mp4` is a fixed-camera clip of multiple people walking and crossing paths, re-encoded to standard H.264 (`libx264`, `yuv420p`, `+faststart`, `768×432`, `12 fps`, `30.0s` max, no audio) and verified with `ffprobe`.
  - License: **Creative Commons Attribution 4.0 International (CC-BY-4.0)** from `intel-iot-devkit/sample-videos`.
- **Why we did it this way:**
  - A fixed-camera clip with multiple crossing pedestrians lets us test ByteTrack track-ID persistence and entry/exit/stationary events on real footage rather than synthetic boxes.
- **What we tried or rejected, and why:**
  - *Using raw un-transcoded footage directly:* Rejected because stripping audio, capping to 30 seconds, and ensuring H.264 `yuv420p` with `+faststart` guarantees reliable seeking and looping in OpenCV.
- **How I can check that it works:**
  - Check `data/sample_videos/test.mp4` exists and run `ffprobe` on it.

### Entry 7 — Step 2: Live Milestone (a) browser & 30-second verification on `test.mp4`
- **Date and time:** 2026-11-27 09:57 IST
- **Milestone:** Milestone (a) live verification (Step 2)
- **What changed:**
  - Verified the live pipeline on `data/sample_videos/test.mp4` in Chromium and saved `data/test_outputs/milestone_a_browser.png`.
- **How it works:**
  - `test.mp4` (`12 fps`, `30.0s`) looped through `CaptureWorker` -> `PerceptionPipeline` (`yolo11n.pt` + ByteTrack on GTX 1650 FP16) -> WebSocket binary frames -> React `LiveVideoViewer`.
  - Over a 30.0-second live capture (`362` frames received), measured average capture FPS was `12.28` and average detection FPS was `12.41` (matching the 12 FPS video cadence), with `9` distinct track IDs (`[3, 4, 5, 6, 7, 8, 10, 13, 14]`) and `0` abrupt nearby ID switches detected.
- **Why we did it this way:**
  - Antigravity's `browser` subagent could not attach to host Chrome (`DevToolsActivePort` missing because remote debugging was not turned on in Chrome), so we verified the real React app inside headless Chromium via Playwright kept inside `e:\GodsEye\data\.pw-browsers`.
- **What we tried or rejected, and why:**
  - *Changing host Chrome flags outside `e:\GodsEye`:* Rejected to follow the rule against touching files or browser settings outside `e:\GodsEye`.
- **How I can check that it works:**
  - Open `data/test_outputs/milestone_a_browser.png` to inspect the bounding boxes, track IDs, and FPS HUD directly.

### Entry 8 — Milestone (b): Event engine, async EventBus, SQLite WAL + FTS5 log, and retention cleaner
- **Date and time:** 2026-11-27 10:01 IST
- **Milestone:** Milestone (b) — Event Engine + SQLite Log
- **What changed:**
  - Created database & persistence layer: `backend/app/db/__init__.py`, `backend/app/db/models.py`, `backend/app/db/database.py`, `backend/app/db/repositories.py`.
  - Created event engine & bus: `backend/app/events/__init__.py`, `backend/app/events/engine.py`, `backend/app/events/bus.py`.
  - Created event/media endpoints & wired pipeline: `backend/app/api/routes_events.py`, updated `backend/app/api/routes_sources.py`, `backend/app/capture/manager.py`, `backend/app/perception/pipeline.py`, `backend/app/main.py`, and added tests in `backend/tests/test_milestones_b_c.py` (plus isolated DB patching in `backend/tests/test_milestone_a.py`).
- **How it works:**
  - `EventEngine` inspects each source's ByteTrack boxes frame by frame. When a track stays visible for 2 detections it emits `entered`; when a confirmed track disappears beyond a 1.5-second grace period it emits `left`; whenever confirmed person/object counts shift it emits `count_changed`; and when an object's box overlaps its anchor box (`IoU >= 0.85`) for `stationary_seconds` (10s default) it emits `object_stationary` once per stationary episode.
  - `PerceptionPipeline` drops candidate events onto a bounded async `EventBus` via `publish_threadsafe()` so capture/YOLO threads never wait on disk or network I/O.
  - The `EventBus` subscriber saves a JPEG thumbnail to `data/thumbnails/ev_<id>.jpg`, writes the event into SQLite (`events` + `events_fts` full-text index) in WAL mode, and pushes it live over `WS /ws/feed`.
  - `GodsEyeRepository.run_retention_purge()` deletes expired events, descriptions, FTS entries, and thumbnail files older than `retention_days` (default 7) or whenever total storage exceeds `max_storage_mb` (default 512 MB).
- **Why we did it this way:**
  - Putting SQLite writes and JPEG file saves behind `EventBus` keeps video capture running smoothly at full FPS even under heavy event bursts, and SQLite WAL mode + FTS5 avoids needing any external database server.
- **What we tried or rejected, and why:**
  - *Writing to SQLite directly inside the perception thread:* Rejected because disk fsync latency could stall frame capture.
  - *SQLite FTS5 external-content triggers with UUID keys:* Rejected in favor of explicit transactional inserts/deletes into `events_fts` and `descriptions_fts`, which avoids `rowid` mismatch bugs when purging rows.
- **How I can check that it works:**
  - Run `e:\GodsEye\backend\.venv\Scripts\python.exe -m pytest -v` in `backend/` and inspect `GET /api/events?q=person` and `WS /ws/feed`.

### Entry 9 — Milestone (c): VLM provider interface, adapters, and non-blocking VLMWorker
- **Date and time:** 2026-11-27 10:01 IST
- **Milestone:** Milestone (c) — VLM Scene Descriptions
- **What changed:**
  - Installed `aiosqlite 0.22.1`, `google-genai 3.6.1`, `anthropic 2.14.0` (and `playwright 1.65.2` for local browser testing) and updated `backend/requirements.txt` and `backend/pyproject.toml`.
  - Created VLM layer: `backend/app/vlm/__init__.py`, `backend/app/vlm/base.py`, `backend/app/vlm/worker.py`, `backend/app/vlm/providers/__init__.py`, `backend/app/vlm/providers/factory.py`, `backend/app/vlm/providers/gemini.py`, `backend/app/vlm/providers/claude.py`, `backend/app/vlm/providers/qwen_local.py`.
  - Updated `backend/app/capture/base.py`, `backend/app/api/routes_health.py`, and `backend/app/main.py` to expose dynamic VLM readiness on `/api/health` and run `VLMWorker` in the background.
- **How it works:**
  - `VLMProvider` defines one common async interface (`describe_scene` and `health_check`) implemented by `GeminiVLMProvider`, `ClaudeVLMProvider`, and `QwenLocalVLMProvider` (OpenAI-compatible Ollama/vLLM endpoint).
  - `VLMWorker` wakes up roughly every 2 seconds (`vlm_interval_sec`) or immediately when an `entered`, `left`, or `object_stationary` event arrives. It reads only the newest annotated frame and detector summary, sends it to the active provider asynchronously, saves the description with `is_ai_generated: true` and the disclaimer in `descriptions` + `descriptions_fts`, and pushes it to `WS /ws/feed`.
  - `GeminiVLMProvider` reads `GEMINI_API_KEY` and `GEMINI_MODEL` dynamically from `backend/.env` without logging keys; if the key is empty, `/api/health` reports `vlm_status: "unhealthy"` while live video continues unaffected.
- **Why we did it this way:**
  - Running VLM calls on an independent async task reading only the newest frame slot guarantees that even a 5-second or failing API call cannot stall video streaming.
- **What we tried or rejected, and why:**
  - *Passing every captured frame to the VLM or waiting for VLM replies in the pipeline thread:* Rejected because VLM latency (0.5–5+ seconds) would immediately freeze the live stream and hit API rate limits.
- **How I can check that it works:**
  - Check `GET /api/health` (`vlm_status`), listen to `WS /ws/feed` for `kind: "description"` messages, and inspect `GET /api/descriptions`.

### Entry 10 — Step 5: End-to-end verification of Milestones (b) and (c)
- **Date and time:** 2026-11-27 10:13 IST
- **Milestone:** Verification (Step 5)
- **What changed:**
  - Ran the full `pytest` suite (`8 passed`) and live Step 5 verification suite against `data/sample_videos/test.mp4` (no source files changed during verification).
- **How it works:**
  - **Test 1 (`test.mp4` events + FTS5 + thumbnails):** `WS /ws/feed` streamed `7` live events (`entered`: 2, `count_changed`: 4, `left`: 1); `GET /api/events` returned `9` persisted events (`entered`: 3, `count_changed`: 5, `left`: 1, sample confidence `0.8623`); `GET /api/events?q=person` matched `9` rows via FTS5; `5` sampled thumbnails returned valid JPEGs over `/api/media/...`.
  - **Test 2 (`object_stationary` + retention purge):** `test_event_engine_stationary_and_lifecycle` and `test_sqlite_wal_schema_and_fts5_and_retention` verified SQLite WAL mode, all 8 schema tables, single-shot `object_stationary` triggering, and retention purging of expired events, descriptions, FTS rows, and JPEG thumbnails.
  - **Test 3 (Mocked 5-second VLM non-blocking check):** Streaming `test.mp4` (12 FPS clip) measured `12.15 FPS` without VLM and `11.8 FPS` while a mocked 5-second `VLMProvider` ran in the background without stalling video frames.
  - **Test 4 (Real Gemini API check):** Re-read `backend/.env`; `GEMINI_API_KEY` was still empty, so real Gemini model selection and live description latency remain pending until a key is pasted.
  - **Test 5 (Blank-key unhealthy check):** With `GEMINI_API_KEY=` blanked in `backend/.env` during live streaming, `GET /api/health` reported `vlm_status: "unhealthy"` while `WS /ws/sources/{id}/stream` continued delivering frames cleanly (`10/10` sampled frames received), and `backend/.env` was restored afterward.
- **Why we did it this way:**
  - Running automated unit tests together with live HTTP/WebSocket verification on `test.mp4` confirms that database writes, JPEG saving, and slow VLM calls stay completely decoupled from frame streaming.
- **What we tried or rejected, and why:**
  - *Hardcoding a Gemini Flash model name in advance:* Deferred until `GEMINI_API_KEY` is present so `client.models.list()` can select the newest Flash-class model available to your key.
- **How I can check that it works:**
  - Paste a valid key into `GEMINI_API_KEY=` inside `e:\GodsEye\backend\.env` and run `e:\GodsEye\backend\.venv\Scripts\python.exe -m pytest -v` inside `backend/`.

### Entry 11 — Step 0A: Git repository initialization, `.gitignore`, and private GitHub remote
- **Date and time:** 2026-11-27 10:21 IST
- **Milestone:** Step 0A — Git & GitHub Check
- **What changed:**
  - Updated `.gitignore` to ignore `reference/` alongside `.env`, `backend/.env`, `backend/.venv/`, `frontend/node_modules/`, `data/`, and model weights (`*.pt`).
  - Initialized local Git repository on branch `main`, verified zero secrets are staged, created private GitHub repository `DeHoxX/GodsEye`, and pushed the initial commit of all prior work to `origin main`.
- **How it works:**
  - Every step from here onward updates `decision.md`, verifies no `.env` or secret key value is staged, commits with the step name, and pushes to `origin main`.
- **Why we did it this way:**
  - Keeping `reference/`, `.env`, `backend/.env`, large model weights, and runtime media/DB files ignored prevents accidental secret leaks or bloated commits while giving full version history on GitHub.
- **What we tried or rejected, and why:**
  - *Public repository:* Rejected in favor of `--private` as requested.
- **How I can check that it works:**
  - Run `git status`, `git remote -v`, `git log --oneline`, and `gh repo view` inside `e:\GodsEye`.

### Entry 12 — Step 0B: Real Gemini VLM selection and live verification
- **Date and time:** 2026-11-27 10:26 IST
- **Milestone:** Step 0B — Real Gemini Test
- **What changed:**
  - Inspected available Gemini Flash models via `genai.Client.models.list()`, selected newest Flash-class model `gemini-3.8-flash`, and wrote `GEMINI_MODEL=gemini-3.8-flash` into `backend/.env` (gitignored).
- **How it works:**
  - `VLMWorker` sent the newest JPEG frames from `test.mp4` alongside YOLO detector summaries (`class_counts`, `total_tracks`) to `gemini-3.8-flash`.
  - Descriptions saved to SQLite `descriptions`, streamed live on `WS /ws/feed`, and carried `is_ai_generated: true` with the accuracy disclaimer.
  - Across three measured calls: latencies were `8,329 ms` (frame #43, `1 person`), `6,436 ms` (frame #45, `1 person`), and `12,232 ms` (frame #184, `2 person`), averaging `8,999.0 ms` (slowest `12,232 ms`).
- **Why we did it this way:**
  - Selecting the newest stable Flash-class model dynamically from the key's `models.list()` ensures compatibility with the user's account tier while keeping latency lower than Pro-tier models.
- **What we tried or rejected, and why:**
  - *Selecting `gemini-omni-flash-preview` or `-image`/`-lite` variants:* Rejected in favor of full non-preview `gemini-3.8-flash` for reliable text scene narration.
- **How I can check that it works:**
  - Check `GET /api/health` (`vlm_status: "healthy"`, `vlm_model: "gemini-3.8-flash"`) and `GET /api/descriptions` after streaming `test.mp4`.

### Entry 13 — Step 0C: Track ID investigation and ByteTrack / entry confirmation tuning
- **Date and time:** 2026-11-27 10:42 IST
- **Milestone:** Step 0C — Track ID Investigation & Tuning
- **What changed:**
  - Inspected `data/sample_videos/test.mp4` (`360 frames`, `12.0 fps`, `30s`) frame-by-frame alongside annotated frame outputs (`step0c_frame_*.jpg`).
  - Updated ByteTrack configuration in `backend/app/perception/detector.py` (`track_buffer=45`, `track_high_thresh=0.45`, `track_low_thresh=0.15`, `new_track_thresh=0.45`, `match_thresh=0.70`, `fuse_score=True`).
  - Updated `backend/app/events/engine.py` to require `confirm_hits=3` (`consecutive_hits >= 3`) before emitting `entered`, reset consecutive hits on missed frames, and stabilize confirmed track class labels using `best_conf` so transient low-confidence misclassifications cannot flip-flop counts.
  - Updated `test_event_engine_stationary_and_lifecycle` in `backend/tests/test_milestones_b_c.py` to cover the `confirm_hits=3` rule.
- **How it works:**
  - Visual inspection showed `6` real people appear across the clip (`1` in frames 22–76, `2` in frames 183–252, and `3` in frames 342–360). Before tuning, `person` track `#1` oscillated with `dog (0.43)` at frames 40–53 (`count_changed` spiked to `12`), a 1-frame false `chair` appeared at frame 344, and overlapping crossers caused an ID switch (`#7` -> `#9`); additionally, the previous 15s test stopped mid-clip (seeing only `3` `entered` events) whereas a 30s looping run cross-counted across loop EOF (`9` distinct track IDs).
  - With `confirm_hits=3`, `best_conf` class locking, and `track_buffer=45`:
    - Single-pass `test.mp4` emitted `entered: 6`, `left: 3`, `count_changed: 8` (eliminating `1 -> 0 -> 1` flicker and 1-frame `chair` false positives).
    - Full 30s live WebSocket verification recorded `313` frames (`12.26` capture FPS / `12.47` detection FPS), `7` distinct track IDs (`[1, 2, 3, 4, 5, 6, 7]`), and `17` events (`entered: 6`, `count_changed: 8`, `left: 3`).
- **Why we did it this way:**
  - Requiring 3 consecutive detections eliminates 1-frame detector noise and stabilizes event timelines without noticeable latency (~0.25s at 12 FPS), while higher `track_buffer` preserves IDs across brief occlusions.
- **What we tried or rejected, and why:**
  - *Lowering global `yolo_conf` below `0.35`:* Rejected because it increases background class noise (`dog`, `chair`).
- **How I can check that it works:**
  - Run `e:\GodsEye\backend\.venv\Scripts\python.exe -m pytest -v` inside `backend/` (`8 passed`) and stream `test.mp4` for 30s to inspect `GET /api/events`.

### Entry 14 — Step 1: Arch-Nemesis visual design extraction and GodsEyE green design tokens
- **Date and time:** 2026-11-27 10:46 IST
- **Milestone:** Step 1 — Reference Design & Token System
- **What changed:**
  - Inspected `reference/arch-nemesis` (`apps/web/src/app/globals.css`, `layout.tsx`, `components/shell/AppShell.tsx`, `Sidebar.tsx`, `ui/BrandMark.tsx`, `ui/card.tsx`, `ui/button.tsx`, `ui/badge.tsx`, `ui/ThemeToggle.tsx`, `studio/StudioBackground.tsx`, and primary pages) and captured local desktop & mobile screenshots into `reference/screenshots/`.
  - Installed `@fontsource/plus-jakarta-sans`, `@fontsource/jetbrains-mono`, `@fontsource/anton`, and `lucide-react` in `frontend/`.
  - Created `frontend/src/styles/tokens.css` and wired fonts + tokens in `frontend/src/index.css` and `frontend/index.html`.
- **Arch-Nemesis Design Inventory Extracted:**
  - **Shell & Sidebar Geometry:** Desktop collapsible/resizable left sidebar (`256px` default, `240px–420px` drag bounds, `w-2 cursor-col-resize` handle), mobile drawer (`w-72 max-w-[85vw]`), floating top-left collapse/expand icon button (`size-8 rounded-lg`) and top-right utility pill (`top-3 right-3`).
  - **Typography:** `Plus Jakarta Sans` (`400, 500, 600, 700`) for headings/body, `JetBrains Mono` (`400, 500, 600`) for navigation items (`text-xs font-mono h-8`), uppercase eyebrow pills (`text-[10px]–[11px] uppercase tracking-wider`), metrics/timestamps, and `Anton` for hero display titles.
  - **Cards, Controls & Grids:** `rounded-xl` (`14px`) cards with `1px` crisp borders and subtle border-brightness hover transitions; `h-8 rounded-lg` buttons with `translate-y-px` active press feedback; `h-5 rounded-full` mono status badges; `25px` radial dot grid (`.studio-grid-bg`), `32px` subtle square grid (`.page-grid-bg`), dashed empty states, and `260ms cubic-bezier(0.16, 1, 0.3, 1)` `studioFadeUp` animation.
  - **GodsEyE Green Palette Mapping:** Strictly replaces all black/charcoal/orange reference colors with deep forest-green surfaces (`--bg-canvas: #04120C`, `--bg-panel: #0A2418`, `--bg-surface: #0F3320`, `--bg-elevated: #14472C`), emerald/lime accents (`--accent-primary: #10B981`, `--accent-bright: #22C55E`, `--accent-lime: #A3E635`), and WCAG AA text pairs (`--text-primary: #ECFDF5`, `--text-secondary: #86EFAC`, `--text-on-accent: #04120C`).
- **Why we did it this way:**
  - Self-hosting Fontsource weights guarantees reliable typography offline and matches Arch-Nemesis's exact type stack, while keeping CSS variables isolated in `tokens.css` enforces visual consistency without duplicating Arch-Nemesis source files or introducing non-green colors.
- **What we tried or rejected, and why:**
  - *Copying Arch-Nemesis's Next.js dark/light zinc + orange CSS variables:* Rejected because the approved frontend is Vite + React + Tailwind v4 with a single cohesive dark green theme.
- **How I can check that it works:**
  - Run `npm run build` in `e:\GodsEye\frontend` and inspect `e:\GodsEye\frontend\src\styles\tokens.css`.

### Entry 15 — Step 2: Milestone (d) full green UI, overlay colors, settings and triggers APIs
- **Date and time:** 2026-11-27 10:53 IST
- **Milestone:** Milestone (d) — Full UI & Supporting APIs
- **What changed:**
  - Updated `backend/app/perception/overlay.py` so bounding boxes use `#10B981` (`BGR (129, 185, 16)`) and track IDs use `#A3E635` (`BGR (53, 230, 163)`) over deep `#04120C` pills.
  - Extended `backend/app/db/models.py`, `backend/app/db/repositories.py`, and `backend/app/main.py` and added `backend/app/api/routes_settings.py` (`GET`/`PATCH /api/settings` returning non-secret settings + key-configured booleans only) and `backend/app/api/routes_triggers.py` (`GET`/`POST`/`DELETE /api/triggers` dry-run rules preview).
  - Built the full 6-page frontend in `frontend/src/`: `types/api.ts`, `api/client.ts`, `components/ui/BrandMark.tsx`, `components/ui/Primitives.tsx`, `components/shell/Sidebar.tsx`, `components/shell/AppShell.tsx`, `App.tsx`, and all 6 pages (`LiveMonitorPage`, `SourcesPage`, `ModulesPage`, `EventsSearchPage`, `TriggersPage`, `SettingsPage`).
- **How it works:**
  - `AppShell` + `Sidebar` replicate Arch-Nemesis's collapsible/resizable `256px` left sidebar, mobile drawer, floating top controls, studio grid background, mono hierarchy, and card rhythm while strictly enforcing the dark forest-green palette with zero black, charcoal, or orange colors.
  - `LiveMonitorPage` renders the live WebSocket canvas (plus MJPEG fallback toggle), FPS/track telemetry strip, live AI Scene Narration panel with explicit `"AI-generated description; may be inaccurate."` badge, and real-time `WS /ws/feed` timeline.
  - `SourcesPage` handles create/edit/delete/start/stop and masks RTSP passwords in displayed URIs; `EventsSearchPage` queries SQLite FTS5 across events and descriptions with JPEG evidence lightbox; `TriggersPage` manages Milestone (f) dry-run previews; `SettingsPage` updates runtime VLM/detection/retention settings without exposing secrets.
- **Why we did it this way:**
  - Persisting `app_settings` in SQLite and exposing only boolean API-key flags prevents accidental secret leakage over HTTP while letting runtime changes take effect immediately.
- **What we tried or rejected, and why:**
  - *Retaining Milestone (a)'s neutral gray/slate utility classes or Arch-Nemesis's black/orange accents:* Rejected and audited out so every surface and control uses the green CSS variables.
- **How I can check that it works:**
  - Run `npm run build` in `frontend/` and `pytest -v` in `backend/`, then browse `/`, `/sources`, `/modules`, `/events`, `/triggers`, and `/settings`.

### Entry 16 — Step 3: Milestone (e) detection module system and Modules UI
- **Date and time:** 2026-11-27 10:56 IST
- **Milestone:** Milestone (e) — Detection Module System
- **What changed:**
  - Added backend module framework in `backend/app/modules/`: `base.py` (`DetectionModule`, `ModuleContext`), `registry.py` (`ModuleRegistry` with automatic subclass discovery via `pkgutil` and thread-safe per-source configuration), plus three modules: `person_counter.py` (`person_count_threshold`), `loitering.py` (`loitering_detected`), and `zone_intrusion.py` (`zone_intrusion` with ray-casting point-in-polygon over normalized 0..1 coordinates).
  - Added `backend/app/api/routes_modules.py` (`GET /api/modules`, `PUT /api/sources/{source_id}/modules/{module_id}`), wired `ModuleRegistry` into `SourceManager`, `PerceptionPipeline`, `render_overlay_and_encode` (drawing enabled ROI polygons in lime `#A3E635`), and `main.py` lifespan.
  - Built the full interactive `frontend/src/pages/ModulesPage.tsx` with per-source selection, module enable/disable toggles, threshold forms, interactive click-to-draw polygon ROI stage over source snapshots, and normalized `[x, y]` JSON coordinate fallback.
  - Added unit and API tests in `backend/tests/test_modules_e.py`.
- **How it works:**
  - At startup, `ModuleRegistry` auto-discovers every `DetectionModule` subclass under `app.modules` and hydrates saved rows from SQLite `source_modules`.
  - When a `PerceptionPipeline` processes a detected frame for `source_id`, it evaluates only the modules enabled for that `source_id` and publishes emitted `CandidateEvent`s to `EventBus`, saving JPEG keyframes and pushing live alerts to `WS /ws/feed`.
- **Why we did it this way:**
  - Keeping active module configs in an in-memory `RLock`-guarded dictionary synced by `PUT /api/sources/{source_id}/modules/{module_id}` allows capture/perception worker threads to evaluate rules without async DB contention.
- **What we tried or rejected, and why:**
  - *Querying SQLite inside the perception thread per frame:* Rejected to avoid lock contention and ensure frame processing never blocks on disk I/O.
- **How I can check that it works:**
  - Run `pytest -v` in `backend/` and open `/modules` in the UI to toggle modules and draw a `zone_intrusion` polygon.

### Entry 17 — Step 4: Full Milestone (d) and (e) end-to-end verification
- **Date and time:** 2026-11-27 11:06 IST
- **Milestone:** Step 4 — Verification (Milestones d & e)
- **What changed:**
  - Fixed a WebSocket binary framing mismatch discovered during browser verification (`frontend/src/pages/LiveMonitorPage.tsx` now unpacks `[4B big-endian length][UTF-8 JSON header][JPEG bytes]` matching `/ws/sources/{id}/stream`), aligned `EventsSearchPage.tsx` and `LiveMonitorPage.tsx` module badge/filter values with `core.event_engine`, and removed a stray reference word inside `frontend/src/styles/tokens.css` comments.
- **How it works (Verification Results):**
  - **Test 1 (Two simultaneous sources — module isolation & JPEG thumbnails):** Ran `Camera A (Loiter + Zone)` with `loitering` (`1.2s`) + `zone_intrusion` enabled alongside `Camera B (No Modules)` with zero modules on `test.mp4`. Source A emitted `10` total events including `6` module events (`loitering_detected`, `zone_intrusion`) with `5/5` valid JPEG thumbnails (`HTTP 200`, `FF D8` header, ~37–39 KB); Source B emitted `4` core rule events (`core.event_engine`) and `0` module events.
  - **Test 2 (`pytest -v`):** `14 passed in 19.19s` across `test_milestone_a.py`, `test_milestones_b_c.py`, and `test_modules_e.py`.
  - **Test 3 (Frontend TypeScript & production build):** `npx tsc --noEmit` and `npm run build` (`tsc -b && vite build`) exited `0` (`6.61s`, `0` errors).
  - **Test 4 (Playwright 6-page visual & console check):** Rendered all 6 pages (`/` Live Monitor, `/sources`, `/modules`, `/events`, `/triggers`, `/settings`) at `1440x900` against live FastAPI + Vite servers, saved screenshots to `data/test_outputs/page_01_*.png` through `page_06_*.png`, verified live WebSocket video canvas rendering, lime ROI overlay, masked RTSP credentials (`rtsp://***:****@192.168.10.25:554/stream1`), real Gemini scene narration with AI disclaimer, and `0` browser console/page errors.
  - **Test 5 (WCAG AA contrast & zero-black/zero-orange palette audit):** Checked 14 foreground/background text pairs (`min ratio 7.55:1`, max `18.17:1`, `all_aa_pass: true`, minimum threshold `4.5:1`) and verified `0` forbidden black/charcoal/neutral/gray/orange classes or hex codes in active frontend source files.
  - **Test 6 (Two-source concurrent FPS):** Steady-state averages on GPU (`NVIDIA GeForce GTX 1650`, `yolo11n.pt`, FP16) measured `12.19` capture / `12.14` detection FPS on Source A and `12.31` capture / `11.93` detection FPS on Source B while streaming the 12.0 FPS clip simultaneously.
- **Why we did it this way:**
  - Visually inspecting Playwright screenshots of live running servers surfaced the WebSocket `[4B][JSON][JPEG]` framing bug immediately before commit.
- **What we tried or rejected, and why:**
  - *Mocking the backend during Step 4 UI verification:* Rejected in favor of running the full live FastAPI + CUDA YOLO + Gemini stack alongside Vite dev + Chromium.
- **How I can check that it works:**
  - Inspect `data/test_outputs/page_01_live_monitor.png` through `page_06_settings.png`, run `pytest -v` in `backend/`, and run `npm run build` in `frontend/`.

### Entry 18 — Step 0: VLM description latency optimization and live lag display
- **Date and time:** 2026-11-27 11:21 IST
- **Milestone:** Step 0 — VLM Description Latency & Lag Visibility
- **What changed:**
  - Switched `GEMINI_MODEL` in `backend/.env` (gitignored) and `DEFAULT_FALLBACK_GEMINI_MODEL` in `backend/app/vlm/providers/gemini.py` from `gemini-3.8-flash` to `gemini-3.5-flash-lite`.
  - Added `prepare_vlm_jpeg(max_side=768, quality=70)` and tightened `build_scene_prompt()` (limiting recent context to 3 compact items and requesting 1–2 concise sentences) in `backend/app/vlm/base.py`.
  - Updated `GeminiVLMProvider` (`gemini.py`) to reuse a cached `genai.Client`, pass `GenerateContentConfig(max_output_tokens=120, temperature=0.2, media_resolution=types.MediaResolution.MEDIA_RESOLUTION_LOW, thinking_config=types.ThinkingConfig(thinking_level=types.ThinkingLevel.MINIMAL))`, and measure `latency_ms` strictly around the remote API request. Updated `claude.py` and `qwen_local.py` with the same image downscale/quality helper and `max_tokens=120`.
  - Updated `frontend/src/pages/LiveMonitorPage.tsx` with a 1-second `nowMs` ticker and `formatDescriptionAge()` so every description card (Latest + Recent Scene Notes) displays both its live age (e.g. `3 s ago`) and API latency (`... ms`).
- **How it works:**
  - Setting `MEDIA_RESOLUTION_LOW` cuts Gemini vision input tokenization from `1,109` tokens to `273` tokens per frame, `ThinkingLevel.MINIMAL` keeps hidden reasoning off/minimal (`thoughts=None`), `max_output_tokens=120` caps output generation, client reuse eliminates repeated HTTP/TLS setup, and JPEG resizing/Q70 shrinks image payloads (`26,213` -> `23,855` bytes on `test.mp4`, and caps 1080p streams to `768` px longest side).
  - Measured 10 live frames on `test.mp4`:
    - Previous `gemini-3.8-flash` baseline (Entry 12): avg `8,999.0 ms`, slowest `12,232 ms` (and rejected `ThinkingLevel.MINIMAL` + hit its Free Tier `20` req/day quota ceiling).
    - `gemini-3.5-flash-lite` **before** optimizations: avg `2,946.4 ms`, slowest `4,140 ms` (`[1815, 4140, 2551, 3046, 2154, 3627, 2695, 2873, 3115, 3448]`).
    - `gemini-3.5-flash-lite` **after** optimizations: avg **`1,847.9 ms`**, slowest **`2,548 ms`** (`[2548, 1807, 1851, 1437, 1668, 2317, 1752, 2080, 1745, 1274]`).
- **Why we did it this way:**
  - Combining `MEDIA_RESOLUTION_LOW` + `ThinkingLevel.MINIMAL` + `max_output_tokens=120` + client caching achieves consistent sub-2-second scene narration without losing object/action accuracy or hitting the 20/day Flash RPD limit.
- **What we tried or rejected, and why:**
  - *Keeping `gemini-3.8-flash` or testing `gemini-3.6-flash` / `gemini-2.5-flash`:* `gemini-2.5-flash` returned `404 NOT_FOUND` (retired for new users), `gemini-3.6-flash` took `7,356 ms` even on a text probe, `gemini-3.7-flash` and `gemini-3.8-flash` hit `429 RESOURCE_EXHAUSTED` Free Tier caps, and `gemini-3.1-flash-lite` hit transient `503 UNAVAILABLE` spikes.
  - *Passing `thinking_budget=0` instead of `thinking_level=MINIMAL`:* Rejected because Gemini 3.5 Flash-Lite raises `400 INVALID_ARGUMENT` on `thinking_budget=0` while natively supporting `ThinkingLevel.MINIMAL`.
- **How I can check that it works:**
  - Check `backend/.env` (`GEMINI_MODEL=gemini-3.5-flash-lite`), open `Live Monitor` while streaming `test.mp4` to observe `... s ago` and `... ms` badges update live, and run `pytest -v`.

### Entry 19 — Step 1: Milestone (f) Ask-the-Video backend grounding and frontend chat panel
- **Date and time:** 2026-11-27 11:25 IST
- **Milestone:** Milestone (f) — Ask the Video
- **What changed:**
  - Extended `VLMProvider` (`backend/app/vlm/base.py`) and all three adapters (`gemini.py`, `claude.py`, `qwen_local.py`) with `answer_query(question, context_items)` and strict JSON `{answer, cited_ids}` output contracts (`ChatContextItem`, `ChatCitation`, `ChatAskRequest`, `ChatAskResponse`, `VLMQueryResult`).
  - Added `fts_operator` (`AND` / `OR`) support to `GodsEyeRepository.query_events()` and `query_descriptions()` in `backend/app/db/repositories.py`.
  - Created `backend/app/api/routes_chat.py` (`POST /api/chat/ask`) and registered it in `backend/app/main.py`.
  - Updated `frontend/src/types/api.ts`, `frontend/src/api/client.ts`, `frontend/src/App.tsx`, and `frontend/src/pages/EventsSearchPage.tsx` with the Arch-Nemesis-inspired green "Ask the Video" chat panel.
- **How it works:**
  - `parse_time_window()` deterministically parses relative time phrases (`last N minutes`, `last hour`, `today`, `yesterday`, `last N seconds`) into millisecond bounds before querying SQLite.
  - Retrieval runs SQLite FTS5 `OR` keyword searches across `events_fts` and `descriptions_fts` plus `count_changed` and the 20 most recent events within the time/source window. If zero items exist or specific queried subjects have zero FTS5/text matches, the endpoint returns `"No matching evidence found in the recorded events"` with `citations: []` without calling the LLM.
  - `enforce_grounding()` strips or rejects any cited ID or timestamp that is not present verbatim in the retrieved items and always attaches `is_ai_generated: true` plus the disclaimer.
  - In `EventsSearchPage.tsx`, users can pick a source and time range, view loading/empty/error/provider-unhealthy states, and click any returned citation card with thumbnail to jump directly to and highlight that row in the timeline.
- **Why we did it this way:**
  - Deterministic time-phrase parsing and post-generation ID/timestamp verification prevent invented citations or hallucinated timestamps.
- **What we tried or rejected, and why:**
  - *Letting the LLM resolve time phrases or return unconstrained free-text citations:* Rejected because relative times and item IDs must be strictly verified in code against retrieved SQLite rows.
- **How I can check that it works:**
  - Call `POST /api/chat/ask` or open `/events` in the UI and submit `"when did someone enter the room?"` vs `"did a car pass by?"`.

### Entry 20 — Step 2: Milestone (g) tests, privacy audit, and dry-run trigger guarantee
- **Date and time:** 2026-11-27 11:28 IST
- **Milestone:** Milestone (g) — Verification, Privacy & Trigger Safety
- **What changed:**
  - Added `backend/tests/test_milestone_f_g.py` testing Ask-the-Video time-word parsing (`parse_time_window`), fabricated citation/timestamp rejection (`enforce_grounding`), no-evidence short-circuit without calling the LLM, clean `503` handling on provider failures, privacy guarantees, and zero-execution trigger isolation.
- **How it works:**
  - **Privacy Boundary:** Automated AST inspection confirms zero face-detection or face-recognition libraries are imported anywhere under `backend/app/`, SQLite stores only session-scoped integer `track_id` and COCO class names, and `/api/sources`, `/api/settings`, `/api/health`, and logs never expose RTSP passwords or API keys.
  - **Trigger Dry-Run Guarantee:** Trigger rules are saved as dry-run placeholders only (`dry_run: true`) and nothing ever executes; real trigger actions are a later phase and are not part of this build. Codebase search (`httpx`, `requests`, `aiohttp`, `smtplib`, `socket`, `webhook`, `mqtt`, `telegram`) and mocked outbound-client tests confirm zero outbound calls occur when enabled trigger rules match live events.
- **Why we did it this way:**
  - Automated AST import verification plus mocked network spies enforce privacy and trigger non-execution directly in CI rather than relying on manual inspection alone.
- **What we tried or rejected, and why:**
  - *Allowing experimental background webhook calls on `enabled=True` trigger rules:* Rejected so users can safely test rule configuration UI before Milestone (h)+ outbound dispatch is built.
- **How I can check that it works:**
  - Run `e:\GodsEye\backend\.venv\Scripts\python.exe -m pytest -v` inside `backend/` and `npx tsc --noEmit && npm run build` inside `frontend/`.
