"""Lifecycle management for video capture workers and perception pipelines."""

from __future__ import annotations

import threading
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from typing import TYPE_CHECKING

from app.capture.base import (
    SourceCreate,
    SourcePublic,
    SourceRuntimeConfig,
    SourceUpdate,
    mask_uri_credentials,
)
from app.capture.worker import CaptureWorker
from app.config import settings
from app.perception.detector import YoloByteTracker
from app.perception.pipeline import PerceptionPipeline

if TYPE_CHECKING:
    from app.events.bus import EventBus
    from app.events.engine import EventEngine
    from app.modules.registry import ModuleRegistry


@dataclass
class _ManagedSource:
    config: SourceRuntimeConfig
    capture: CaptureWorker | None = None
    pipeline: PerceptionPipeline | None = None
    started_at: str | None = None


class SourceManager:
    """Thread-safe registry managing CaptureWorker and PerceptionPipeline pairs."""

    def __init__(
        self,
        detector: YoloByteTracker,
        *,
        event_engine: EventEngine | None = None,
        event_bus: EventBus | None = None,
        module_registry: ModuleRegistry | None = None,
    ) -> None:
        self._detector = detector
        self._event_engine = event_engine
        self._event_bus = event_bus
        self._module_registry = module_registry
        self._lock = threading.RLock()
        self._sources: dict[str, _ManagedSource] = {}

    def _validate_source(self, kind: str, uri: str) -> None:
        if kind == "webcam":
            try:
                idx = int(uri)
            except ValueError as exc:
                raise ValueError("Webcam URI must be a numeric device index (e.g. '0')") from exc
            if idx < 0:
                raise ValueError("Webcam device index must be >= 0")
        elif kind == "rtsp":
            lower = uri.lower()
            if not (
                lower.startswith("rtsp://")
                or lower.startswith("rtsps://")
                or lower.startswith("http://")
                or lower.startswith("https://")
            ):
                raise ValueError("Stream URI must start with rtsp://, rtsps://, http://, or https://")
        elif kind == "file":
            p = Path(uri)
            resolved = p if p.is_absolute() else (settings.project_root / p).resolve()
            if not resolved.exists() or not resolved.is_file():
                raise ValueError(f"Video file not found: {resolved}")

    def _to_public(self, entry: _ManagedSource) -> SourcePublic:
        cfg = entry.config
        cap = entry.capture
        pipe = entry.pipeline

        dropped = 0
        if cap is not None:
            dropped += cap.latest_slot.dropped_count
        if pipe is not None:
            dropped += pipe.annotated_slot.dropped_count

        state = cap.state if cap is not None else "stopped"
        is_connected = state == "connected"
        return SourcePublic(
            id=cfg.id,
            name=cfg.name,
            kind=cfg.kind,
            uri=mask_uri_credentials(cfg.uri),
            enabled=cfg.enabled,
            frame_skip=cfg.frame_skip,
            target_fps=cfg.target_fps,
            loop_file=cfg.loop_file,
            state=state,
            capture_fps=round(cap.capture_fps, 2) if (cap is not None and is_connected) else 0.0,
            detection_fps=round(pipe.detection_fps, 2) if (pipe is not None and is_connected) else 0.0,
            width=cap.width if cap is not None else None,
            height=cap.height if cap is not None else None,
            active_tracks=pipe.active_tracks if (pipe is not None and is_connected) else 0,
            dropped_frames=dropped if is_connected else 0,
            reconnect_attempts=cap.reconnect_attempts if cap is not None else 0,
            last_error=cap.last_error if cap is not None else None,
            last_error_code=getattr(cap, "last_error_code", None) if cap is not None else None,
            last_read_ms=cap.last_read_ms if cap is not None else None,
            read_ms_p95=cap.read_ms_p95 if cap is not None else None,
            driver_fps=cap.driver_fps if (cap is not None and is_connected and cfg.kind == "webcam") else None,
            driver_fourcc=cap.driver_fourcc if (cap is not None and is_connected and cfg.kind == "webcam") else None,
            driver_exposure=cap.driver_exposure if (cap is not None and is_connected and cfg.kind == "webcam") else None,
            driver_auto_exposure=cap.driver_auto_exposure if (cap is not None and is_connected and cfg.kind == "webcam") else None,
            started_at=entry.started_at if (cap is not None and state != "stopped") else None,
        )

    def _start_workers_locked(self, entry: _ManagedSource) -> None:
        self._stop_workers_locked(entry)
        started_ms = int(time.time() * 1000)
        entry.started_at = (
            datetime.fromtimestamp(started_ms / 1000.0, tz=timezone.utc)
            .isoformat(timespec="milliseconds")
            .replace("+00:00", "Z")
        )
        capture = CaptureWorker(entry.config)
        pipeline = PerceptionPipeline(
            entry.config,
            capture,
            self._detector,
            event_engine=self._event_engine,
            event_bus=self._event_bus,
            module_registry=self._module_registry,
        )
        entry.capture = capture
        entry.pipeline = pipeline
        pipeline.start()
        capture.start()

    def _stop_workers_locked(self, entry: _ManagedSource) -> None:
        entry.started_at = None
        if entry.pipeline is not None:
            entry.pipeline.stop()
            entry.pipeline = None
        if entry.capture is not None:
            entry.capture.stop()
            entry.capture = None
        if self._event_engine is not None:
            self._event_engine.reset_source(entry.config.id)
        if self._module_registry is not None:
            self._module_registry.reset_source(entry.config.id)

    def list_sources(self) -> list[SourcePublic]:
        with self._lock:
            return [self._to_public(item) for item in self._sources.values()]

    def has_source(self, source_id: str) -> bool:
        with self._lock:
            return source_id in self._sources

    def create_source(self, payload: SourceCreate) -> SourcePublic:
        self._validate_source(payload.kind, payload.uri)
        source_id = str(uuid.uuid4())
        cfg = SourceRuntimeConfig(
            id=source_id,
            name=payload.name,
            kind=payload.kind,
            uri=payload.uri,
            enabled=payload.enabled,
            frame_skip=payload.frame_skip,
            target_fps=payload.target_fps,
            loop_file=payload.loop_file,
        )
        normalized_uri = payload.uri.strip()
        entry = _ManagedSource(config=cfg)
        with self._lock:
            if payload.kind == "webcam" and normalized_uri == "0":
                for existing in self._sources.values():
                    if existing.config.kind == "webcam" and existing.config.uri.strip() == "0":
                        if payload.enabled and (existing.capture is None or not existing.config.enabled):
                            existing.config.enabled = True
                            self._start_workers_locked(existing)
                        return self._to_public(existing)
            self._sources[source_id] = entry
            if cfg.enabled:
                self._start_workers_locked(entry)
            return self._to_public(entry)

    def restore_source(self, cfg: SourceRuntimeConfig) -> SourcePublic:
        """Register a persisted source in stopped state without starting capture."""
        restored = SourceRuntimeConfig(
            id=cfg.id,
            name=cfg.name,
            kind=cfg.kind,
            uri=cfg.uri,
            enabled=False,
            frame_skip=cfg.frame_skip,
            target_fps=cfg.target_fps,
            loop_file=cfg.loop_file,
        )
        entry = _ManagedSource(config=restored)
        with self._lock:
            self._sources[restored.id] = entry
            return self._to_public(entry)

    def update_source(self, source_id: str, payload: SourceUpdate) -> SourcePublic | None:
        with self._lock:
            entry = self._sources.get(source_id)
            if entry is None:
                return None

            cfg = entry.config
            new_uri = payload.uri if payload.uri is not None else cfg.uri
            if payload.uri is not None:
                self._validate_source(cfg.kind, new_uri)

            restart_needed = payload.uri is not None or (
                payload.target_fps is not None and payload.target_fps != cfg.target_fps
            )
            if payload.name is not None:
                cfg.name = payload.name
            if payload.uri is not None:
                cfg.uri = payload.uri
            if payload.frame_skip is not None:
                cfg.frame_skip = payload.frame_skip
            if payload.target_fps is not None:
                cfg.target_fps = payload.target_fps
            if payload.loop_file is not None:
                cfg.loop_file = payload.loop_file

            if payload.enabled is not None:
                cfg.enabled = payload.enabled
                if cfg.enabled and (entry.capture is None or restart_needed):
                    self._start_workers_locked(entry)
                elif not cfg.enabled:
                    self._stop_workers_locked(entry)
            elif restart_needed and cfg.enabled:
                self._start_workers_locked(entry)

            return self._to_public(entry)

    def delete_source(self, source_id: str) -> bool:
        with self._lock:
            entry = self._sources.pop(source_id, None)
            if entry is None:
                return False
            self._stop_workers_locked(entry)
            return True

    def start_source(self, source_id: str) -> SourcePublic | None:
        with self._lock:
            entry = self._sources.get(source_id)
            if entry is None:
                return None
            entry.config.enabled = True
            self._start_workers_locked(entry)
            return self._to_public(entry)

    def stop_source(self, source_id: str) -> SourcePublic | None:
        with self._lock:
            entry = self._sources.get(source_id)
            if entry is None:
                return None
            entry.config.enabled = False
            self._stop_workers_locked(entry)
            return self._to_public(entry)

    def get_pipeline(self, source_id: str) -> PerceptionPipeline | None:
        with self._lock:
            entry = self._sources.get(source_id)
            return entry.pipeline if entry is not None else None

    def get_worker(self, source_id: str) -> CaptureWorker | None:
        with self._lock:
            entry = self._sources.get(source_id)
            return entry.capture if entry is not None else None

    def get_config(self, source_id: str) -> SourceRuntimeConfig | None:
        with self._lock:
            entry = self._sources.get(source_id)
            return entry.config if entry is not None else None

    def active_count(self) -> int:
        with self._lock:
            return sum(
                1
                for e in self._sources.values()
                if e.capture is not None and e.capture.state in {"connecting", "connected", "reconnecting"}
            )

    def total_count(self) -> int:
        with self._lock:
            return len(self._sources)

    def shutdown_all(self) -> None:
        with self._lock:
            for entry in self._sources.values():
                self._stop_workers_locked(entry)
