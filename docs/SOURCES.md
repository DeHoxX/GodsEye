# GodsEyE Source Support Matrix

## Accepted Source Inputs

- **API (`POST /api/sources`, `backend/app/capture/manager.py`, `base.py`, `db/repositories.py`)**:
  - `file`: local file path (absolute or relative to repo root; must exist on disk). Uses `CAP_PROP_FPS` (or `30.0` if missing/out of range) unless `target_fps` is set; supports `loop_file`.
  - `rtsp`: URL starting with `rtsp://`, `rtsps://`, `http://`, or `https://`. Uses FFmpeg TCP transport options (`rtsp_transport;tcp|timeout;3500000|stimeout;3500000|rw_timeout;3500000`), masks credentials (`scheme://***:***@host/...`) in all API responses, reconnects on drop (`[1, 2, 5, 10, 15] s` backoff), zeros `capture_fps` and `detection_fps` whenever `state != "connected"`, paces `http://`/`https://` streams at valid `CAP_PROP_FPS` when `target_fps` is unset, and runs a `<= 3 s` post-failure diagnostic probe once per failed reconnect to populate `last_error_code` and `last_error` without exposing credentials.
  - `webcam`: non-negative integer camera index (e.g., `"0"`), opened via `CAP_DSHOW` on Windows then default backend.

## Credential Storage

Source credentials (for example `rtsp://user:password@host/stream`) are stored unmasked only inside the local SQLite `sources` table (`data/godseye.db`, which is gitignored and stays on disk) so authenticated streams can reconnect when restarted after a backend reboot. Every external surface—including `GET`/`POST`/`PATCH` `/api/sources`, `/api/health`, `/api/events`, WebSocket status payloads, backend logs, UI forms, and exported metadata—always exposes only the masked form (`scheme://***:***@host/...`).
- **High-Resolution & Streaming Behaviour (`detector.py`, `overlay.py`, `pipeline.py`)**:
  - Frames wider than `max_stream_width` (`1280`) are downscaled once via `cv2.INTER_AREA` before `YOLO.predict` and scaled back to source coordinates (inputs `<= 1280` such as `720p` and `768x432` remain unresized).
  - Overlay drawing and browser JPEG encoding are skipped when zero WS/MJPEG stream consumers are connected (rendered lazily on snapshot or event candidates), and VLM `raw_jpeg` is encoded on demand instead of every frame.
- **UI (`frontend/src/pages/SourcesPage.tsx`)**: Exposes `file` ("Video File"), `rtsp` ("RTSP / IP Camera"), and `webcam` ("Local Webcam"), optional `target_fps` (`1–60`), and `loop_file` for files.

## Stream Error Codes (`last_error_code` / `last_error`)

When an `rtsp` or `http(s)` source fails to open, `CaptureWorker` probes the endpoint once per reconnect attempt (`<= 3 s`) and reports credential-free machine codes and plain UI messages on `/api/sources`:

| `last_error_code` | Plain `last_error` message | Cause |
| :--- | :--- | :--- |
| `auth_failed` | `Wrong username or password` | RTSP/HTTP `401` or `403` authentication failure |
| `stream_not_found` | `Stream path not found on the camera` | RTSP/HTTP `404` or `410` missing path |
| `connection_refused` | `Camera refused the connection (is the port right?)` | TCP connection refused on target host/port |
| `host_unreachable` | `Camera not reachable (check IP and network)` | DNS failure or host/network unreachable |
| `timeout` | `Camera did not answer in time` | Connect/probe timeout (`> 3 s`) or HTTP `408`/`504` |
| `decode_failed` | `Camera is reachable but the video could not be read` | Endpoint replied `2xx` (`200 OK`) but OpenCV failed to decode stream |
| `unknown` | `Could not connect to camera stream` | Other unexpected protocol or transport error |

## Tested Sources & Measured Limits (VLM OFF)

### File Formats & Resolution Scaling (`t=10..40 s` steady-state averages)

| Source Type | Input / Stream | Status | Cap FPS | Det FPS | Drop Delta | Notes |
| :--- | :--- | :--- | ---: | ---: | ---: | :--- |
| File (MP4 H.264) | `640x360` @ 24 fps (`32 s`, looped) | OK (batch 1) | 25.40 | 25.41 | 7 | CPU 60.5%, GPU 43.3%, VRAM 228 MiB |
| File (AVI MJPEG) | `640x480` @ 25 fps (`32 s`, looped) | OK (batch 1) | 26.31 | 25.86 | 8 | CPU 54.9%, GPU 48.2%, VRAM 228 MiB |
| File (WebM VP9) | `854x480` @ 30 fps (`32 s`, looped) | OK (batch 1) | 30.86 | 30.30 | 50 | CPU 51.8%, GPU 51.3%, VRAM 243 MiB |
| File (MP4 HEVC) | `1280x720` @ 30 fps (`32 s`, looped) | OK (batch 1) | 29.05 | 29.24 | 13 | CPU 40.0%, GPU 48.5%, VRAM 229 MiB |
| File (MKV H.264) | `1280x720` @ 30 fps (`32 s`, looped) | OK (after Step 2) | 30.06 | 30.00 | 6 | Batch 1: 29.56 cap / 26.33 det; Stage baseline: 30.15 det (`drop_delta=26`) -> 30.00 (`6`) |
| File (MP4 H.264) | `1920x1080` @ 30 fps (`32 s`, looped) | OK (after Step 2) | 29.00 | 28.10 | 14 | Before Step 2: 18.49 det (`drop_delta=282`) -> After Step 2: 28.10 det (`14`) |
| File (MP4 H.264) | `1920x1080` @ 60 fps (`32 s`, looped) | Below src FPS (batch 1) | 45.95 | 14.59 | 794 | Not re-tested after Step 2 |
| File (MP4 H.264) | `3840x2160` @ 30 fps (`32 s`, looped) | 18.3 det FPS ceiling (after Step 2) | 28.54 | 18.26 | 264 | Before Step 2: 8.55 det (`drop_delta=530`) -> After Step 2: 18.26 det (`264`); CPU decode (`25.2 ms`) + downscale (`25.8 ms`) + YOLO (`33.1 ms`) |

### Streaming, Authentication, Reconnect & Concurrency

| Scenario | Input / Config | Status | Measured Behaviour |
| :--- | :--- | :--- | :--- |
| RTSP (MediaMTX TCP) | `rtsp://127.0.0.1:8554/cam1` (`1280x720` 30 fps, 60 s) | OK | `31.95` cap FPS, `26.92` det FPS, `drop_delta=255`, CPU 68.4%, GPU 45.7% |
| RTSP Auth (MediaMTX `internal`) | Valid credentials (`cam:***`) vs wrong password | OK | Valid: `connected`, `cap_fps=31.64`. Wrong password: `reconnecting`, `last_error='Could not connect to RTSP stream'`, retry deltas `[3.8, 5.87, 6.31] s`, `/api/health` max `27.0 ms` (`mean=4.7 ms`). Credential masking verified with zero leaks (`Select-String` count `0`) across logs, API responses, SQLite `sources`, and frontend proxy JSON. |
| RTSP Reconnect | 15 s publisher kill & restart on `cam1` | OK | `state=reconnecting`, `capture_fps=0.00`, `detection_fps=0.00` for every second while disconnected (`t=0.00..18.12 s`); reconnected at `t=19.14 s` and resumed at `~31–32` FPS with zero stale EMA spike |
| HTTP HLS (`.m3u8`) | `1280x720` @ 30 fps via `http.server` (40 s post-fix) | OK (paced) | Before fix: `63.72` cap / `16.39` det FPS (`drop_delta=1252`). After fix: `28.22` cap / `23.84` det FPS (`drop_delta=157`) |
| HTTP MJPEG | `multipart/x-mixed-replace` `1280x720` | External ~13 FPS limit | App: `13.76` FPS; standalone diagnostic: producer `30.00 FPS`, raw HTTP `13.36 FPS`, `ffmpeg` `12.94 FPS`, plain `cv2.VideoCapture` `13.20 FPS` (bottle-necked outside GodsEyE) |
| Concurrent (3 x 720p30 files) | 3 x `h264_1280x720_30fps.mkv` (60 s, `t=10..60 s`) | Fair (no starvation) | Per-source `cap_fps`: `29.87 / 30.07 / 29.87`; per-source `avg_det_fps`: `14.58 / 14.51 / 14.55` (`total=43.63`); `drop_delta`: `667 / 679 / 668`; CPU `44.5%`, GPU `66.5%`, VRAM `225 MiB` |
| Concurrent (mixed RTSP + File) | 2 RTSP (`720p30`, `360p24`) + 1 File (`360p24`), 40 s | OK | All `connected` at `31.47 / 26.29 / 24.97` cap FPS and `13.35 / 13.45 / 13.43` det FPS |

## NOT Tested / Known Limits

- **1080p @ 60 fps and concurrent RTSP after Step 2**: Not re-measured after Step 2 optimizations.
- **Real hardware IP camera (LAN RTSP/ONVIF)**: Not tested against a physical PoE/Wi-Fi camera, so vendor RTSP quirks, digest-auth variations, and LAN jitter remain unverified.
- **Phone IP-camera app (e.g., IP Webcam / DroidCam MJPEG or RTSP over Wi-Fi)**: Not tested live; expected to behave like RTSP or MJPEG-over-HTTP if it exposes a direct stream URL without a web wrapper.
- **Screen capture (desktop / window / GDI / DXGI grab)**: Not implemented or accepted as a `SourceKind` (`CaptureWorker` only accepts `file`, `rtsp`, or `webcam` integer indices).
- **YouTube / web-page video URLs**: Not supported directly because OpenCV `VideoCapture` expects a raw media or playlist stream URL, not an HTML page (requires external extraction such as `yt-dlp`).
- **Physical local webcam (index `0`) in these source-coverage runs**: Not re-tested in this batch (previously verified separately under lit-room conditions in `decision.md` Entries 47–57).
