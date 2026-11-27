"""Unit & API tests for Milestone (e) Detection Module System."""

from __future__ import annotations

import asyncio
from pathlib import Path

import numpy as np
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.routes_modules import router as modules_router
from app.api.routes_sources import router as sources_router
from app.capture.base import FramePacket, TrackDetection
from app.capture.manager import SourceManager
from app.config import settings as app_cfg
from app.db.database import Database
from app.db.repositories import GodsEyeRepository
from app.modules.base import ModuleContext
from app.modules.loitering import LoiteringModule
from app.modules.person_counter import PersonCounterModule
from app.modules.registry import ModuleRegistry
from app.modules.zone_intrusion import ZoneIntrusionModule
from app.perception.detector import YoloByteTracker


def test_module_registry_autodiscovery() -> None:
    registry = ModuleRegistry(auto_discover=True)
    ids = [m.module_id for m in registry.list_descriptors()]
    assert ids == ["loitering", "person_counter", "zone_intrusion"]


def test_person_counter_module_threshold() -> None:
    mod = PersonCounterModule()
    cfg = mod.validate_config({"alert_threshold": 2, "cooldown_sec": 5.0})

    det1 = [TrackDetection(track_id=1, class_id=0, class_name="person", confidence=0.9, bbox_xyxy=(10, 10, 50, 90))]
    det2 = [
        TrackDetection(track_id=1, class_id=0, class_name="person", confidence=0.9, bbox_xyxy=(10, 10, 50, 90)),
        TrackDetection(track_id=2, class_id=0, class_name="person", confidence=0.85, bbox_xyxy=(100, 10, 150, 90)),
    ]
    ev1 = mod.evaluate(ModuleContext("srcA", 1, 1000, 1.0, 640, 360, det1, cfg))
    assert ev1 == []

    ev2 = mod.evaluate(ModuleContext("srcA", 2, 1200, 1.2, 640, 360, det2, cfg))
    assert len(ev2) == 1
    assert ev2[0].event_type == "person_count_threshold"
    assert ev2[0].metadata["count"] == 2


def test_loitering_and_zone_intrusion_per_source_isolation() -> None:
    registry = ModuleRegistry(auto_discover=True)
    registry.set_source_module(
        source_id="srcA",
        module_id="loitering",
        enabled=True,
        config={"threshold_seconds": 2.0},
    )
    registry.set_source_module(
        source_id="srcA",
        module_id="zone_intrusion",
        enabled=True,
        config={"polygon": [[0.25, 0.25], [0.75, 0.25], [0.75, 0.75], [0.25, 0.75]]},
    )
    # srcB has no enabled modules

    frame = np.zeros((100, 100, 3), dtype=np.uint8)
    inside_det = [TrackDetection(track_id=7, class_id=0, class_name="person", confidence=0.92, bbox_xyxy=(40, 40, 60, 60))]

    # First frame in srcA triggers zone_intrusion immediately; loitering awaits dwell >= 2s
    ev_a1 = registry.evaluate_frame(
        FramePacket(
            source_id="srcA",
            frame_id=1,
            timestamp_mono=1.0,
            wall_time_ms=1000,
            bgr=frame,
            width=100,
            height=100,
        ),
        inside_det,
    )
    assert [e.event_type for e in ev_a1] == ["zone_intrusion"]

    # Same frame on srcB must produce zero module events
    ev_b1 = registry.evaluate_frame(
        FramePacket(
            source_id="srcB",
            frame_id=1,
            timestamp_mono=1.0,
            wall_time_ms=1000,
            bgr=frame,
            width=100,
            height=100,
        ),
        inside_det,
    )
    assert ev_b1 == []

    # After 2.5s dwell on srcA, loitering fires once (within 4.0s zone cooldown)
    ev_a2 = registry.evaluate_frame(
        FramePacket(
            source_id="srcA",
            frame_id=2,
            timestamp_mono=3.5,
            wall_time_ms=3500,
            bgr=frame,
            width=100,
            height=100,
        ),
        inside_det,
    )
    assert [e.event_type for e in ev_a2] == ["loitering_detected"]

    ev_a3 = registry.evaluate_frame(
        FramePacket(
            source_id="srcA",
            frame_id=3,
            timestamp_mono=4.5,
            wall_time_ms=4500,
            bgr=frame,
            width=100,
            height=100,
        ),
        inside_det,
    )
    assert ev_a3 == []


def test_modules_api_persists_per_source_config(tmp_path: Path, monkeypatch) -> None:
    sample_video = Path(__file__).resolve().parents[2] / "data" / "sample_videos" / "test.mp4"
    monkeypatch.setattr(app_cfg, "thumbnails_dir", tmp_path / "thumbs")
    monkeypatch.setattr(app_cfg, "db_path", tmp_path / "mods.db")

    async def _run() -> None:
        db = Database(db_path=tmp_path / "mods.db")
        await db.connect()
        repo = GodsEyeRepository(db=db, thumbnails_dir=tmp_path / "thumbs")
        registry = ModuleRegistry(auto_discover=True)
        detector = YoloByteTracker()
        manager = SourceManager(detector=detector, module_registry=registry)

        app = FastAPI()
        app.state.db = db
        app.state.repo = repo
        app.state.module_registry = registry
        app.state.source_manager = manager
        app.include_router(sources_router)
        app.include_router(modules_router)

        with TestClient(app) as client:
            src_resp = client.post(
                "/api/sources",
                json={
                    "name": "Zone Cam",
                    "kind": "file",
                    "uri": str(sample_video),
                    "enabled": False,
                },
            )
            assert src_resp.status_code == 201
            source_id = src_resp.json()["id"]

            r_list = client.get("/api/modules")
            assert r_list.status_code == 200
            assert len(r_list.json()) == 3

            r_put = client.put(
                f"/api/sources/{source_id}/modules/zone_intrusion",
                json={
                    "enabled": True,
                    "config": {
                        "polygon": [[0.1, 0.1], [0.9, 0.1], [0.9, 0.9], [0.1, 0.9]],
                        "cooldown_sec": 3.0,
                    },
                },
            )
            assert r_put.status_code == 200
            assert r_put.json()["enabled"] is True

            # Verify invalid polygon (<3 points) returns 400
            r_bad = client.put(
                f"/api/sources/{source_id}/modules/zone_intrusion",
                json={"enabled": True, "config": {"polygon": [[0.1, 0.1], [0.5, 0.5]]}},
            )
            assert r_bad.status_code == 400

            persisted = await repo.list_source_modules(source_id=source_id)
            assert len(persisted) == 1
            assert persisted[0].module_id == "zone_intrusion"
            assert persisted[0].enabled is True

        await db.close()

    asyncio.run(_run())
