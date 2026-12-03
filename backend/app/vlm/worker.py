"""Non-blocking background VLM scene description worker."""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from collections import Counter
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING

from app.config import settings
from app.db.models import DescriptionRecord
from app.db.repositories import GodsEyeRepository
from app.events.bus import EventBus
from app.perception.overlay import encode_raw_jpeg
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
        min_gap_sec: float | None = None,
        heartbeat_sec: float | None = None,
        clock: Callable[[], float] | None = None,
        health_probe_interval_sec: float = 60.0,
        health_stale_sec: float = 120.0,
    ) -> None:
        self.provider = provider
        self.source_manager = source_manager
        self.repo = repo
        self.event_bus = event_bus
        self.interval_sec = interval_sec if interval_sec is not None else settings.vlm_interval_sec
        self.min_priority_gap_sec = min_priority_gap_sec
        self.min_gap_sec = min_gap_sec
        self.heartbeat_sec = heartbeat_sec
        self._clock: Callable[[], float] = clock or time.monotonic
        self.health_probe_interval_sec = health_probe_interval_sec
        self.health_stale_sec = health_stale_sec

        self._wakeup = asyncio.Event()
        self._task: asyncio.Task[None] | None = None
        self._health_task: asyncio.Task[None] | None = None
        self._stop_event = asyncio.Event()
        self._last_frame_by_source: dict[str, int] = {}
        self._last_run_by_source: dict[str, float] = {}
        self._last_person_count_by_source: dict[str, int] = {}
        self._seen_event_ids_by_source: dict[str, set[str]] = {}
        self.last_health: ProviderHealth | None = None
        self.last_error: str | None = None
        self._has_probed: bool = False
        self._last_probe_ok_mono: float | None = None
        self._last_probe_health: ProviderHealth | None = None
        self.vlm_last_ok_at: str | None = None
        self.vlm_last_error: str | None = None

    async def start(self) -> None:
        self._stop_event.clear()
        self.last_health = await self.provider.health_check()
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._run_loop(), name="godseye-vlm-worker")
        if self._health_task is None or self._health_task.done():
            self._health_task = asyncio.create_task(self._health_probe_loop(), name="godseye-vlm-health")

    async def stop(self) -> None:
        self._stop_event.set()
        self._wakeup.set()
        tasks = [t for t in (self._task, self._health_task) if t is not None and not t.done()]
        for t in tasks:
            t.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        self._task = None
        self._health_task = None

    def trigger_priority_wakeup(self) -> None:
        """Wake up the VLM loop asynchronously when a significant event fires."""
        self._wakeup.set()

    async def run_health_probe_once(self) -> ProviderHealth:
        """Execute one active provider health probe and update cached health state."""
        try:
            res = await asyncio.wait_for(self.provider.probe_health(), timeout=15.0)
        except Exception as exc:
            err = f"{type(exc).__name__}: {exc}"
            base = self._last_probe_health or self.last_health
            res = ProviderHealth(
                provider=base.provider if base else getattr(self.provider, "provider_name", settings.vlm_provider),
                model=base.model if base else "",
                status="unhealthy",
                detail=f"VLM probe error: {err}",
                key_configured=base.key_configured if base else False,
                last_error=err,
            )

        self._has_probed = True
        self._last_probe_health = res
        if res.status == "healthy":
            self._last_probe_ok_mono = time.monotonic()
            self.vlm_last_ok_at = datetime.now(timezone.utc).isoformat()
            self.vlm_last_error = None
        else:
            self.vlm_last_error = res.last_error or res.detail
        return self.get_cached_health()

    async def _health_probe_loop(self) -> None:
        """Periodically probe the VLM provider in the background every 60s."""
        while not self._stop_event.is_set():
            await self.run_health_probe_once()
            try:
                await asyncio.wait_for(
                    self._stop_event.wait(),
                    timeout=max(1.0, self.health_probe_interval_sec),
                )
            except asyncio.TimeoutError:
                pass

    def get_cached_health(self) -> ProviderHealth:
        """Return cached background VLM health without blocking on network calls."""
        base = self._last_probe_health or self.last_health
        provider_name = base.provider if base else getattr(self.provider, "provider_name", settings.vlm_provider)
        model_name = base.model if base else ""
        key_configured = base.key_configured if base else False
        if hasattr(self.provider, "_current_credentials"):
            try:
                api_key, live_model = self.provider._current_credentials()
                key_configured = bool(api_key)
                if live_model:
                    model_name = live_model
            except Exception:
                pass

        if not self._has_probed:
            return ProviderHealth(
                provider=provider_name,
                model=model_name,
                status="unknown",
                detail="VLM background probe has not completed yet",
                key_configured=key_configured,
                last_ok_at=self.vlm_last_ok_at,
                last_error=self.vlm_last_error,
            )

        is_fresh = (
            self._last_probe_health is not None
            and self._last_probe_health.status == "healthy"
            and self._last_probe_ok_mono is not None
            and (time.monotonic() - self._last_probe_ok_mono) <= self.health_stale_sec
        )
        if is_fresh:
            return ProviderHealth(
                provider=provider_name,
                model=model_name,
                status="healthy",
                detail=f"Last VLM probe succeeded at {self.vlm_last_ok_at}",
                key_configured=key_configured,
                last_ok_at=self.vlm_last_ok_at,
                last_error=None,
            )

        return ProviderHealth(
            provider=provider_name,
            model=model_name,
            status="unhealthy",
            detail=self.vlm_last_error or "Last VLM probe failed or exceeded 120s freshness window",
            key_configured=key_configured,
            last_ok_at=self.vlm_last_ok_at,
            last_error=self.vlm_last_error,
        )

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

        counts = dict(Counter(d.class_name for d in packet.detections))
        person_count = counts.get("person", 0)

        recent = await self.repo.query_events(source_id=source_id, limit=10)
        seen_ids = self._seen_event_ids_by_source.setdefault(source_id, set())
        trigger_events = [
            ev
            for ev in recent
            if ev.event_type in {"entered", "left", "count_changed"} and ev.id not in seen_ids
        ]

        now_mono = self._clock()
        last_attempt = self._last_run_by_source.get(source_id)
        min_gap = self.min_gap_sec if self.min_gap_sec is not None else float(settings.vlm_min_gap_sec)
        heartbeat = (
            self.heartbeat_sec if self.heartbeat_sec is not None else float(settings.vlm_heartbeat_sec)
        )

        is_first = last_attempt is None
        elapsed = (now_mono - last_attempt) if last_attempt is not None else 0.0
        is_heartbeat = (not is_first) and (elapsed >= heartbeat)
        prev_person_count = self._last_person_count_by_source.get(source_id)
        something_changed = (person_count != prev_person_count) or bool(trigger_events)

        if not (is_first or is_heartbeat or (something_changed and elapsed >= min_gap)):
            return

        health = await self.provider.health_check()
        self.last_health = health
        if health.status != "healthy":
            return

        # Record attempt timestamp and observed state before calling provider so failures also respect min_gap.
        self._last_frame_by_source[source_id] = packet.frame_id
        self._last_run_by_source[source_id] = now_mono
        self._last_person_count_by_source[source_id] = person_count
        seen_ids.update(ev.id for ev in recent)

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

        recent_dicts = [
            {
                "event_type": ev.event_type,
                "label": ev.label,
                "confidence": ev.confidence,
            }
            for ev in recent[:5]
        ]

        if packet.raw_jpeg_bytes:
            vlm_jpeg = packet.raw_jpeg_bytes
        elif packet.source_bgr is not None:
            vlm_jpeg = encode_raw_jpeg(packet.source_bgr)
        else:
            vlm_jpeg = packet.jpeg_bytes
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
        thumb_bytes = packet.jpeg_bytes or vlm_jpeg
        thumb_path.write_bytes(thumb_bytes)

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
