"""Dedicated capture thread per source with latest-frame-only slot and auto-reconnect."""

from __future__ import annotations

import logging
import math
import os
import sys
import threading
import time
from collections import deque
from pathlib import Path

import cv2

from app.capture.base import (
    FramePacket,
    LatestSlot,
    SourceErrorCode,
    SourceRuntimeConfig,
    SourceState,
    mask_uri_credentials,
)
from app.config import settings

logger = logging.getLogger(__name__)


class CaptureWorker:
    """Reads frames from webcam, RTSP, or local video file on a dedicated thread.

    Only the newest frame is retained in ``latest_slot``; unread frames are
    overwritten immediately so capture latency never accumulates.
    """

    def __init__(self, config: SourceRuntimeConfig) -> None:
        self.config = config
        self.latest_slot: LatestSlot[FramePacket] = LatestSlot()

        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._state_lock = threading.Lock()

        self.state: SourceState = "idle"
        self.capture_fps: float = 0.0
        self.width: int | None = None
        self.height: int | None = None
        self.reconnect_attempts: int = 0
        self.last_error: str | None = None
        self.last_error_code: SourceErrorCode | None = None
        self.last_read_ms: float | None = None
        self._read_ms_window: deque[float] = deque(maxlen=100)
        self._last_slow_read_warn_ts: float = 0.0
        self._frame_counter: int = 0
        self.driver_fps: float | None = None
        self.driver_fourcc: str | None = None
        self.driver_exposure: float | None = None
        self.driver_auto_exposure: float | None = None

    @property
    def read_ms_p95(self) -> float | None:
        """Return the 95th percentile of the last 100 cap.read() durations in ms."""
        with self._state_lock:
            samples = list(self._read_ms_window)
        if not samples:
            return None
        samples.sort()
        idx = min(len(samples) - 1, int(round(0.95 * (len(samples) - 1))))
        return round(samples[idx], 2)

    def start(self) -> None:
        """Start the background capture thread if not already running."""
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._set_state("connecting")
        self._thread = threading.Thread(
            target=self._run_loop,
            name=f"capture-{self.config.id[:8]}",
            daemon=True,
        )
        self._thread.start()

    def stop(self, timeout: float = 3.0) -> None:
        """Signal the capture thread to stop and wait briefly for exit."""
        self._stop_event.set()
        self.latest_slot.clear()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=timeout)
        self._thread = None
        self._set_state("stopped")

    def _set_state(
        self,
        state: SourceState,
        error: str | None = None,
        error_code: SourceErrorCode | None = None,
    ) -> None:
        with self._state_lock:
            self.state = state
            self.last_error = error
            self.last_error_code = error_code
            if state != "connected":
                self.capture_fps = 0.0
                self.driver_fps = None
                self.driver_fourcc = None
                self.driver_exposure = None
                self.driver_auto_exposure = None

    def _resolve_file_path(self, uri: str) -> Path:
        candidate = Path(uri)
        if candidate.is_absolute():
            return candidate
        return (settings.project_root / candidate).resolve()

    @staticmethod
    def _decode_fourcc(raw_value: float) -> str | None:
        if math.isnan(raw_value) or raw_value <= 0:
            return None
        iv = int(raw_value)
        chars = "".join(chr((iv >> (8 * i)) & 0xFF) for i in range(4))
        if all(32 <= ord(c) < 127 for c in chars):
            return chars
        return str(iv)

    @staticmethod
    def _safe_prop_float(cap: cv2.VideoCapture, prop_id: int) -> float | None:
        try:
            val = float(cap.get(prop_id))
        except Exception:
            return None
        if math.isnan(val) or math.isinf(val):
            return None
        return val

    def _refresh_driver_props(self, cap: cv2.VideoCapture) -> None:
        """Read raw webcam driver CAP_PROP_* values without mutating camera settings."""
        if self.config.kind != "webcam":
            return
        fps_val = self._safe_prop_float(cap, cv2.CAP_PROP_FPS)
        fourcc_raw = self._safe_prop_float(cap, cv2.CAP_PROP_FOURCC)
        exp_val = self._safe_prop_float(cap, cv2.CAP_PROP_EXPOSURE)
        ae_val = self._safe_prop_float(cap, cv2.CAP_PROP_AUTO_EXPOSURE)
        with self._state_lock:
            self.driver_fps = fps_val
            self.driver_fourcc = (
                self._decode_fourcc(fourcc_raw) if fourcc_raw is not None else None
            )
            self.driver_exposure = exp_val
            self.driver_auto_exposure = ae_val

    @staticmethod
    def _read_native_fps(cap: cv2.VideoCapture) -> float | None:
        """Return capture FPS when within a sane range (0 < fps <= 120)."""
        native_fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
        if 0.0 < native_fps <= 120.0:
            return native_fps
        return None

    def _open_capture(self) -> tuple[cv2.VideoCapture | None, float, str | None]:
        kind = self.config.kind
        uri = self.config.uri

        if kind == "file":
            file_path = self._resolve_file_path(uri)
            if not file_path.exists():
                return None, 0.0, f"Video file not found: {file_path}"
            cap = cv2.VideoCapture(str(file_path))
            if not cap.isOpened():
                cap.release()
                return None, 0.0, f"OpenCV could not open video file: {file_path}"
            fps = self.config.target_fps or (self._read_native_fps(cap) or 30.0)
            return cap, fps, None

        if kind == "webcam":
            try:
                index = int(uri)
            except ValueError:
                return None, 0.0, f"Invalid webcam index: {uri!r}"

            cap: cv2.VideoCapture | None = None
            if sys.platform.startswith("win"):
                cap = cv2.VideoCapture(index, cv2.CAP_DSHOW)
                if not cap.isOpened():
                    cap.release()
                    cap = None
            if cap is None:
                cap = cv2.VideoCapture(index)
            if not cap.isOpened():
                cap.release()
                return None, 0.0, f"Could not open webcam index {index}"
            cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
            fps = self.config.target_fps or 0.0
            return cap, fps, None

        # RTSP / network stream
        if "OPENCV_FFMPEG_CAPTURE_OPTIONS" not in os.environ:
            os.environ["OPENCV_FFMPEG_CAPTURE_OPTIONS"] = (
                "rtsp_transport;tcp|stimeout;5000000|rw_timeout;5000000"
            )
        cap = cv2.VideoCapture(uri, cv2.CAP_FFMPEG)
        if not cap.isOpened():
            cap.release()
            cap = cv2.VideoCapture(uri)
        if not cap.isOpened():
            cap.release()
            return None, 0.0, "Could not connect to RTSP stream"
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        fps = self.config.target_fps or 0.0
        # HTTP/HLS streams buffer segmented chunks and burst above real-time unless paced.
        if fps <= 0.0 and uri.lower().startswith(("http://", "https://")):
            fps = self._read_native_fps(cap) or 0.0
        return cap, fps, None

    def _backoff_wait(self, attempt_index: int) -> None:
        delays = settings.rtsp_reconnect_delays
        delay = delays[min(attempt_index, len(delays) - 1)] if delays else 2.0
        self._stop_event.wait(timeout=delay)

    def _run_loop(self) -> None:
        backoff_idx = 0
        while not self._stop_event.is_set():
            cap, target_fps, err = self._open_capture()
            if cap is None:
                if self.config.kind == "file":
                    self._set_state("error", err)
                    logger.warning("Source %s file open failed: %s", self.config.id, err)
                    return
                self.reconnect_attempts += 1
                self._set_state("reconnecting", err)
                logger.warning(
                    "Source %s connection failed (attempt %d): %s",
                    self.config.id,
                    self.reconnect_attempts,
                    err,
                )
                self._backoff_wait(backoff_idx)
                backoff_idx += 1
                continue

            backoff_idx = 0
            self._set_state("connected", None)
            last_driver_refresh = time.monotonic()
            if self.config.kind == "webcam":
                self._refresh_driver_props(cap)
            logger.info(
                "Source %s connected (%s)",
                self.config.id,
                mask_uri_credentials(self.config.uri),
            )
            frame_interval = (1.0 / target_fps) if target_fps > 0.0 else 0.0
            next_due: float | None = None
            emit_window: deque[float] = deque()
            last_emit_ts: float | None = None

            trace_fp = None
            trace_t0 = time.perf_counter()
            trace_prev_t: float | None = None
            if os.environ.get("GODSEYE_CAPTURE_TRACE") == "1":
                run_tag = os.environ.get("GODSEYE_CAPTURE_TRACE_RUN", "run")
                trace_path = settings.test_outputs_dir / "fpsdiag" / f"trace_{run_tag}.csv"
                trace_path.parent.mkdir(parents=True, exist_ok=True)
                trace_fp = trace_path.open("w", encoding="utf-8", buffering=1)
                trace_fp.write("frame_idx,t_rel_s,write_wall_ms,read_ms,dt_ms\n")

            try:
                while not self._stop_event.is_set():
                    read_t0 = time.perf_counter()
                    ok, frame = cap.read()
                    read_t1 = time.perf_counter()
                    read_ms = (read_t1 - read_t0) * 1000.0
                    with self._state_lock:
                        self.last_read_ms = round(read_ms, 2)
                        self._read_ms_window.append(read_ms)
                    if self.config.kind == "webcam" and read_ms > 500.0:
                        now_warn = time.monotonic()
                        if now_warn - self._last_slow_read_warn_ts >= 10.0:
                            self._last_slow_read_warn_ts = now_warn
                            logger.warning(
                                "Slow cap.read() on source %s: %.1f ms (frame #%d)",
                                self.config.id,
                                read_ms,
                                self._frame_counter + 1,
                            )
                    if not ok or frame is None:
                        if self.config.kind == "file":
                            if self.config.loop_file:
                                cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                                ok_loop, frame_loop = cap.read()
                                if ok_loop and frame_loop is not None:
                                    frame = frame_loop
                                else:
                                    # Reopen file if backend codec does not seek cleanly.
                                    break
                            else:
                                self._set_state("stopped", None)
                                return
                        else:
                            self.reconnect_attempts += 1
                            self._set_state("reconnecting", "Stream read failed; reconnecting")
                            logger.warning(
                                "Source %s dropped stream; reconnecting (attempt %d)",
                                self.config.id,
                                self.reconnect_attempts,
                            )
                            break

                    now_mono = time.monotonic()
                    if frame_interval > 0.0:
                        if next_due is None:
                            next_due = now_mono
                        sleep_for = next_due - now_mono
                        if sleep_for > 0.0:
                            if self._stop_event.wait(timeout=sleep_for):
                                return
                            now_mono = time.monotonic()

                        # Cap sliding 1.0s window to <= ceil(source_fps) + 1 frames.
                        max_frames_1s = max(2, int(math.ceil(target_fps)) + 1)
                        while emit_window and (now_mono - emit_window[0]) >= 1.0:
                            emit_window.popleft()
                        while len(emit_window) >= max_frames_1s:
                            window_wait = (emit_window[0] + 1.0) - now_mono
                            if window_wait > 0.0:
                                if self._stop_event.wait(timeout=window_wait):
                                    return
                                now_mono = time.monotonic()
                            while emit_window and (now_mono - emit_window[0]) >= 1.0:
                                emit_window.popleft()

                        # Advance without catch-up bursts after slow reads, stalls, or loop seeks.
                        next_due = next_due + frame_interval
                        if next_due < now_mono + 0.5 * frame_interval:
                            next_due = now_mono + frame_interval
                        emit_window.append(now_mono)

                    self._frame_counter += 1
                    h, w = frame.shape[:2]
                    self.width = w
                    self.height = h

                    if last_emit_ts is not None:
                        dt = now_mono - last_emit_ts
                        if dt > 0.0:
                            inst_fps = 1.0 / dt
                            self.capture_fps = (
                                inst_fps
                                if self.capture_fps == 0.0
                                else (0.85 * self.capture_fps + 0.15 * inst_fps)
                            )
                    last_emit_ts = now_mono
                    if self.config.kind == "webcam" and (now_mono - last_driver_refresh) >= 30.0:
                        self._refresh_driver_props(cap)
                        last_driver_refresh = now_mono

                    packet = FramePacket(
                        source_id=self.config.id,
                        frame_id=self._frame_counter,
                        timestamp_mono=now_mono,
                        wall_time_ms=int(time.time() * 1000),
                        bgr=frame,
                        width=w,
                        height=h,
                        read_ms=read_ms,
                    )
                    self.latest_slot.put(packet)
                    if trace_fp is not None:
                        dt_ms = ((read_t1 - trace_prev_t) * 1000.0) if trace_prev_t is not None else 0.0
                        trace_prev_t = read_t1
                        trace_fp.write(
                            f"{self._frame_counter},{read_t1 - trace_t0:.4f},{int(time.time() * 1000)},{read_ms:.3f},{dt_ms:.3f}\n"
                        )
            finally:
                if trace_fp is not None:
                    trace_fp.close()
                cap.release()

            if not self._stop_event.is_set() and self.config.kind != "file":
                self._backoff_wait(backoff_idx)
                backoff_idx += 1
