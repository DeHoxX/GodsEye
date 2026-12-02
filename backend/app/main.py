"""FastAPI application entrypoint for GodsEyE (Milestones A, B, and C)."""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes_chat import router as chat_router
from app.api.routes_events import router as events_router
from app.api.routes_health import router as health_router
from app.api.routes_modules import router as modules_router
from app.api.routes_settings import apply_runtime_settings, router as settings_router
from app.api.routes_sources import router as sources_router
from app.api.routes_streams import router as streams_router
from app.api.routes_triggers import router as triggers_router
from app.capture.manager import SourceManager
from app.config import settings
from app.db.database import Database
from app.db.models import EventRecord
from app.db.repositories import GodsEyeRepository
from app.events.bus import EventBus
from app.events.engine import CandidateEvent, EventEngine
from app.modules.registry import ModuleRegistry
from app.perception.detector import YoloByteTracker
from app.vlm.providers.factory import create_vlm_provider
from app.vlm.worker import VLMWorker

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


async def _retention_loop(repo: GodsEyeRepository, interval_sec: float = 3600.0) -> None:
    while True:
        try:
            await asyncio.sleep(interval_sec)
            stats = await repo.run_retention_purge()
            if any(stats.values()):
                logger.info("Retention purge completed: %s", stats)
        except asyncio.CancelledError:
            return
        except Exception as exc:
            logger.warning("Retention loop error: %s", exc)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize SQLite WAL DB, EventBus, EventEngine, YOLO detector, and VLMWorker."""
    settings.sample_videos_dir.mkdir(parents=True, exist_ok=True)
    settings.thumbnails_dir.mkdir(parents=True, exist_ok=True)

    db = Database()
    await db.connect()
    repo = GodsEyeRepository(db=db, thumbnails_dir=settings.thumbnails_dir)
    saved_overrides = await repo.get_settings_overrides()
    if saved_overrides:
        class _BootState:
            event_engine = None
            vlm_worker = None
        apply_runtime_settings(_BootState(), saved_overrides)

    event_bus = EventBus()
    event_engine = EventEngine()
    module_registry = ModuleRegistry(auto_discover=True)
    saved_modules = await repo.list_source_modules()
    if saved_modules:
        module_registry.load_persisted_configs(saved_modules)

    detector = YoloByteTracker()
    try:
        await asyncio.to_thread(detector.warmup)
    except Exception as exc:
        logger.warning("Detector warm-up failed (%s); continuing startup.", exc)
    manager = SourceManager(
        detector=detector,
        event_engine=event_engine,
        event_bus=event_bus,
        module_registry=module_registry,
    )
    for saved_cfg in await repo.list_sources():
        manager.restore_source(saved_cfg)
    vlm_provider = create_vlm_provider()
    vlm_worker = VLMWorker(
        provider=vlm_provider,
        source_manager=manager,
        repo=repo,
        event_bus=event_bus,
    )

    async def _handle_bus_message(kind: str, payload: dict[str, Any]) -> None:
        if kind != "candidate_event":
            return
        cand: CandidateEvent = payload["candidate"]
        jpeg_bytes: bytes | None = payload.get("jpeg_bytes")

        evidence_name: str | None = None
        if jpeg_bytes:
            evidence_name = f"ev_{cand.id}.jpg"
            target = settings.thumbnails_dir / evidence_name
            await asyncio.to_thread(target.write_bytes, jpeg_bytes)

        record = EventRecord(
            id=cand.id,
            source_id=cand.source_id,
            module_id=cand.module_id,
            event_type=cand.event_type,
            label=cand.label,
            confidence=cand.confidence,
            track_id=cand.track_id,
            object_class=cand.object_class,
            metadata=cand.metadata,
            evidence_path=evidence_name,
            evidence_url=f"/api/media/{evidence_name}" if evidence_name else None,
            evidence_kind="frame" if evidence_name else "none",
            is_ai_generated=False,
            timestamp_utc=cand.timestamp_utc,
            timestamp_ms=cand.timestamp_ms,
        )
        await repo.insert_event(record)
        await event_bus.publish("event", record.model_dump())

        if record.event_type in {
            "entered",
            "left",
            "object_stationary",
            "loitering_detected",
            "zone_intrusion",
        }:
            vlm_worker.trigger_priority_wakeup()

    event_bus.subscribe(_handle_bus_message)
    await event_bus.start()
    await vlm_worker.start()
    retention_task = asyncio.create_task(_retention_loop(repo), name="godseye-retention")

    app.state.db = db
    app.state.repo = repo
    app.state.event_bus = event_bus
    app.state.event_engine = event_engine
    app.state.module_registry = module_registry
    app.state.detector = detector
    app.state.source_manager = manager
    app.state.vlm_worker = vlm_worker

    info = detector.device_info
    logger.info(
        "GodsEyE started: model=%s device=%s (%s) fp16=%s vlm=%s",
        info["yolo_model"],
        info["device"],
        info["device_name"],
        info["fp16_enabled"],
        vlm_provider.provider_name,
    )
    try:
        yield
    finally:
        logger.info("Shutting down GodsEyE workers and database...")
        retention_task.cancel()
        await asyncio.gather(retention_task, return_exceptions=True)
        await vlm_worker.stop()
        manager.shutdown_all()
        await event_bus.stop()
        await db.close()


app = FastAPI(
    title="GodsEyE API",
    version="0.2.0",
    description="Real-time AI video-analysis platform (Milestones A, B, and C)",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health_router)
app.include_router(sources_router)
app.include_router(streams_router)
app.include_router(events_router)
app.include_router(settings_router)
app.include_router(triggers_router)
app.include_router(modules_router)
app.include_router(chat_router)
