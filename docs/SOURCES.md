# GodsEyE Source Support Matrix

## Accepted Source Inputs

- **API (`POST /api/sources`, `backend/app/capture/manager.py`, `base.py`)**:
  - `file`: local file path (absolute or relative to repo root; must exist on disk). Uses `CAP_PROP_FPS` (or `30.0` if missing/out of range) unless `target_fps` is set; supports `loop_file`.
  - `rtsp`: URL starting with `rtsp://`, `rtsps://`, `http://`, or `https://`. Uses FFmpeg TCP transport options (`rtsp_transport;tcp|stimeout;5000000|rw_timeout;5000000`), masks credentials (`scheme://***:***@host/...`) in API responses, reconnects on drop (`[1, 2, 5, 10, 15] s` backoff), and after step 6 paces `http://`/`https://` streams at valid `CAP_PROP_FPS` when `target_fps` is unset.
  - `webcam`: non-negative integer camera index (e.g., `"0"`), opened via `CAP_DSHOW` on Windows then default backend.
- **UI (`frontend/src/pages/SourcesPage.tsx`)**: Exposes `file` ("Video File"), `rtsp` ("RTSP / IP Camera"), and `webcam` ("Local Webcam"), optional `target_fps` (`1–60`), and `loop_file` for files.

## Tested Sources (`t=10..40 s` or `t=10..60 s` steady-state averages, VLM OFF)

| Source Type | Input / Stream | Status | Cap FPS | Det FPS | Drop Delta | CPU / GPU / VRAM |
| :--- | :--- | :--- | ---: | ---: | ---: | :--- |
| File (MP4 H.264) | `640x360` @ 24 fps (`32 s`, looped) | OK | 25.40 | 25.41 | 7 | 60.5% / 43.3% / 228 MiB |
| File (MKV H.264) | `1280x720` @ 30 fps (`32 s`, looped) | OK | 29.56 | 26.33 | 79 | 66.5% / 45.3% / 230 MiB |
| File (AVI MJPEG) | `640x480` @ 25 fps (`32 s`, looped) | OK | 26.31 | 25.86 | 8 | 54.9% / 48.2% / 228 MiB |
| File (WebM VP9) | `854x480` @ 30 fps (`32 s`, looped) | OK | 30.86 | 30.30 | 50 | 51.8% / 51.3% / 243 MiB |
| File (MP4 H.264) | `1920x1080` @ 30 fps (`32 s`, looped) | OK (det bottleneck) | 28.99 | 15.18 | 364 | 52.7% / 34.2% / 242 MiB |
| File (MP4 H.264) | `1920x1080` @ 60 fps (`32 s`, looped) | OK (below src FPS) | 45.95 | 14.59 | 794 | 53.6% / 35.8% / 229 MiB |
| File (MP4 HEVC) | `1280x720` @ 30 fps (`32 s`, looped) | OK | 29.05 | 29.24 | 13 | 40.0% / 48.5% / 229 MiB |
| File (MP4 H.264) | `3840x2160` @ 30 fps (`32 s`, looped) | OK (below src FPS) | 25.29 | 6.09 | 497 | 77.1% / 31.5% / 239 MiB |
| RTSP (MediaMTX TCP) | `rtsp://127.0.0.1:8554/cam1` (`1280x720` 30 fps, 60 s) | OK | 31.95 | 26.92 | 255 | 68.4% / 45.7% / 253 MiB |
| RTSP Reconnect | 15 s publisher kill & restart on `cam1` | OK (~4 s recovery) | — | — | — | `reconnecting` at 1.0 s; `connected` 4.0 s after restart |
| RTSP Errors & Masking | `/nope` path + credentialed `rtsp://` URI | OK (`secret_in_api=False`) | — | — | — | `/api/health` 2.0–22.1 ms; password absent from logs |
| Concurrent (3 sources) | 2 RTSP (`720p30`, `360p24`) + 1 File (`360p24`), 40 s | OK (all `connected`) | 31.47 / 26.29 / 24.97 | 13.35 / 13.45 / 13.43 | — | GPU shared fairly (~40 total det FPS) |
| HTTP HLS (`.m3u8`) before fix | `1280x720` @ 30 fps via `http.server` (60 s) | Bursting >2x FPS | 63.72 | 16.39 | 1252 | 39.5% / 19.3% / 319 MiB |
| HTTP HLS (`.m3u8`) after fix | Same stream after `CAP_PROP_FPS` HTTP fix (40 s) | OK (paced) | 28.22 | 23.84 | 157 | 75.6% / 42.5% / 261 MiB |
| HTTP MJPEG | `multipart/x-mixed-replace` `1280x720` (60 s) | OK (13.8 FPS ceiling) | 13.76 | 13.97 | 8 | 36.0% / 35.1% / 321 MiB |

## NOT Tested in This Batch

- **Real hardware IP camera (LAN RTSP/ONVIF)**: Not tested against a physical PoE/Wi-Fi camera, so vendor RTSP quirks, digest-auth HTTP 401 rejections, and LAN jitter remain unverified here.
- **Phone IP-camera app (e.g., IP Webcam / DroidCam MJPEG or RTSP over Wi-Fi)**: Not tested live; expected to behave like RTSP or MJPEG-over-HTTP if it exposes a direct stream URL without a web wrapper.
- **Screen capture (desktop / window / GDI / DXGI grab)**: Not implemented or accepted as a `SourceKind` (`CaptureWorker` only accepts `file`, `rtsp`, or `webcam` integer indices).
- **YouTube / web-page video URLs**: Not supported directly because OpenCV `VideoCapture` expects a raw media or playlist stream URL, not an HTML page (requires external extraction such as `yt-dlp`).
- **Physical local webcam (index `0`) in this run**: Not re-tested in this source-coverage batch (previously verified separately under lit-room conditions in `decision.md` Entries 47–57).
