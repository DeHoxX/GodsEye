"""SQLite database initialization with WAL mode and FTS5 full-text search tables."""

from __future__ import annotations

from pathlib import Path

import aiosqlite

from app.config import settings

SCHEMA_SQL = """
PRAGMA journal_mode = WAL;
PRAGMA synchronous = NORMAL;
PRAGMA foreign_keys = ON;
PRAGMA busy_timeout = 5000;

CREATE TABLE IF NOT EXISTS sources (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    kind TEXT NOT NULL,
    uri TEXT NOT NULL,
    enabled INTEGER NOT NULL DEFAULT 1,
    frame_skip INTEGER NOT NULL DEFAULT 1,
    target_fps REAL NULL,
    loop_file INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS events (
    id TEXT PRIMARY KEY,
    source_id TEXT NOT NULL,
    module_id TEXT NOT NULL,
    event_type TEXT NOT NULL,
    label TEXT NOT NULL,
    confidence REAL NOT NULL,
    track_id INTEGER NULL,
    object_class TEXT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    evidence_path TEXT NULL,
    evidence_kind TEXT NOT NULL DEFAULT 'frame',
    is_ai_generated INTEGER NOT NULL DEFAULT 0,
    timestamp_utc TEXT NOT NULL,
    timestamp_ms INTEGER NOT NULL,
    FOREIGN KEY (source_id) REFERENCES sources(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_events_source_ts ON events(source_id, timestamp_ms DESC);
CREATE INDEX IF NOT EXISTS idx_events_type_ts ON events(event_type, timestamp_ms DESC);
CREATE INDEX IF NOT EXISTS idx_events_ts ON events(timestamp_ms DESC);

CREATE TABLE IF NOT EXISTS descriptions (
    id TEXT PRIMARY KEY,
    source_id TEXT NOT NULL,
    summary TEXT NOT NULL,
    provider TEXT NOT NULL,
    model TEXT NOT NULL,
    confidence REAL NULL,
    detector_context_json TEXT NOT NULL DEFAULT '{}',
    thumbnail_path TEXT NULL,
    is_ai_generated INTEGER NOT NULL DEFAULT 1,
    disclaimer TEXT NOT NULL DEFAULT 'AI-generated description; may be inaccurate.',
    latency_ms INTEGER NOT NULL DEFAULT 0,
    timestamp_utc TEXT NOT NULL,
    timestamp_ms INTEGER NOT NULL,
    FOREIGN KEY (source_id) REFERENCES sources(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_descriptions_source_ts ON descriptions(source_id, timestamp_ms DESC);
CREATE INDEX IF NOT EXISTS idx_descriptions_ts ON descriptions(timestamp_ms DESC);

CREATE TABLE IF NOT EXISTS source_modules (
    source_id TEXT NOT NULL,
    module_id TEXT NOT NULL,
    enabled INTEGER NOT NULL DEFAULT 0,
    config_json TEXT NOT NULL DEFAULT '{}',
    updated_at TEXT NOT NULL,
    PRIMARY KEY (source_id, module_id),
    FOREIGN KEY (source_id) REFERENCES sources(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS trigger_rules (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    source_id TEXT NULL,
    event_type TEXT NOT NULL,
    min_confidence REAL NOT NULL DEFAULT 0.5,
    action_type TEXT NOT NULL DEFAULT 'log_only',
    action_config_json TEXT NOT NULL DEFAULT '{}',
    enabled INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS app_settings (
    key TEXT PRIMARY KEY,
    value_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE VIRTUAL TABLE IF NOT EXISTS events_fts USING fts5(
    event_id UNINDEXED,
    source_id UNINDEXED,
    event_type,
    object_class,
    label
);

CREATE VIRTUAL TABLE IF NOT EXISTS descriptions_fts USING fts5(
    description_id UNINDEXED,
    source_id UNINDEXED,
    provider,
    model,
    summary
);
"""


class Database:
    """Async SQLite manager configured for WAL mode and concurrent readers/writers."""

    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = db_path or settings.db_path
        self._conn: aiosqlite.Connection | None = None

    async def connect(self) -> aiosqlite.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        if self._conn is None:
            self._conn = await aiosqlite.connect(str(self.db_path))
            self._conn.row_factory = aiosqlite.Row
            await self._conn.executescript(SCHEMA_SQL)
            await self._conn.commit()
        return self._conn

    @property
    def conn(self) -> aiosqlite.Connection:
        if self._conn is None:
            raise RuntimeError("Database is not connected")
        return self._conn

    async def close(self) -> None:
        if self._conn is not None:
            await self._conn.close()
            self._conn = None
