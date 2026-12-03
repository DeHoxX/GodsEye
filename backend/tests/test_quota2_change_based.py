"""Quota 2: change-based VLM triggering tests (fake provider, no live Gemini)."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from app.capture.base import (
    AnnotatedFramePacket,
    LatestSlot,
    SourceRuntimeConfig,
    TrackDetection,
)
from app.config import settings
from app.db.database import Database
from app.db.models import EventRecord
from app.db.repositories import GodsEyeRepository
from app.events.bus import EventBus
from app.vlm.base import ProviderHealth, VLMDescriptionResult, VLMProvider
from app.vlm.worker import VLMWorker


class CountingFakeProvider(VLMProvider):
    provider_name = "fake"

    def __init__(self, *, fail_with: Exception | None = None) -> None:
        self.calls = 0
        self.fail_with = fail_with

    async def health_check(self) -> ProviderHealth:
        return ProviderHealth(
            provider="fake",
            model="fake-v1",
            status="healthy",
            detail="ok",
            key_configured=True,
        )

    async def describe_scene(self, jpeg_bytes, detector_summary, recent_events):
        self.calls += 1
        if self.fail_with is not None:
            raise self.fail_with
        return VLMDescriptionResult(
            summary="Fake scene description",
            provider="fake",
            model="fake-v1",
            confidence=0.9,
            latency_ms=1.0,
        )

    async def answer_query(self, *args, **kwargs):
        return "fake"


class FakePipeline:
    def __init__(self, source_id: str) -> None:
        self.source_id = source_id
        self.annotated_slot: LatestSlot[AnnotatedFramePacket] = LatestSlot()
        self._frame_id = 0
        self.set_person_count(0)

    def set_person_count(self, count: int) -> None:
        self._frame_id += 1
        detections = [
            TrackDetection(
                track_id=i + 1,
                class_id=0,
                class_name="person",
                confidence=0.9,
                bbox_xyxy=(10, 10, 50, 80),
            )
            for i in range(count)
        ]
        packet = AnnotatedFramePacket(
            source_id=self.source_id,
            frame_id=self._frame_id,
            captured_wall_time_ms=1_700_000_000_000 + self._frame_id * 100,
            processed_wall_time_ms=1_700_000_000_000 + self._frame_id * 100,
            jpeg_bytes=b"\xff\xd8\xff\xe0fakejpeg",
            width=640,
            height=480,
            capture_fps=30.0,
            detection_fps=15.0,
            capture_dropped_frames=0,
            inference_ran=True,
            detections=detections,
            raw_jpeg_bytes=b"\xff\xd8\xff\xe0fakejpeg",
        )
        self.annotated_slot.put(packet)


class FakeSource:
    def __init__(self, source_id: str) -> None:
        self.id = source_id
        self.enabled = True
        self.state = "connected"


class FakeSourceManager:
    def __init__(self, source_id: str) -> None:
        self.source = FakeSource(source_id)
        self.pipeline = FakePipeline(source_id)

    def list_sources(self) -> list[FakeSource]:
        return [self.source]

    def get_pipeline(self, source_id: str) -> FakePipeline | None:
        return self.pipeline if source_id == self.source.id else None


async def _make_repo(tmp_path: Path, source_id: str) -> tuple[Database, GodsEyeRepository]:
    db = Database(tmp_path / "quota2.db")
    await db.connect()
    repo = GodsEyeRepository(db)
    await repo.upsert_source(
        SourceRuntimeConfig(id=source_id, name="Cam 1", kind="file", uri="test.mp4", enabled=True)
    )
    return db, repo


def test_static_scene_calls_only_on_start_and_heartbeats(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def _run() -> None:
        monkeypatch.setattr(settings, "thumbnails_dir", tmp_path / "thumbs")
        monkeypatch.setattr(settings, "vlm_interval_sec", 0.05)
        monkeypatch.setattr(settings, "vlm_min_gap_sec", 0.25, raising=False)
        monkeypatch.setattr(settings, "vlm_heartbeat_sec", 0.50, raising=False)

        db, repo = await _make_repo(tmp_path, "src-static")
        provider = CountingFakeProvider()
        sm = FakeSourceManager("src-static")
        worker = VLMWorker(
            provider=provider,
            source_manager=sm,  # type: ignore[arg-type]
            repo=repo,
            event_bus=EventBus(),
            interval_sec=0.05,
        )
        async def _feed_static_frames() -> None:
            while True:
                await asyncio.sleep(0.04)
                sm.pipeline.set_person_count(0)

        feeder = asyncio.create_task(_feed_static_frames())
        try:
            await worker.start()
            # Over ~2.4x heartbeat_sec (1.20s): initial call (t~0) + heartbeat 1 (t~0.50) + heartbeat 2 (t~1.00).
            await asyncio.sleep(1.20)
            assert provider.calls == 3
        finally:
            feeder.cancel()
            await asyncio.gather(feeder, return_exceptions=True)
            await worker.stop()
            await db.close()

    asyncio.run(_run())


def test_person_count_change_and_min_gap_gating(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def _run() -> None:
        monkeypatch.setattr(settings, "thumbnails_dir", tmp_path / "thumbs")
        monkeypatch.setattr(settings, "vlm_interval_sec", 0.05)
        monkeypatch.setattr(settings, "vlm_min_gap_sec", 0.35, raising=False)
        monkeypatch.setattr(settings, "vlm_heartbeat_sec", 5.0, raising=False)

        db, repo = await _make_repo(tmp_path, "src-count")
        provider = CountingFakeProvider()
        sm = FakeSourceManager("src-count")
        worker = VLMWorker(
            provider=provider,
            source_manager=sm,  # type: ignore[arg-type]
            repo=repo,
            event_bus=EventBus(),
            interval_sec=0.05,
        )
        try:
            await worker.start()
            await asyncio.sleep(0.12)
            assert provider.calls == 1

            # Wait past min_gap with no change -> no extra calls.
            await asyncio.sleep(0.32)
            assert provider.calls == 1

            # Person count 0 -> 1 -> triggers 1 call.
            sm.pipeline.set_person_count(1)
            await asyncio.sleep(0.12)
            assert provider.calls == 2

            # Stay at 1 inside min_gap -> 0 extra calls.
            await asyncio.sleep(0.10)
            assert provider.calls == 2

            # Change 1 -> 2 inside min_gap -> suppressed until min_gap elapses.
            sm.pipeline.set_person_count(2)
            await asyncio.sleep(0.10)
            assert provider.calls == 2

            # After min_gap elapses -> 1 call.
            await asyncio.sleep(0.25)
            assert provider.calls == 3
        finally:
            await worker.stop()
            await db.close()

    asyncio.run(_run())


def test_new_entered_event_triggers_single_call(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def _run() -> None:
        monkeypatch.setattr(settings, "thumbnails_dir", tmp_path / "thumbs")
        monkeypatch.setattr(settings, "vlm_interval_sec", 0.05)
        monkeypatch.setattr(settings, "vlm_min_gap_sec", 0.20, raising=False)
        monkeypatch.setattr(settings, "vlm_heartbeat_sec", 5.0, raising=False)

        db, repo = await _make_repo(tmp_path, "src-event")
        provider = CountingFakeProvider()
        sm = FakeSourceManager("src-event")
        worker = VLMWorker(
            provider=provider,
            source_manager=sm,  # type: ignore[arg-type]
            repo=repo,
            event_bus=EventBus(),
            interval_sec=0.05,
        )
        async def _feed_static_frames() -> None:
            while True:
                await asyncio.sleep(0.04)
                sm.pipeline.set_person_count(0)

        feeder = asyncio.create_task(_feed_static_frames())
        try:
            await worker.start()
            await asyncio.sleep(0.30)
            assert provider.calls == 1

            await repo.insert_event(
                EventRecord(
                    id="ev-entered-1",
                    source_id="src-event",
                    module_id="presence",
                    event_type="entered",
                    label="Person entered",
                    confidence=0.95,
                    timestamp_utc="2026-01-01T00:00:01+00:00",
                    timestamp_ms=1_700_000_001_000,
                )
            )
            await asyncio.sleep(0.15)
            assert provider.calls == 2

            await asyncio.sleep(0.25)
            assert provider.calls == 2
        finally:
            feeder.cancel()
            await asyncio.gather(feeder, return_exceptions=True)
            await worker.stop()
            await db.close()

    asyncio.run(_run())


def test_failing_provider_respects_min_gap_and_does_not_crash(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def _run() -> None:
        monkeypatch.setattr(settings, "thumbnails_dir", tmp_path / "thumbs")
        monkeypatch.setattr(settings, "vlm_interval_sec", 0.05)
        monkeypatch.setattr(settings, "vlm_min_gap_sec", 0.35, raising=False)
        monkeypatch.setattr(settings, "vlm_heartbeat_sec", 5.0, raising=False)

        db, repo = await _make_repo(tmp_path, "src-fail")
        provider = CountingFakeProvider(fail_with=RuntimeError("429 Too Many Requests"))
        sm = FakeSourceManager("src-fail")
        worker = VLMWorker(
            provider=provider,
            source_manager=sm,  # type: ignore[arg-type]
            repo=repo,
            event_bus=EventBus(),
            interval_sec=0.05,
        )
        try:
            await worker.start()
            await asyncio.sleep(0.10)
            assert provider.calls == 1
            assert worker.last_error is not None
            assert worker._task is not None and not worker._task.done()

            # Change inside min_gap must not retry before min_gap.
            sm.pipeline.set_person_count(1)
            await asyncio.sleep(0.12)
            assert provider.calls == 1

            # After min_gap elapses, worker retries once and stays alive.
            await asyncio.sleep(0.30)
            assert provider.calls == 2
            assert worker._task is not None and not worker._task.done()
        finally:
            await worker.stop()
            await db.close()

    asyncio.run(_run())


def test_same_frame_id_skips_describe_scene(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def _run() -> None:
        monkeypatch.setattr(settings, "thumbnails_dir", tmp_path / "thumbs")
        monkeypatch.setattr(settings, "vlm_interval_sec", 0.05)
        monkeypatch.setattr(settings, "vlm_min_gap_sec", 0.15, raising=False)
        monkeypatch.setattr(settings, "vlm_heartbeat_sec", 0.30, raising=False)

        db, repo = await _make_repo(tmp_path, "src-same-frame")
        provider = CountingFakeProvider()
        sm = FakeSourceManager("src-same-frame")
        worker = VLMWorker(
            provider=provider,
            source_manager=sm,  # type: ignore[arg-type]
            repo=repo,
            event_bus=EventBus(),
            interval_sec=0.05,
        )
        try:
            await worker.start()
            # Frame id stays frozen at 1 across >2x heartbeat_sec: must describe only once.
            await asyncio.sleep(0.80)
            assert provider.calls == 1
        finally:
            await worker.stop()
            await db.close()

    asyncio.run(_run())
