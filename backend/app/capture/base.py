"""Core capture data structures, thread-safe latest-frame slot, and source schemas."""

from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import Any, Generic, Literal, TypeVar
from urllib.parse import urlsplit, urlunsplit

import numpy as np
from pydantic import BaseModel, Field

T = TypeVar("T")

SourceKind = Literal["webcam", "rtsp", "file"]
SourceErrorCode = Literal[
    "auth_failed",
    "stream_not_found",
    "connection_refused",
    "host_unreachable",
    "timeout",
    "decode_failed",
    "unknown",
]
STREAM_ERROR_MESSAGES: dict[SourceErrorCode, str] = {
    "auth_failed": "Wrong username or password",
    "stream_not_found": "Stream path not found on the camera",
    "connection_refused": "Camera refused the connection (is the port right?)",
    "host_unreachable": "Camera not reachable (check IP and network)",
    "timeout": "Camera did not answer in time",
    "decode_failed": "Camera is reachable but the video could not be read",
    "unknown": "Could not connect to camera stream",
}
SourceState = Literal[
    "idle",
    "connecting",
    "connected",
    "reconnecting",
    "offline",
    "stopped",
    "error",
]


def mask_uri_credentials(uri: str) -> str:
    """Redact embedded username/password from RTSP or HTTP URLs."""
    if "://" not in uri:
        return uri
    parts = urlsplit(uri)
    if parts.username is None and parts.password is None:
        return uri
    host = parts.hostname or ""
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    port = f":{parts.port}" if parts.port is not None else ""
    netloc = f"***:***@{host}{port}"
    return urlunsplit((parts.scheme, netloc, parts.path, parts.query, parts.fragment))


@dataclass(slots=True)
class FramePacket:
    """Single decoded video frame captured from a source."""

    source_id: str
    frame_id: int
    timestamp_mono: float
    wall_time_ms: int
    bgr: np.ndarray
    width: int
    height: int
    read_ms: float = 0.0


@dataclass(slots=True)
class TrackDetection:
    """Single tracked object produced by YOLO + ByteTrack."""

    track_id: int
    class_id: int
    class_name: str
    confidence: float
    bbox_xyxy: tuple[int, int, int, int]


@dataclass(slots=True)
class AnnotatedFramePacket:
    """Latest processed frame ready for WebSocket/MJPEG streaming."""

    source_id: str
    frame_id: int
    captured_wall_time_ms: int
    processed_wall_time_ms: int
    jpeg_bytes: bytes
    width: int
    height: int
    capture_fps: float
    detection_fps: float
    capture_dropped_frames: int
    inference_ran: bool
    detections: list[TrackDetection]
    raw_jpeg_bytes: bytes | None = None
    source_bgr: np.ndarray | None = None


class LatestSlot(Generic[T]):
    """Single-slot thread-safe container that always keeps only the newest item.

    Stale items are overwritten unconditionally and never queued. Consumers track
    their own ``last_seq`` so multiple readers (WebSocket, MJPEG, snapshot) can
    read independently without accumulating latency.
    """

    def __init__(self, *, track_drops: bool = True) -> None:
        self._lock = threading.Lock()
        self._cond = threading.Condition(self._lock)
        self._item: T | None = None
        self._seq: int = 0
        self._consumed_by_primary: bool = True
        self._track_drops: bool = track_drops
        self.dropped_count: int = 0

    def put(self, item: T) -> int:
        """Store the newest item, overwriting any unread previous item."""
        with self._cond:
            if self._track_drops and self._item is not None and not self._consumed_by_primary:
                self.dropped_count += 1
            self._item = item
            self._seq += 1
            self._consumed_by_primary = False
            self._cond.notify_all()
            return self._seq

    def get_latest(
        self,
        last_seq: int,
        timeout: float = 0.5,
        mark_consumed: bool = True,
    ) -> tuple[int, T] | None:
        """Wait up to ``timeout`` seconds for a sequence newer than ``last_seq``."""
        with self._cond:
            if self._seq == last_seq:
                self._cond.wait(timeout=timeout)
            if self._seq == last_seq or self._item is None:
                return None
            if mark_consumed:
                self._consumed_by_primary = True
            return self._seq, self._item

    def peek_latest(self) -> tuple[int, T] | None:
        """Return the current newest item without blocking."""
        with self._lock:
            if self._item is None:
                return None
            return self._seq, self._item

    def clear(self) -> None:
        """Reset slot contents while waking any waiting consumers."""
        with self._cond:
            self._item = None
            self._consumed_by_primary = True
            self._cond.notify_all()


class SourceCreate(BaseModel):
    """Payload to register a new video source."""

    name: str = Field(..., min_length=1, max_length=120)
    kind: SourceKind
    uri: str = Field(..., min_length=1, max_length=1024)
    enabled: bool = True
    frame_skip: int = Field(default=1, ge=1, le=30)
    target_fps: float | None = Field(default=None, gt=0.0, le=120.0)
    loop_file: bool = True


class SourceUpdate(BaseModel):
    """Partial update payload for an existing video source."""

    name: str | None = Field(default=None, min_length=1, max_length=120)
    uri: str | None = Field(default=None, min_length=1, max_length=1024)
    enabled: bool | None = None
    frame_skip: int | None = Field(default=None, ge=1, le=30)
    target_fps: float | None = Field(default=None, gt=0.0, le=120.0)
    loop_file: bool | None = None


class SourceRuntimeConfig(BaseModel):
    """Internal mutable configuration for a registered source."""

    id: str
    name: str
    kind: SourceKind
    uri: str
    enabled: bool = True
    frame_skip: int = 1
    target_fps: float | None = None
    loop_file: bool = True


class SourcePublic(BaseModel):
    """API-safe representation of a video source and live runtime status."""

    id: str
    name: str
    kind: SourceKind
    uri: str
    enabled: bool
    frame_skip: int
    target_fps: float | None
    loop_file: bool
    state: SourceState
    capture_fps: float
    detection_fps: float
    width: int | None
    height: int | None
    active_tracks: int
    dropped_frames: int
    reconnect_attempts: int
    last_error: str | None = None
    last_error_code: SourceErrorCode | None = None
    last_read_ms: float | None = None
    read_ms_p95: float | None = None
    driver_fps: float | None = None
    driver_fourcc: str | None = None
    driver_exposure: float | None = None
    driver_auto_exposure: float | None = None
    started_at: str | None = None


class HealthResponse(BaseModel):
    """Backend health and compute device capability summary."""

    status: str
    device: str
    device_name: str
    cuda_available: bool
    fp16_enabled: bool
    yolo_model: str
    torch_version: str
    active_sources: int
    total_sources: int
    vlm_status: str = "unknown"
    vlm_provider: str = "gemini"
    vlm_model: str = ""
    vlm_detail: str = ""
    vlm_key_configured: bool = False
    vlm_last_ok_at: str | None = None
    vlm_last_error: str | None = None
    extra: dict[str, Any] = Field(default_factory=dict)
