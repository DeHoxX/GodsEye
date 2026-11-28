"""Milestone B and C tests: SQLite WAL/FTS5, EventEngine, retention, and mocked VLM."""

from __future__ import annotations

import asyncio
import time
from pathlib import Path

import numpy as np

from app.capture.base import FramePacket, SourceRuntimeConfig, TrackDetection
from app.db.database import Database
from app.db.models import DescriptionRecord, EventRecord
from app.db.repositories import GodsEyeRepository, save_jpeg_evidence
from app.events.engine import EventEngine
from app.vlm.base import DetectorSummary, ProviderHealth, VLMDescriptionResult, VLMProvider
from app.vlm.providers.factory import create_vlm_provider


def test_sqlite_wal_schema_and_fts5_and_retention(tmp_path: Path) -> None:
    async def _run() -> None:
        db = Database(db_path=tmp_path / "test_bc.db")
        await db.connect()
        try:
            async with db.conn.execute("PRAGMA journal_mode;") as cur:
                mode_row = await cur.fetchone()
            assert mode_row is not None and mode_row[0].lower() == "wal"

            async with db.conn.execute(
                "SELECT name FROM sqlite_master WHERE type IN ('table', 'view')"
            ) as cur:
                tables = {row[0] for row in await cur.fetchall()}

            for expected in {
                "sources",
                "events",
                "descriptions",
                "source_modules",
                "trigger_rules",
                "app_settings",
                "events_fts",
                "descriptions_fts",
            }:
                assert expected in tables, f"Missing SQLite table {expected}"

            repo = GodsEyeRepository(db=db, thumbnails_dir=tmp_path / "thumbs")
            src = SourceRuntimeConfig(id="src-1", name="Cam 1", kind="file", uri="dummy.mp4")
            await repo.upsert_source(src)

            now_ms = int(time.time() * 1000)
            old_ms = now_ms - (10 * 86_400 * 1000)  # 10 days ago
            frame = np.zeros((240, 320, 3), dtype=np.uint8)
            old_thumb = save_jpeg_evidence(frame, "ev_old.jpg", repo.thumbnails_dir)
            new_thumb = save_jpeg_evidence(frame, "ev_new.jpg", repo.thumbnails_dir)
            assert old_thumb and new_thumb

            await repo.insert_event(
                EventRecord(
                    id="ev-old",
                    source_id="src-1",
                    module_id="core.event_engine",
                    event_type="entered",
                    label="person #1 entered scene",
                    confidence=0.91,
                    track_id=1,
                    object_class="person",
                    evidence_path=old_thumb,
                    timestamp_utc="2026-01-01T00:00:00+00:00",
                    timestamp_ms=old_ms,
                )
            )
            await repo.insert_event(
                EventRecord(
                    id="ev-new",
                    source_id="src-1",
                    module_id="core.event_engine",
                    event_type="entered",
                    label="person #2 entered scene",
                    confidence=0.95,
                    track_id=2,
                    object_class="person",
                    evidence_path=new_thumb,
                    timestamp_utc="2026-11-27T00:00:00+00:00",
                    timestamp_ms=now_ms,
                )
            )
            await repo.insert_description(
                DescriptionRecord(
                    id="desc-old",
                    source_id="src-1",
                    summary="Old hallway description",
                    provider="gemini",
                    model="gemini-test",
                    is_ai_generated=True,
                    timestamp_utc="2026-01-01T00:00:00+00:00",
                    timestamp_ms=old_ms,
                )
            )

            fts_hits = await repo.query_events(q="person")
            assert len(fts_hits) == 2

            purge_stats = await repo.run_retention_purge(
                retention_days=7,
                max_storage_mb=100,
                now_ms=now_ms,
            )
            assert purge_stats["deleted_events"] == 1
            assert purge_stats["deleted_descriptions"] == 1
            assert purge_stats["deleted_files"] == 1
            assert not (repo.thumbnails_dir / old_thumb).exists()
            assert (repo.thumbnails_dir / new_thumb).exists()

            remaining = await repo.query_events(q="person")
            assert [e.id for e in remaining] == ["ev-new"]
        finally:
            await db.close()

    asyncio.run(_run())


def test_event_engine_stationary_and_lifecycle() -> None:
    engine = EventEngine(
        confirm_hits=3,
        disappear_grace_sec=1.0,
        stationary_seconds=5.0,
        stationary_iou_threshold=0.85,
    )
    frame = np.zeros((240, 320, 3), dtype=np.uint8)
    det_bag = [
        TrackDetection(
            track_id=7,
            class_id=24,
            class_name="backpack",
            confidence=0.88,
            bbox_xyxy=(100, 100, 160, 180),
        )
    ]

    # Frames 1 & 2 build consecutive hits; Frame 3 confirms entry and count change
    ev1 = engine.process_detections(
        FramePacket("s1", 1, 1.0, 1000, frame, 320, 240), det_bag, now_mono=1.0
    )
    assert ev1 == []
    ev1b = engine.process_detections(
        FramePacket("s1", 2, 1.2, 1200, frame, 320, 240), det_bag, now_mono=1.2
    )
    assert ev1b == []

    ev2 = engine.process_detections(
        FramePacket("s1", 3, 1.5, 1500, frame, 320, 240), det_bag, now_mono=1.5
    )
    types_2 = {e.event_type for e in ev2}
    assert {"entered", "count_changed"}.issubset(types_2)

    # Unmoved at +5.2s triggers object_stationary once
    ev3 = engine.process_detections(
        FramePacket("s1", 3, 6.8, 6800, frame, 320, 240), det_bag, now_mono=6.8
    )
    assert [e.event_type for e in ev3] == ["object_stationary"]

    # Repeated stationary frame does not duplicate while still unmoved
    ev4 = engine.process_detections(
        FramePacket("s1", 4, 8.0, 8000, frame, 320, 240), det_bag, now_mono=8.0
    )
    assert ev4 == []

    # Disappears for > grace triggers left + count_changed
    ev5 = engine.process_detections(
        FramePacket("s1", 5, 9.5, 9500, frame, 320, 240), [], now_mono=9.5
    )
    assert {"left", "count_changed"}.issubset({e.event_type for e in ev5})


def test_vlm_provider_factory_creates_all_adapters() -> None:
    assert create_vlm_provider("gemini").provider_name == "gemini"
    assert create_vlm_provider("claude").provider_name == "claude"
    assert create_vlm_provider("qwen_local").provider_name == "qwen_local"


class SlowMockVLM(VLMProvider):
    provider_name = "mock_slow"

    async def describe_scene(
        self,
        frame_jpeg: bytes,
        detector_summary: DetectorSummary,
        recent_events: list[dict],
    ) -> VLMDescriptionResult:
        await asyncio.sleep(5.0)
        return VLMDescriptionResult(
            summary="Mocked 5s scene description.",
            provider=self.provider_name,
            model="mock-5s",
            latency_ms=5000,
        )

    async def health_check(self) -> ProviderHealth:
        return ProviderHealth(
            provider=self.provider_name,
            model="mock-5s",
            status="healthy",
            detail="Mock ready",
        )


def test_green_overlay_palette_constants() -> None:
    from app.perception.overlay import BOX_COLOR_BGR, TRACK_ID_COLOR_BGR

    # #10B981 -> BGR (129, 185, 16); #A3E635 -> BGR (53, 230, 163)
    assert BOX_COLOR_BGR == (129, 185, 16)
    assert TRACK_ID_COLOR_BGR == (53, 230, 163)


def test_settings_and_triggers_endpoints(tmp_path: Path, monkeypatch) -> None:
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.api.routes_settings import router as settings_router
    from app.api.routes_triggers import router as triggers_router
    from app.config import settings as app_cfg
    from app.db.database import Database
    from app.db.repositories import GodsEyeRepository

    monkeypatch.setattr(app_cfg, "thumbnails_dir", tmp_path / "thumbs")
    monkeypatch.setattr(app_cfg, "db_path", tmp_path / "test_settings.db")

    async def _run() -> None:
        db = Database(db_path=tmp_path / "test_settings.db")
        await db.connect()
        repo = GodsEyeRepository(db=db, thumbnails_dir=tmp_path / "thumbs")
        app = FastAPI()
        app.state.repo = repo
        app.state.event_engine = EventEngine()
        app.state.vlm_worker = None
        app.include_router(settings_router)
        app.include_router(triggers_router)

        with TestClient(app) as client:
            r_get = client.get("/api/settings")
            assert r_get.status_code == 200
            body = r_get.json()
            assert "gemini_api_key_configured" in body
            assert "gemini_api_key" not in body

            r_patch = client.patch("/api/settings", json={"retention_days": 14, "yolo_conf": 0.45})
            assert r_patch.status_code == 200
            assert r_patch.json()["retention_days"] == 14
            assert r_patch.json()["yolo_conf"] == 0.45

            r_trig_create = client.post(
                "/api/triggers",
                json={
                    "name": "Lobby Entry Draft",
                    "event_type": "entered",
                    "min_confidence": 0.6,
                    "action_type": "log_only",
                    "enabled": False,
                },
            )
            assert r_trig_create.status_code == 201
            trig = r_trig_create.json()
            assert trig["dry_run"] is True

            r_trig_list = client.get("/api/triggers")
            assert r_trig_list.status_code == 200
            assert len(r_trig_list.json()) == 1

            r_trig_del = client.delete(f"/api/triggers/{trig['id']}")
            assert r_trig_del.status_code == 204
            assert client.get("/api/triggers").json() == []

        await db.close()

    asyncio.run(_run())


def test_vlm_description_uses_frame_capture_timestamp_despite_latency(tmp_path: Path, monkeypatch) -> None:
    from datetime import datetime, timezone
    from types import SimpleNamespace

    from app.capture.base import AnnotatedFramePacket, LatestSlot
    from app.config import settings as app_cfg
    from app.events.bus import EventBus
    from app.vlm.worker import VLMWorker

    monkeypatch.setattr(app_cfg, "thumbnails_dir", tmp_path / "thumbs")
    monkeypatch.setattr(app_cfg, "db_path", tmp_path / "test_ts.db")

    class _DelayedProvider(VLMProvider):
        provider_name = "mock_delayed"

        async def describe_scene(
            self,
            frame_jpeg: bytes,
            detector_summary: DetectorSummary,
            recent_events: list[dict],
        ) -> VLMDescriptionResult:
            await asyncio.sleep(0.15)
            return VLMDescriptionResult(
                summary="Person near entrance.",
                provider=self.provider_name,
                model="mock-delayed",
                latency_ms=2345,
            )

        async def health_check(self) -> ProviderHealth:
            return ProviderHealth(provider=self.provider_name, model="mock-delayed", status="healthy", detail="ok")

        async def answer_query(self, question, context_items):
            from app.vlm.base import VLMQueryResult

            return VLMQueryResult(answer="ok", cited_ids=[])

    async def _run() -> None:
        db = Database(db_path=tmp_path / "test_ts.db")
        await db.connect()
        try:
            repo = GodsEyeRepository(db=db, thumbnails_dir=tmp_path / "thumbs")
            await repo.upsert_source(SourceRuntimeConfig(id="src-ts", name="Cam TS", kind="file", uri="dummy.mp4"))

            captured_ms = 1_700_000_000_123
            slot: LatestSlot[AnnotatedFramePacket] = LatestSlot()
            slot.put(
                AnnotatedFramePacket(
                    source_id="src-ts",
                    frame_id=42,
                    captured_wall_time_ms=captured_ms,
                    processed_wall_time_ms=captured_ms + 25,
                    jpeg_bytes=b"\xff\xd8\xff\xe0MOCKJPEG",
                    width=768,
                    height=432,
                    capture_fps=12.0,
                    detection_fps=12.0,
                    capture_dropped_frames=0,
                    inference_ran=True,
                    detections=[
                        TrackDetection(
                            track_id=1,
                            class_id=0,
                            class_name="person",
                            confidence=0.92,
                            bbox_xyxy=(10, 20, 100, 200),
                        )
                    ],
                )
            )
            fake_mgr = SimpleNamespace(get_pipeline=lambda sid: SimpleNamespace(annotated_slot=slot) if sid == "src-ts" else None)
            worker = VLMWorker(
                provider=_DelayedProvider(),
                source_manager=fake_mgr,
                repo=repo,
                event_bus=EventBus(),
                min_priority_gap_sec=0.0,
            )
            await worker._describe_source_once("src-ts")

            rows = await repo.query_descriptions(source_id="src-ts", limit=5)
            assert len(rows) == 1
            saved = rows[0]
            assert saved.timestamp_ms == captured_ms
            assert saved.timestamp_utc == datetime.fromtimestamp(captured_ms / 1000.0, tz=timezone.utc).isoformat()
            assert saved.latency_ms == 2345
        finally:
            await db.close()

    asyncio.run(_run())


def test_vlm_receives_clean_unannotated_frame(tmp_path: Path, monkeypatch) -> None:
    import cv2
    import numpy as np
    from types import SimpleNamespace

    from app.capture.base import AnnotatedFramePacket, LatestSlot
    from app.config import settings as app_cfg
    from app.events.bus import EventBus
    from app.perception.overlay import encode_raw_jpeg, render_overlay_and_encode
    from app.vlm.worker import VLMWorker

    monkeypatch.setattr(app_cfg, "thumbnails_dir", tmp_path / "thumbs")
    monkeypatch.setattr(app_cfg, "db_path", tmp_path / "test_clean.db")

    # Plain dark gray frame with no overlay
    raw_bgr = np.full((360, 640, 3), 40, dtype=np.uint8)
    det = TrackDetection(
        track_id=7,
        class_id=0,
        class_name="person",
        confidence=0.95,
        bbox_xyxy=(50, 50, 200, 300),
    )
    annotated_jpeg, _, _ = render_overlay_and_encode(
        raw_bgr,
        [det],
        frame_id=1,
        capture_fps=12.0,
        detection_fps=12.0,
        dropped_frames=0,
    )
    raw_jpeg = encode_raw_jpeg(raw_bgr)

    # Verify annotated JPEG has overlay pixels while raw JPEG remains uniform ~40
    dec_ann = cv2.imdecode(np.frombuffer(annotated_jpeg, dtype=np.uint8), cv2.IMREAD_COLOR)
    dec_raw = cv2.imdecode(np.frombuffer(raw_jpeg, dtype=np.uint8), cv2.IMREAD_COLOR)
    assert dec_ann is not None and dec_raw is not None
    assert int(dec_raw.max()) - int(dec_raw.min()) <= 2
    assert int(dec_ann.max()) > 150

    seen_frames: list[bytes] = []

    class _CapturingProvider(VLMProvider):
        provider_name = "mock_capturing"

        async def describe_scene(
            self,
            frame_jpeg: bytes,
            detector_summary: DetectorSummary,
            recent_events: list[dict],
        ) -> VLMDescriptionResult:
            seen_frames.append(frame_jpeg)
            return VLMDescriptionResult(
                summary="Clean frame observed.",
                provider=self.provider_name,
                model="mock-clean",
                latency_ms=10,
            )

        async def health_check(self) -> ProviderHealth:
            return ProviderHealth(provider=self.provider_name, model="mock-clean", status="healthy", detail="ok")

        async def answer_query(self, question, context_items):
            from app.vlm.base import VLMQueryResult

            return VLMQueryResult(answer="ok", cited_ids=[])

    async def _run() -> None:
        db = Database(db_path=tmp_path / "test_clean.db")
        await db.connect()
        try:
            repo = GodsEyeRepository(db=db, thumbnails_dir=tmp_path / "thumbs")
            await repo.upsert_source(SourceRuntimeConfig(id="src-clean", name="Cam Clean", kind="file", uri="dummy.mp4"))

            slot: LatestSlot[AnnotatedFramePacket] = LatestSlot()
            slot.put(
                AnnotatedFramePacket(
                    source_id="src-clean",
                    frame_id=99,
                    captured_wall_time_ms=1_700_000_000_000,
                    processed_wall_time_ms=1_700_000_000_020,
                    jpeg_bytes=annotated_jpeg,
                    raw_jpeg_bytes=raw_jpeg,
                    width=640,
                    height=360,
                    capture_fps=12.0,
                    detection_fps=12.0,
                    capture_dropped_frames=0,
                    inference_ran=True,
                    detections=[det],
                )
            )
            fake_mgr = SimpleNamespace(get_pipeline=lambda sid: SimpleNamespace(annotated_slot=slot) if sid == "src-clean" else None)
            worker = VLMWorker(
                provider=_CapturingProvider(),
                source_manager=fake_mgr,
                repo=repo,
                event_bus=EventBus(),
                min_priority_gap_sec=0.0,
            )
            await worker._describe_source_once("src-clean")
            assert len(seen_frames) == 1
            assert seen_frames[0] == raw_jpeg
            assert seen_frames[0] != annotated_jpeg
        finally:
            await db.close()

    asyncio.run(_run())


def test_background_vlm_health_probe_and_nonblocking_api_health(tmp_path: Path, monkeypatch) -> None:
    import time
    from types import SimpleNamespace
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.api.routes_health import router as health_router
    from app.config import settings as app_cfg
    from app.events.bus import EventBus
    from app.vlm.worker import VLMWorker

    monkeypatch.setattr(app_cfg, "thumbnails_dir", tmp_path / "thumbs")
    monkeypatch.setattr(app_cfg, "db_path", tmp_path / "test_health.db")

    class _ProbeMockProvider(VLMProvider):
        provider_name = "mock_probe"

        def __init__(self) -> None:
            self.mode = "ok"
            self.probe_calls = 0

        async def describe_scene(self, frame_jpeg, detector_summary, recent_events):
            raise NotImplementedError

        async def answer_query(self, question, context_items):
            raise NotImplementedError

        async def health_check(self) -> ProviderHealth:
            return ProviderHealth(
                provider=self.provider_name,
                model="mock-probe-model",
                status="healthy",
                detail="configured",
                key_configured=True,
            )

        async def probe_health(self) -> ProviderHealth:
            self.probe_calls += 1
            if self.mode == "slow":
                await asyncio.sleep(5.0)
                return await self.health_check()
            if self.mode == "fail":
                return ProviderHealth(
                    provider=self.provider_name,
                    model="mock-probe-model",
                    status="unhealthy",
                    detail="Simulated 503 outage",
                    key_configured=True,
                    last_error="ServerError: 503 UNAVAILABLE",
                )
            return ProviderHealth(
                provider=self.provider_name,
                model="mock-probe-model",
                status="healthy",
                detail="probe ok",
                key_configured=True,
            )

    async def _run() -> None:
        db = Database(db_path=tmp_path / "test_health.db")
        await db.connect()
        try:
            repo = GodsEyeRepository(db=db, thumbnails_dir=tmp_path / "thumbs")
            provider = _ProbeMockProvider()
            fake_mgr = SimpleNamespace(active_count=lambda: 0, total_count=lambda: 0)
            worker = VLMWorker(
                provider=provider,
                source_manager=fake_mgr,
                repo=repo,
                event_bus=EventBus(),
                health_probe_interval_sec=60.0,
                health_stale_sec=120.0,
            )
            worker.last_health = await provider.health_check()

            app = FastAPI()
            app.state.detector = SimpleNamespace(
                device_info={
                    "device": "cpu",
                    "device_name": "cpu",
                    "cuda_available": False,
                    "fp16_enabled": False,
                    "yolo_model": "yolo11n.pt",
                    "torch_version": "test",
                }
            )
            app.state.source_manager = fake_mgr
            app.state.vlm_worker = worker
            app.include_router(health_router)

            with TestClient(app) as client:
                # 1. Before first probe runs -> unknown, and /api/health returns immediately without blocking
                t0 = time.monotonic()
                r1 = client.get("/api/health")
                assert time.monotonic() - t0 < 0.5
                assert r1.status_code == 200
                b1 = r1.json()
                assert b1["vlm_status"] == "unknown"
                assert b1["vlm_key_configured"] is True
                assert b1["vlm_last_ok_at"] is None
                assert b1["vlm_last_error"] is None

                # 2. Successful probe -> healthy, vlm_last_ok_at populated
                await worker.run_health_probe_once()
                r2 = client.get("/api/health")
                assert r2.status_code == 200
                b2 = r2.json()
                assert b2["vlm_status"] == "healthy"
                assert b2["vlm_last_ok_at"] is not None
                assert b2["vlm_last_error"] is None

                # 3. Failed probe -> unhealthy, vlm_last_error populated
                provider.mode = "fail"
                await worker.run_health_probe_once()
                r3 = client.get("/api/health")
                assert r3.status_code == 200
                b3 = r3.json()
                assert b3["vlm_status"] == "unhealthy"
                assert b3["vlm_last_error"] == "ServerError: 503 UNAVAILABLE"

                # 4. Stale (>120s since last ok) -> unhealthy
                provider.mode = "ok"
                await worker.run_health_probe_once()
                assert client.get("/api/health").json()["vlm_status"] == "healthy"
                worker._last_probe_ok_mono = time.monotonic() - 125.0
                assert client.get("/api/health").json()["vlm_status"] == "unhealthy"
        finally:
            await db.close()

    asyncio.run(_run())
