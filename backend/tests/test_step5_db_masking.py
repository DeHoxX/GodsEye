"""Tests verifying SQLite sources table never stores plaintext RTSP/HTTP credentials."""

from __future__ import annotations

import asyncio
from pathlib import Path
from unittest.mock import patch

from app.capture.base import SourceRuntimeConfig
from app.db.database import Database
from app.db.repositories import GodsEyeRepository


def test_upsert_source_masks_rtsp_credentials_in_sqlite(tmp_path: Path) -> None:
    """Persisting a credentialed RTSP source stores only the masked URI in SQLite."""

    async def _run() -> None:
        db = Database(db_path=tmp_path / "mask_test.db")
        await db.connect()
        try:
            repo = GodsEyeRepository(db=db, thumbnails_dir=tmp_path / "thumbs")
            secret = "UnitTestSecret99"
            cfg = SourceRuntimeConfig(
                id="src-auth",
                name="Auth Cam",
                kind="rtsp",
                uri=f"rtsp://cam:{secret}@127.0.0.1:8554/cam1",
            )
            await repo.upsert_source(cfg)

            async with db.conn.execute("SELECT uri FROM sources WHERE id = ?", (cfg.id,)) as cur:
                row = await cur.fetchone()
            assert row is not None
            stored_uri = str(row["uri"])
            assert secret not in stored_uri
            assert "cam:" not in stored_uri
            assert stored_uri == "rtsp://***:***@127.0.0.1:8554/cam1"
        finally:
            await db.close()

    asyncio.run(_run())
