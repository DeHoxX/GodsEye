"""Non-blocking background VLM scene description worker."""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING

from app.config import settings
from app.db.models import DescriptionRecord
from app.db.repositories import GodsEyeRepository
from app.events.bus import EventBus
from app.vlm.base import AI_DISCLAIMER, DetectorSummary, ProviderHealth, VLMProvider

if TYPE_CHECKING:
    from app.capture.manager import SourceManager

logger = logging.getLogger(__name__)


class VLMWorker:
    """Async worker that describes the newest frame every ~2s and on priority events."""

    def __init__(
        self,
        *,
        provider: VLMProvider,
        source_manager: SourceManager,
        repo: GodsEyeRepository,
        event_bus: EventBus,
        interval_sec: float | None = None,
        min_priority_gap_sec: float = 1.0,
    ) -> None:
        self.provider = provider
        self.source_manager = source_manager
        self.repo = repo
        self.event_bus = event_bus
        self.interval_sec = interval_sec if interval_sec is not None else settings.vlm_interval_sec
        self.min_priority_gap_sec = min_priority_gap_sec

        self._wakeup = asyncio.Event()
        self._task: asyncio.Task[None] | None = None
        self._stop_event = asyncio.Event()
        self._last_frame_by_source: dict[str, int] = {}
        self._last_run_by_source: dict[str, float] = {}
        self.last_health: ProviderHealth | None = None
        self.last_error: str | None = None

    async def start(self) -> None:
        self._stop_event.clear()
        self.last_health = await self.provider.health_check()
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._run_loop(), name="godseye-vlm-worker")

    async def stop(self) -> None:
        self._stop_event.set()
        self._wakeup.set()
        if self._task is not None and not self._task.done():
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
        self._task = None

    def trigger_priority_wakeup(self) -> None:
        """Wake up the VLM loop asynchronously when a significant event fires."""
        self._wakeup.set()

    async def check_health(self) -> ProviderHealth:
        """Re-evaluate provider health dynamically (reflects live backend/.env edits)."""
        health = await self.provider.health_check()
        if self.last_error and health.status == "healthy":
            # Surface runtime error only if recent; keep config-based health accurate.
            pass
        self.last_health = health
        return health

    async def _describe_source_once(self, source_id: str) -> None:
        pipeline = self.source_manager.get_pipeline(source_id)
        if pipeline is None:
            return
        peek = pipeline.annotated_slot.peek_latest()
        if peek is None:
            return

        _, packet = peek
        if self._last_frame_by_source.get(source_id) == packet.frame_id:
            return

        now_mono = time.monotonic()
        if now_mono - self._last_run_by_source.get(source_id, 0.0) < self.min_priority_gap_sec:
            return

        health = await self.provider.health_check()
        self.last_health = health
        if health.status != "healthy":
            return

        self._last_frame_by_source[source_id] = packet.frame_id
        self._last_run_by_source[source_id] = now_mono

        counts = dict(Counter(d.class_name for d in packet.detections))
        summary = DetectorSummary(
            source_id=source_id,
            frame_id=packet.frame_id,
            total_tracks=len(packet.detections),
            class_counts=counts,
            tracks=[
                {
                    "track_id": d.track_id,
                    "class_name": d.class_name,
                    "confidence": round(d.confidence, 3),
                }
                for d in packet.detections
            ],
        )

        recent = await self.repo.query_events(source_id=source_id, limit=5)
        recent_dicts = [
            {
                "event_type": ev.event_type,
                "label": ev.label,
                "confidence": ev.confidence,
            }
            for ev in recent
        ]

        vlm_jpeg = packet.raw_jpeg_bytes or packet.jpeg_bytes
        try:
            result = await self.provider.describe_scene(
                vlm_jpeg,
                summary,
                recent_dicts,
            )
            self.last_error = None
        except Exception as exc:
            self.last_error = f"{type(exc).__name__}: {exc}"
            logger.warning("VLM description failed for source %s: %s", source_id, self.last_error)
            return

        desc_id = str(uuid.uuid4())
        thumb_name = f"desc_{desc_id}.jpg"
        thumb_path = Path(settings.thumbnails_dir) / thumb_name
        settings.thumbnails_dir.mkdir(parents=True, exist_ok=True)
        thumb_path.write_bytes(packet.jpeg_bytes)

        captured_ms = packet.captured_wall_time_ms if packet.captured_wall_time_ms > 0 else int(time.time() * 1000)
        ts_utc = datetime.fromtimestamp(captured_ms / 1000.0, tz=timezone.utc).isoformat()
        record = DescriptionRecord(
            id=desc_id,
            source_id=source_id,
            summary=result.summary,
            provider=result.provider,
            model=result.model,
            confidence=result.confidence,
            detector_context={
                "frame_id": packet.frame_id,
                "class_counts": counts,
                "total_tracks": len(packet.detections),
            },
            thumbnail_path=thumb_name,
            thumbnail_url=f"/api/media/{thumb_name}",
            is_ai_generated=True,
            disclaimer=result.disclaimer or AI_DISCLAIMER,
            latency_ms=result.latency_ms,
            timestamp_utc=ts_utc,
            timestamp_ms=captured_ms,
        )
        await self.repo.insert_description(record)
        await self.event_bus.publish("description", record.model_dump())

    async def _run_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                await asyncio.wait_for(self._wakeup.wait(), timeout=self.interval_sec)
            except asyncio.TimeoutError:
                pass
            self._wakeup.clear()
            if self._stop_event.is_set():
                break

            for source in self.source_manager.list_sources():
                if not source.enabled or source.state not in {"connected", "connecting"}:
                    continue
                await self._describe_source_once(source.id)
