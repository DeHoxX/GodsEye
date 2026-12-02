# GodsEyE

**GodsEyE** is a privacy-first, real-time AI video-analysis platform. Connect local webcams, RTSP/IP cameras, or video files to stream live Ultralytics YOLO11 + ByteTrack object detection overlays, generate non-blocking vision-language scene descriptions, trigger modular analytics rules, search event history via SQLite FTS5, and ask natural-language questions over recorded activity with strictly verified citations.

---

## Key Features

- **Real-Time Capture Without Stalls:** One dedicated capture thread per video source storing only the newest frame in a 1-slot `LatestSlot` buffer (stale frames are dropped, never queued), with exponential-backoff reconnect for RTSP streams.
- **YOLO11 + ByteTrack Perception:** Shared GPU/CPU YOLO11 predictor with isolated per-source ByteTrack state, emerald `#10B981` bounding boxes, lime `#A3E635` track IDs, and live FPS HUD over binary WebSockets (`WS /ws/sources/{id}/stream`) and MJPEG fallback.
- **Deterministic Rule Engine & Pluggable Modules:** Core transitions (`entered`, `left`, `count_changed`, `object_stationary`) plus auto-discovered per-source analytics modules (`person_counter`, `loitering`, `zone_intrusion` with interactive `0..1` normalized polygon ROI editor).
- **Non-Blocking VLM Scene Narration:** Background async worker behind a swappable `VLMProvider` interface (`Gemini`, `Claude`, local `Qwen2.5-VL` via Ollama/OpenAI-compatible endpoint) using compressed `<=768 px` Q70 frames and minimal-thinking Flash config (~1.85 s avg API latency on `gemini-3.5-flash-lite`).
- **SQLite WAL + FTS5 History & Retention Cleaner:** Indexed events, scene descriptions, JPEG evidence keyframes, and automated age/size retention cleanup.
- **Grounded "Ask the Video" Chat (`POST /api/chat/ask`):** Deterministic relative-time parsing (`last 5 minutes`, `today`, etc.), SQLite FTS5 retrieval, and code-enforced citation/timestamp verification.

---

## Architecture

```mermaid
flowchart LR
    CAM["Video Sources<br/>(Webcam / RTSP / MP4)"] --> CW["CaptureWorker Thread<br/>(LatestSlot drops stale)"]
    CW --> PP["PerceptionPipeline Thread<br/>(YOLO11 + per-source ByteTrack)"]
    PP -->|"WS Binary / MJPEG / Snapshot"| UI["React + Tailwind UI<br/>(Vite)"]
    PP -->|"Core rules + Modules"| EB["Async EventBus"]
    EB -->|"JPEG Keyframes + WAL/FTS5"| DB["SQLite<br/>(godseye.db)"]
    EB -->|"WS /ws/feed"| UI
    PP -->|"Newest annotated JPEG"| VW["Async VLMWorker<br/>(every ~2s + priority wakeups)"]
    VW --> VLM["VLMProvider<br/>(Gemini / Claude / Qwen2.5-VL)"]
    VLM --> DB
    UI -->|"POST /api/chat/ask"| CHAT["Grounded Chat API<br/>(FTS5 + ID/Timestamp check)"]
    CHAT --> DB
    CHAT --> VLM
```

---

## System Requirements

- **OS:** Windows 10/11 (tested)
- **Python:** 3.12+ (required by `backend/pyproject.toml`; tested on Python 3.12.1)
- **Node.js & npm:** Node 20+ and npm (tested on Node v22.23.2, npm 10.9.8)
- **Git:** 2.x+
- **FFmpeg:** Recommended for preparing/transcoding test clips (Windows install: `winget install Gyan.FFmpeg`)
- **Ports:** `8000` (FastAPI backend) and `5173` (Vite dev server) must be available locally
- **GPU (Optional):** NVIDIA GPU with CUDA 12.4 for FP16 acceleration (`PyTorch cu124`). Automatically falls back to CPU if CUDA is unavailable.

---

## Step-by-Step Setup (Windows PowerShell)

### 1. Clone the Repository

```powershell
git clone https://github.com/DeHoxX/GodsEye.git
Set-Location GodsEye
```

### 2. Backend Virtual Environment & Dependencies

```powershell
Set-Location backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip

# Optional (NVIDIA GPU): install PyTorch with CUDA 12.4 first.
# Skip this command for CPU-only execution.
.\.venv\Scripts\python.exe -m pip install torch torchvision --index-url https://download.pytorch.org/whl/cu124

.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# Optional headless cleanup: ultralytics pulls in opencv-python alongside opencv-python-headless.
# If you want strictly headless OpenCV in server/CI environments:
.\.venv\Scripts\python.exe -m pip uninstall -y opencv-python
.\.venv\Scripts\python.exe -m pip install --force-reinstall opencv-python-headless
```

### 3. Configure Environment Variables

Copy `backend\.env.example` to `backend\.env` (note: the backend loads `backend\.env`, while root `.env.example` is only a reference copy):

```powershell
Copy-Item .env.example .env
```

Edit `backend\.env` and add your API key if you want VLM descriptions and "Ask the Video" enabled (leave empty to run capture + YOLO tracking offline; **never commit `backend\.env`**):

| Variable | Default | Purpose |
| :--- | :--- | :--- |
| `GEMINI_API_KEY` | *(empty)* | Google AI Studio / Gemini API key (stored only in `backend/.env`) |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` | Gemini model used for scene narration & grounded Q&A |
| `ANTHROPIC_API_KEY` | *(empty)* | Anthropic API key when `GODSEYE_VLM_PROVIDER=claude` |
| `GODSEYE_ANTHROPIC_MODEL` | `claude-3-5-haiku-latest` | Claude model ID |
| `GODSEYE_VLM_PROVIDER` | `gemini` | Active VLM adapter: `gemini`, `claude`, or `qwen_local` |
| `GODSEYE_VLM_INTERVAL_SEC` | `2.0` | Seconds between scheduled background VLM scene descriptions |
| `GODSEYE_QWEN_BASE_URL` | `http://127.0.0.1:11434/v1` | OpenAI-compatible local Ollama / vLLM endpoint |
| `GODSEYE_QWEN_MODEL` | `qwen2.5vl:3b` | Local VLM model name |
| `GODSEYE_HOST` | `127.0.0.1` | FastAPI bind host |
| `GODSEYE_PORT` | `8000` | FastAPI bind port |
| `GODSEYE_CORS_ORIGINS` | `["http://localhost:5173","http://127.0.0.1:5173"]` | Allowed frontend origins |
| `GODSEYE_YOLO_MODEL` | `yolo11n.pt` | Ultralytics YOLO weights path/name (downloaded automatically on first run) |
| `GODSEYE_YOLO_CONF` | `0.35` | Detection confidence threshold |
| `GODSEYE_YOLO_IMGSZ` | `640` | YOLO inference input size |
| `GODSEYE_DEFAULT_FRAME_SKIP` | `1` | Run detector every Nth captured frame |
| `GODSEYE_JPEG_QUALITY` | `80` | WebSocket / MJPEG stream JPEG quality |
| `GODSEYE_MAX_STREAM_WIDTH` | `1280` | Maximum annotated stream width (pixels) |
| `GODSEYE_STATIONARY_SECONDS` | `10.0` | Dwell threshold before `object_stationary` fires |
| `GODSEYE_STATIONARY_IOU_THRESHOLD` | `0.85` | Bounding-box IoU threshold for stationary detection |
| `GODSEYE_RETENTION_DAYS` | `7` | Delete SQLite events/descriptions/thumbnails older than N days |
| `GODSEYE_MAX_STORAGE_MB` | `512` | Rolling SQLite + thumbnails disk budget |

### 4. Frontend Dependencies

```powershell
Set-Location ..\frontend
npm install
Set-Location ..
```

### 5. Prepare Runtime `data/` & Sample Test Video (`data/sample_videos/test.mp4`)

`data/` and `*.pt` weights are gitignored and are not included in a fresh clone:

- The backend automatically creates `data/`, `data/thumbnails/`, `data/sample_videos/`, and `data/godseye.db` on first startup, and automatically downloads `yolo11n.pt` (~5.4 MB, requires internet on first run).
- To test with the sample clip (or before running `POST /api/sources` with `data/sample_videos/test.mp4`), create the folder and download/transcode the sample video using `ffmpeg`:

```powershell
New-Item -ItemType Directory -Force -Path data\sample_videos | Out-Null
Invoke-WebRequest -Uri "https://github.com/intel-iot-devkit/sample-videos/raw/master/people-detection.mp4" -OutFile "data\sample_videos\people-detection.mp4"
ffmpeg -y -i "data\sample_videos\people-detection.mp4" -an -t 30 -vf "scale=768:-2,fps=12" -c:v libx264 -pix_fmt yuv420p -movflags +faststart "data\sample_videos\test.mp4"
Remove-Item "data\sample_videos\people-detection.mp4"
```

---

## Running GodsEyE

Start both the FastAPI backend (`127.0.0.1:8000`) and Vite frontend (`127.0.0.1:5173`) in one command from the repository root (`start.bat` or `.\start.ps1`):

```powershell
.\start.ps1
```

This checks that ports `8000` and `5173` are free, writes logs to `data/logs/backend.log` and `data/logs/frontend.log`, waits for `http://127.0.0.1:8000/api/health` and `http://127.0.0.1:5173` to return `200`, opens the UI in your browser, and stops both process trees on `Ctrl+C`. Use `-NoBrowser` to skip opening a browser tab.

Manual start (two terminals): run `backend\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000` in `backend\` and `npm run dev` in `frontend\`.

Vite proxies `/api` and `/ws` requests from `127.0.0.1:5173` to `127.0.0.1:8000`. Open `http://127.0.0.1:5173` in Chrome or Edge. Verify backend diagnostics at `http://127.0.0.1:8000/api/health` (`status: "ok"` confirms FastAPI + SQLite startup succeeded, `vlm_status: "healthy"` confirms API key readiness, and `extra.sample_test_video_exists: true` confirms `data/sample_videos/test.mp4` is present).

---

## Adding Video Sources

Open the **Sources** page (`http://127.0.0.1:5173/sources`) or call `POST /api/sources`:

- **Webcam:** Choose `Local Webcam`, enter numeric device index (`0`, `1`, ...).
- **RTSP / IP Camera:** Choose `RTSP / IP Camera`, enter `rtsp://user:password@camera-ip:554/stream1` (embedded credentials are always masked in API responses and UI cards).
- **Video File:** Choose `Video File`, enter a file path such as `data/sample_videos/test.mp4`, and toggle looping as needed.

Example API call (local video file):

```powershell
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/sources `
  -ContentType "application/json" `
  -Body '{"name":"Lobby Clip","kind":"file","uri":"data/sample_videos/test.mp4","enabled":true,"loop_file":true}'
```

---

## Running Tests & Build Checks

**Backend unit, integration, privacy, and trigger isolation tests:**

```powershell
Set-Location backend
.\.venv\Scripts\python.exe -m pytest -v
```

**Frontend TypeScript check and production bundle:**

```powershell
Set-Location frontend
npx tsc --noEmit
npm run build
```

---

## Adding a New Detection Module

`ModuleRegistry` automatically discovers every `DetectionModule` subclass placed inside `backend/app/modules/`. Create `backend/app/modules/my_rule.py`:

```python
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from app.events.engine import CandidateEvent
from app.modules.base import DetectionModule, ModuleContext


class BackpackAlertModule(DetectionModule):
    module_id = "backpack_alert"
    name = "Backpack Alert"
    description = "Emits an event whenever a backpack is detected above min_confidence."
    event_types = ["backpack_seen"]
    default_config = {"min_confidence": 0.5}
    config_schema = {
        "type": "object",
        "properties": {
            "min_confidence": {"type": "number", "minimum": 0.1, "maximum": 0.99}
        },
    }

    def evaluate(self, ctx: ModuleContext) -> list[CandidateEvent]:
        min_conf = float(ctx.config.get("min_confidence", 0.5))
        ts_utc = datetime.fromtimestamp(ctx.wall_time_ms / 1000.0, tz=timezone.utc).isoformat()
        return [
            CandidateEvent(
                id=uuid.uuid4().hex,
                source_id=ctx.source_id,
                module_id=self.module_id,
                event_type="backpack_seen",
                label=f"backpack #{d.track_id} detected",
                confidence=round(d.confidence, 4),
                track_id=d.track_id,
                object_class=d.class_name,
                metadata={"bbox": list(d.bbox_xyxy)},
                timestamp_utc=ts_utc,
                timestamp_ms=ctx.wall_time_ms,
            )
            for d in ctx.detections
            if d.class_name == "backpack" and d.confidence >= min_conf
        ]
```

Restart the backend and enable `backpack_alert` per source on the **Modules** page or via `PUT /api/sources/{source_id}/modules/backpack_alert`.

---

## Privacy & Safety Boundaries

- **Session-Scoped Anonymous Tracking Only:** Predicts standard COCO classes paired with volatile ByteTrack integer IDs scoped to the active stream session. No face detection, face recognition, biometric embeddings, or cross-session person profiles are present anywhere in `backend/app/`.
- **Secret Hygiene:** API keys (`GEMINI_API_KEY`, `ANTHROPIC_API_KEY`) live exclusively in gitignored `backend/.env` and are never returned by HTTP endpoints (only boolean `configured` flags) or written to logs. Embedded RTSP URL credentials are masked (`rtsp://***:***@...`) before returning API responses or rendering UI cards.
- **Explicit AI Uncertainty:** Every scene narration and "Ask the Video" answer carries `is_ai_generated: true` and the disclaimer `"AI-generated description; may be inaccurate."`.
- **Dry-Run Triggers Only:** Trigger rules created in **Triggers** are saved strictly as dry-run placeholders (`dry_run: true`); zero outbound webhooks, emails, MQTT messages, or push alerts execute in this release.

---

## Known Limitations

1. End-to-end live hardware verification used a single transcoded 12 FPS sample video clip (`test.mp4`); live RTSP cameras and physical USB webcams were verified only via mocked unit/reconnect tests in this environment.
2. Cloud VLM latency and availability depend on network conditions and Google/Anthropic Free Tier rate limits (~1.85 s avg measured on `gemini-3.5-flash-lite` with `MEDIA_RESOLUTION_LOW` and `ThinkingLevel.MINIMAL`).
3. Outbound trigger action execution (`webhook`, `mqtt`, `telegram`, `push`) is not implemented yet; triggers remain dry-run previews.

---

## Sample Video Attribution & License

The test stream `data/sample_videos/test.mp4` (downloaded and transcoded during setup) is derived from `people-detection.mp4` (`intel-iot-devkit/sample-videos`), licensed under **Creative Commons Attribution 4.0 International (CC-BY-4.0)**.
