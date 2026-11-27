"""Auto-discovery registry and thread-safe per-source module evaluator."""

from __future__ import annotations

import importlib
import inspect
import logging
import pkgutil
import threading
from datetime import datetime, timezone
from typing import Any

import app.modules as modules_pkg
from app.capture.base import FramePacket, TrackDetection
from app.db.models import ModuleDescriptor, SourceModuleState
from app.events.engine import CandidateEvent
from app.modules.base import DetectionModule, ModuleContext

logger = logging.getLogger(__name__)


class ModuleRegistry:
    """Discovers DetectionModule implementations and runs enabled modules per source."""

    def __init__(self, *, auto_discover: bool = True) -> None:
        self._lock = threading.RLock()
        self._modules: dict[str, DetectionModule] = {}
        # source_id -> module_id -> SourceModuleState
        self._source_configs: dict[str, dict[str, SourceModuleState]] = {}
        if auto_discover:
            self.discover()

    def discover(self) -> list[str]:
        """Import every module in ``app.modules`` and register DetectionModule subclasses."""
        for module_info in pkgutil.iter_modules(modules_pkg.__path__):
            name = module_info.name
            if name in {"__init__", "base", "registry"} or name.startswith("_"):
                continue
            mod = importlib.import_module(f"app.modules.{name}")
            for _, obj in inspect.getmembers(mod, inspect.isclass):
                if (
                    issubclass(obj, DetectionModule)
                    and obj is not DetectionModule
                    and getattr(obj, "module_id", "")
                ):
                    instance = obj()
                    with self._lock:
                        self._modules[instance.module_id] = instance
        logger.info("Discovered detection modules: %s", sorted(self._modules.keys()))
        return sorted(self._modules.keys())

    def get_module(self, module_id: str) -> DetectionModule | None:
        with self._lock:
            return self._modules.get(module_id)

    def load_persisted_configs(self, rows: list[SourceModuleState]) -> None:
        with self._lock:
            for row in rows:
                mod = self._modules.get(row.module_id)
                if mod is None:
                    continue
                try:
                    clean_cfg = mod.validate_config(row.config)
                except Exception:
                    clean_cfg = dict(mod.default_config)
                self._source_configs.setdefault(row.source_id, {})[row.module_id] = SourceModuleState(
                    source_id=row.source_id,
                    module_id=row.module_id,
                    enabled=row.enabled,
                    config=clean_cfg,
                    updated_at=row.updated_at,
                )

    def set_source_module(
        self,
        *,
        source_id: str,
        module_id: str,
        enabled: bool,
        config: dict[str, Any] | None = None,
    ) -> SourceModuleState:
        with self._lock:
            mod = self._modules.get(module_id)
            if mod is None:
                raise KeyError(f"Unknown module: {module_id}")
            clean_cfg = mod.validate_config(config)
            mod.reset_source(source_id)
            state = SourceModuleState(
                source_id=source_id,
                module_id=module_id,
                enabled=enabled,
                config=clean_cfg,
                updated_at=datetime.now(timezone.utc).isoformat(),
            )
            self._source_configs.setdefault(source_id, {})[module_id] = state
            return state

    def reset_source(self, source_id: str) -> None:
        with self._lock:
            for mod in self._modules.values():
                mod.reset_source(source_id)

    def list_descriptors(self) -> list[ModuleDescriptor]:
        with self._lock:
            descriptors: list[ModuleDescriptor] = []
            for module_id in sorted(self._modules.keys()):
                mod = self._modules[module_id]
                configs: list[SourceModuleState] = []
                for src_map in self._source_configs.values():
                    if module_id in src_map:
                        configs.append(src_map[module_id])
                descriptors.append(
                    ModuleDescriptor(
                        module_id=mod.module_id,
                        name=mod.name,
                        description=mod.description,
                        event_types=list(mod.event_types),
                        config_schema=dict(mod.config_schema),
                        default_config=dict(mod.default_config),
                        source_configs=configs,
                    )
                )
            return descriptors

    def get_active_zones(self, source_id: str) -> list[list[list[float]]]:
        """Return enabled zone_intrusion polygons for optional live stream overlay."""
        with self._lock:
            src_map = self._source_configs.get(source_id)
            if not src_map:
                return []
            state = src_map.get("zone_intrusion")
            if state is None or not state.enabled:
                return []
            poly = state.config.get("polygon")
            if isinstance(poly, list) and len(poly) >= 3:
                return [poly]
            return []

    def evaluate_frame(
        self,
        packet: FramePacket,
        detections: list[TrackDetection],
    ) -> list[CandidateEvent]:
        """Run every enabled module configured for ``packet.source_id``."""
        with self._lock:
            src_map = self._source_configs.get(packet.source_id)
            if not src_map:
                return []
            active_pairs = [
                (self._modules[mid], state.config)
                for mid, state in src_map.items()
                if state.enabled and mid in self._modules
            ]

        if not active_pairs:
            return []

        events: list[CandidateEvent] = []
        for mod, cfg in active_pairs:
            ctx = ModuleContext(
                source_id=packet.source_id,
                frame_id=packet.frame_id,
                wall_time_ms=packet.wall_time_ms,
                timestamp_mono=packet.timestamp_mono,
                width=packet.width,
                height=packet.height,
                detections=detections,
                config=cfg,
            )
            try:
                events.extend(mod.evaluate(ctx))
            except Exception as exc:  # pragma: no cover - isolate failing module
                logger.exception(
                    "Module %s failed on source %s: %s",
                    mod.module_id,
                    packet.source_id,
                    exc,
                )
        return events
