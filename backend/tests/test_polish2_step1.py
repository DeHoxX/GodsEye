"""Tests for source persistence across restarts and full delete cleanup."""

from __future__ import annotations

import asyncio
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.capture.base import SourceRuntimeConfig
from app.config import settings
from app.db.database import Database
from app.db.models import DescriptionRecord, EventRecord
from app.db.repositories import GodsEyeRepository
from app.main import app


class _StubDetector:
    device_info = {
        "device": "cpu",
        "device_name": "StubCPU",
        "cuda_available": False,
        "fp16_enabled": False,
        "yolo_model": "stub",
        "torch_version": "0.0",
    }

    def create_tracker(self):
        return object()

    def track_frame(self, frame_bgr, tracker):
        return []


def _seed_source(db_path: Path, thumb_dir: Path, src_id: str, with_history: bool = False) -> Path | None:
    thumb_path: Path | None = None

    async def _run() -> None:
        nonlocal thumb_path
        db = Database(db_path=db_path)
        await db.connect()
        try:
            repo = GodsEyeRepository(db=db, thumbnails_dir=thumb_dir)
            await repo.upsert_source(
                SourceRuntimeConfig(
                    id=src_id,
                    name="Persisted Cam",
                    kind="file",
                    uri="data/sample_videos/test.mp4",
                    enabled=True,
                    frame_skip=2,
                    target_fps=12.0,
                    loop_file=True,
                )
            )
            if with_history:
                ev_thumb = thumb_dir / "ev_keep.jpg"
                ev_thumb.write_bytes(b"fakejpeg")
                thumb_path = ev_thumb
                await repo.insert_event(
                    EventRecord(
                        id="ev-1",
                        source_id=src_id,
                        module_id="core",
                        event_type="entered",
                        label="person entered",
                        confidence=0.91,
                        track_id=1,
                        object_class="person",
                        metadata={"test": True},
                        evidence_path=ev_thumb.name,
                        evidence_kind="frame",
                        is_ai_generated=False,
                        timestamp_utc="2026-01-01T00:00:00+00:00",
                        timestamp_ms=1767225600000,
                    )
                )
                await repo.insert_description(
                    DescriptionRecord(
                        id="desc-1",
                        source_id=src_id,
                        summary="One person walking",
                        provider="gemini",
                        model="gemini-test",
                        confidence=0.88,
                        detector_context={"people": 1},
                        thumbnail_path=ev_thumb.name,
                        is_ai_generated=True,
                        latency_ms=120,
                        timestamp_utc="2026-01-01T00:00:01+00:00",
                        timestamp_ms=1767225601000,
                    )
                )
        finally:
            await db.close()

    asyncio.run(_run())
    return thumb_path


def test_persisted_sources_reload_on_startup_in_stopped_state(tmp_path: Path, monkeypatch) -> None:
    db_path = tmp_path / "persist.db"
    thumb_dir = tmp_path / "thumbs"
    monkeypatch.setattr(settings, "db_path", db_path)
    monkeypatch.setattr(settings, "thumbnails_dir", thumb_dir)
    monkeypatch.setattr(settings, "vlm_interval_sec", 999.0)

    _seed_source(db_path, thumb_dir, "src-persisted-1", with_history=False)

    with (
        patch("app.main.YoloByteTracker", return_value=_StubDetector()),
        patch("app.capture.manager.SourceManager.start_source") as start_mock,
    ):
        with TestClient(app) as client:
            resp = client.get("/api/sources")
            assert resp.status_code == 200
            items = resp.json()
            assert len(items) == 1
            assert items[0]["id"] == "src-persisted-1"
            assert items[0]["name"] == "Persisted Cam"
            assert items[0]["state"] == "stopped"
            assert items[0]["enabled"] is False
            start_mock.assert_not_called()


def test_delete_source_sqlite_only_returns_204_and_removes_row(tmp_path: Path, monkeypatch) -> None:
    db_path = tmp_path / "del_sqlite_only.db"
    thumb_dir = tmp_path / "thumbs"
    monkeypatch.setattr(settings, "db_path", db_path)
    monkeypatch.setattr(settings, "thumbnails_dir", thumb_dir)
    monkeypatch.setattr(settings, "vlm_interval_sec", 999.0)

    with patch("app.main.YoloByteTracker", return_value=_StubDetector()):
        with TestClient(app) as client:
            _seed_source(db_path, thumb_dir, "src-sqlite-only", with_history=False)
            assert app.state.source_manager.has_source("src-sqlite-only") is False

            del_resp = client.delete("/api/sources/src-sqlite-only")
            assert del_resp.status_code == 204

            async def _check() -> int:
                async with app.state.db.conn.execute(
                    "SELECT COUNT(*) FROM sources WHERE id = ?", ("src-sqlite-only",)
                ) as cur:
                    row = await cur.fetchone()
                    return int(row[0])

            assert asyncio.run(_check()) == 0


def test_delete_unknown_source_returns_404(tmp_path: Path, monkeypatch) -> None:
    db_path = tmp_path / "del_404.db"
    thumb_dir = tmp_path / "thumbs"
    monkeypatch.setattr(settings, "db_path", db_path)
    monkeypatch.setattr(settings, "thumbnails_dir", thumb_dir)
    monkeypatch.setattr(settings, "vlm_interval_sec", 999.0)

    with patch("app.main.YoloByteTracker", return_value=_StubDetector()):
        with TestClient(app) as client:
            resp = client.delete("/api/sources/does-not-exist")
            assert resp.status_code == 404


def test_delete_in_memory_and_sqlite_source_returns_204(tmp_path: Path, monkeypatch) -> None:
    db_path = tmp_path / "del_mem_sqlite.db"
    thumb_dir = tmp_path / "thumbs"
    monkeypatch.setattr(settings, "db_path", db_path)
    monkeypatch.setattr(settings, "thumbnails_dir", thumb_dir)
    monkeypatch.setattr(settings, "vlm_interval_sec", 999.0)

    with patch("app.main.YoloByteTracker", return_value=_StubDetector()):
        with TestClient(app) as client:
            create_resp = client.post(
                "/api/sources",
                json={
                    "name": "Temp Cam",
                    "kind": "file",
                    "uri": "data/sample_videos/test.mp4",
                    "enabled": False,
                },
            )
            assert create_resp.status_code == 201
            src_id = create_resp.json()["id"]

            del_resp = client.delete(f"/api/sources/{src_id}")
            assert del_resp.status_code == 204

            list_resp = client.get("/api/sources")
            assert list_resp.status_code == 200
            assert all(item["id"] != src_id for item in list_resp.json())


def test_delete_source_with_events_and_descriptions_keeps_thumbnails(tmp_path: Path, monkeypatch) -> None:
    db_path = tmp_path / "del_history.db"
    thumb_dir = tmp_path / "thumbs"
    monkeypatch.setattr(settings, "db_path", db_path)
    monkeypatch.setattr(settings, "thumbnails_dir", thumb_dir)
    monkeypatch.setattr(settings, "vlm_interval_sec", 999.0)

    thumb_path = _seed_source(db_path, thumb_dir, "src-history", with_history=True)
    assert thumb_path is not None and thumb_path.exists()

    with patch("app.main.YoloByteTracker", return_value=_StubDetector()):
        with TestClient(app) as client:
            del_resp = client.delete("/api/sources/src-history")
            assert del_resp.status_code == 204

            async def _counts() -> dict[str, int]:
                tables = ["sources", "events", "descriptions", "events_fts", "descriptions_fts"]
                col_map = {"sources": "id"}
                out: dict[str, int] = {}
                for tbl in tables:
                    col = col_map.get(tbl, "source_id")
                    async with app.state.db.conn.execute(
                        f"SELECT COUNT(*) FROM {tbl} WHERE {col} = ?", ("src-history",)
                    ) as cur:
                        row = await cur.fetchone()
                        out[tbl] = int(row[0])
                return out

            counts = asyncio.run(_counts())
            assert counts == {
                "sources": 0,
                "events": 0,
                "descriptions": 0,
                "events_fts": 0,
                "descriptions_fts": 0,
            }
            assert thumb_path.exists()
