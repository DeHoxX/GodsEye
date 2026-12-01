"""Tests verifying SQLite stores local source URIs while SourceManager public views mask credentials."""

from __future__ import annotations

import asyncio
from pathlib import Path

from app.capture.base import SourceRuntimeConfig
from app.capture.manager import SourceManager
from app.db.database import Database
from app.db.repositories import GodsEyeRepository


def test_upsert_source_preserves_rtsp_credentials_in_sqlite_while_public_masked(tmp_path: Path) -> None:
    """SQLite sources stores the local URI so restarts reconnect; public responses mask credentials."""

    async def _run() -> None:
        db = Database(db_path=tmp_path / "mask_test.db")
        await db.connect()
        try:
            repo = GodsEyeRepository(db=db, thumbnails_dir=tmp_path / "thumbs")
            secret = "UnitTestSecret99"
            raw_uri = f"rtsp://cam:{secret}@127.0.0.1:8554/cam1"
            cfg = SourceRuntimeConfig(
                id="src-auth",
                name="Auth Cam",
                kind="rtsp",
                uri=raw_uri,
            )
            await repo.upsert_source(cfg)

            async with db.conn.execute("SELECT uri FROM sources WHERE id = ?", (cfg.id,)) as cur:
                row = await cur.fetchone()
            assert row is not None
            assert str(row["uri"]) == raw_uri

            manager = SourceManager(detector=None)  # type: ignore[arg-type]
            pub = manager.restore_source(cfg)
            assert pub.uri == "rtsp://***:***@127.0.0.1:8554/cam1"
            assert secret not in pub.uri
        finally:
            await db.close()

    asyncio.run(_run())
