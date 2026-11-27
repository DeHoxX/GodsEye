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
