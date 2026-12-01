"""Typed SQLite CRUD, FTS5 search, evidence saving, and retention cleanup."""

from __future__ import annotations

import json
import logging
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from app.capture.base import SourceRuntimeConfig, mask_uri_credentials
from app.config import settings
from app.db.database import Database
from app.db.models import (
    DescriptionRecord,
    EventRecord,
    SourceModuleState,
    TriggerRuleCreate,
    TriggerRuleRecord,
)

logger = logging.getLogger(__name__)


def save_jpeg_evidence(
    frame_bgr: np.ndarray,
    filename: str,
    thumbnails_dir: Path | None = None,
) -> str | None:
    """Resize if needed and save a JPEG evidence thumbnail inside data/thumbnails."""
    target_dir = thumbnails_dir or settings.thumbnails_dir
    target_dir.mkdir(parents=True, exist_ok=True)
    safe_name = Path(filename).name
    target_path = target_dir / safe_name

    h, w = frame_bgr.shape[:2]
    max_w = 640
    img = frame_bgr
    if w > max_w:
        scale = max_w / float(w)
        img = cv2.resize(frame_bgr, (max_w, max(1, int(round(h * scale)))), interpolation=cv2.INTER_AREA)

    ok, encoded = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), 80])
    if not ok:
        return None
    target_path.write_bytes(encoded.tobytes())
    return safe_name


def _sanitize_fts_query(raw: str, operator: str = "AND") -> str:
    tokens = [
        "".join(ch for ch in part if ch.isalnum() or ch in {"_", "-"})
        for part in raw.strip().split()
    ]
    clean = [f'"{tok}"*' for tok in tokens if tok]
    joiner = " OR " if operator.upper() == "OR" else " AND "
    return joiner.join(clean)


class GodsEyeRepository:
    """Async repository for sources, events, descriptions, FTS5 search, and retention."""

    def __init__(self, db: Database, thumbnails_dir: Path | None = None) -> None:
        self.db = db
        self.thumbnails_dir = thumbnails_dir or settings.thumbnails_dir
        self.thumbnails_dir.mkdir(parents=True, exist_ok=True)

    async def upsert_source(self, cfg: SourceRuntimeConfig) -> None:
        now = datetime.now(timezone.utc).isoformat()
        await self.db.conn.execute(
            """
            INSERT INTO sources (id, name, kind, uri, enabled, frame_skip, target_fps, loop_file, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                name = excluded.name,
                kind = excluded.kind,
                uri = excluded.uri,
                enabled = excluded.enabled,
                frame_skip = excluded.frame_skip,
                target_fps = excluded.target_fps,
                loop_file = excluded.loop_file,
                updated_at = excluded.updated_at
            """,
            (
                cfg.id,
                cfg.name,
                cfg.kind,
                mask_uri_credentials(cfg.uri),
                1 if cfg.enabled else 0,
                cfg.frame_skip,
                cfg.target_fps,
                1 if cfg.loop_file else 0,
                now,
                now,
            ),
        )
        await self.db.conn.commit()

    async def delete_source(self, source_id: str) -> None:
        await self.db.conn.execute("DELETE FROM events_fts WHERE source_id = ?", (source_id,))
        await self.db.conn.execute("DELETE FROM descriptions_fts WHERE source_id = ?", (source_id,))
        await self.db.conn.execute("DELETE FROM events WHERE source_id = ?", (source_id,))
        await self.db.conn.execute("DELETE FROM descriptions WHERE source_id = ?", (source_id,))
        await self.db.conn.execute("DELETE FROM source_modules WHERE source_id = ?", (source_id,))
        await self.db.conn.execute("DELETE FROM sources WHERE id = ?", (source_id,))
        await self.db.conn.commit()

    async def list_sources(self) -> list[SourceRuntimeConfig]:
        async with self.db.conn.execute(
            "SELECT id, name, kind, uri, enabled, frame_skip, target_fps, loop_file FROM sources ORDER BY created_at ASC"
        ) as cur:
            rows = await cur.fetchall()
        return [
            SourceRuntimeConfig(
                id=row["id"],
                name=row["name"],
                kind=row["kind"],
                uri=row["uri"],
                enabled=bool(row["enabled"]),
                frame_skip=int(row["frame_skip"]),
                target_fps=row["target_fps"],
                loop_file=bool(row["loop_file"]),
            )
            for row in rows
        ]

    async def insert_event(self, event: EventRecord) -> None:
        await self.db.conn.execute(
            """
            INSERT INTO events (
                id, source_id, module_id, event_type, label, confidence,
                track_id, object_class, metadata_json, evidence_path,
                evidence_kind, is_ai_generated, timestamp_utc, timestamp_ms
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                event.id,
                event.source_id,
                event.module_id,
                event.event_type,
                event.label,
                float(event.confidence),
                event.track_id,
                event.object_class,
                json.dumps(event.metadata),
                event.evidence_path,
                event.evidence_kind,
                1 if event.is_ai_generated else 0,
                event.timestamp_utc,
                int(event.timestamp_ms),
            ),
        )
        await self.db.conn.execute(
            """
            INSERT INTO events_fts (event_id, source_id, event_type, object_class, label)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                event.id,
                event.source_id,
                event.event_type,
                event.object_class or "",
                event.label,
            ),
        )
        await self.db.conn.commit()

    async def query_events(
        self,
        *,
        source_id: str | None = None,
        event_type: str | None = None,
        module_id: str | None = None,
        min_confidence: float | None = None,
        from_ts_ms: int | None = None,
        to_ts_ms: int | None = None,
        q: str | None = None,
        fts_operator: str = "AND",
        limit: int = 100,
        offset: int = 0,
    ) -> list[EventRecord]:
        clauses: list[str] = []
        params: list[Any] = []
        join_sql = ""

        if q and q.strip():
            fts_expr = _sanitize_fts_query(q, operator=fts_operator)
            if fts_expr:
                join_sql = "JOIN events_fts fts ON fts.event_id = e.id"
                clauses.append("events_fts MATCH ?")
                params.append(fts_expr)

        if source_id:
            clauses.append("e.source_id = ?")
            params.append(source_id)
        if event_type:
            clauses.append("e.event_type = ?")
            params.append(event_type)
        if module_id:
            clauses.append("e.module_id = ?")
            params.append(module_id)
        if min_confidence is not None:
            clauses.append("e.confidence >= ?")
            params.append(min_confidence)
        if from_ts_ms is not None:
            clauses.append("e.timestamp_ms >= ?")
            params.append(from_ts_ms)
        if to_ts_ms is not None:
            clauses.append("e.timestamp_ms <= ?")
            params.append(to_ts_ms)

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"""
            SELECT e.*
            FROM events e
            {join_sql}
            {where_sql}
            ORDER BY e.timestamp_ms DESC
            LIMIT ? OFFSET ?
        """
        params.extend([limit, offset])

        async with self.db.conn.execute(sql, params) as cur:
            rows = await cur.fetchall()

        return [
            EventRecord(
                id=row["id"],
                source_id=row["source_id"],
                module_id=row["module_id"],
                event_type=row["event_type"],
                label=row["label"],
                confidence=float(row["confidence"]),
                track_id=row["track_id"],
                object_class=row["object_class"],
                metadata=json.loads(row["metadata_json"] or "{}"),
                evidence_path=row["evidence_path"],
                evidence_url=(
                    f"/api/media/{row['evidence_path']}" if row["evidence_path"] else None
                ),
                evidence_kind=row["evidence_kind"],
                is_ai_generated=bool(row["is_ai_generated"]),
                timestamp_utc=row["timestamp_utc"],
                timestamp_ms=int(row["timestamp_ms"]),
            )
            for row in rows
        ]

    async def insert_description(self, desc: DescriptionRecord) -> None:
        await self.db.conn.execute(
            """
            INSERT INTO descriptions (
                id, source_id, summary, provider, model, confidence,
                detector_context_json, thumbnail_path, is_ai_generated,
                disclaimer, latency_ms, timestamp_utc, timestamp_ms
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                desc.id,
                desc.source_id,
                desc.summary,
                desc.provider,
                desc.model,
                desc.confidence,
                json.dumps(desc.detector_context),
                desc.thumbnail_path,
                1,
                desc.disclaimer,
                int(desc.latency_ms),
                desc.timestamp_utc,
                int(desc.timestamp_ms),
            ),
        )
        await self.db.conn.execute(
            """
            INSERT INTO descriptions_fts (description_id, source_id, provider, model, summary)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                desc.id,
                desc.source_id,
                desc.provider,
                desc.model,
                desc.summary,
            ),
        )
        await self.db.conn.commit()

    async def query_descriptions(
        self,
        *,
        source_id: str | None = None,
        from_ts_ms: int | None = None,
        to_ts_ms: int | None = None,
        q: str | None = None,
        fts_operator: str = "AND",
        limit: int = 50,
        offset: int = 0,
    ) -> list[DescriptionRecord]:
        clauses: list[str] = []
        params: list[Any] = []
        join_sql = ""

        if q and q.strip():
            fts_expr = _sanitize_fts_query(q, operator=fts_operator)
            if fts_expr:
                join_sql = "JOIN descriptions_fts fts ON fts.description_id = d.id"
                clauses.append("descriptions_fts MATCH ?")
                params.append(fts_expr)

        if source_id:
            clauses.append("d.source_id = ?")
            params.append(source_id)
        if from_ts_ms is not None:
            clauses.append("d.timestamp_ms >= ?")
            params.append(from_ts_ms)
        if to_ts_ms is not None:
            clauses.append("d.timestamp_ms <= ?")
            params.append(to_ts_ms)

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"""
            SELECT d.*
            FROM descriptions d
            {join_sql}
            {where_sql}
            ORDER BY d.timestamp_ms DESC
            LIMIT ? OFFSET ?
        """
        params.extend([limit, offset])

        async with self.db.conn.execute(sql, params) as cur:
            rows = await cur.fetchall()

        return [
            DescriptionRecord(
                id=row["id"],
                source_id=row["source_id"],
                summary=row["summary"],
                provider=row["provider"],
                model=row["model"],
                confidence=row["confidence"],
                detector_context=json.loads(row["detector_context_json"] or "{}"),
                thumbnail_path=row["thumbnail_path"],
                thumbnail_url=(
                    f"/api/media/{row['thumbnail_path']}" if row["thumbnail_path"] else None
                ),
                is_ai_generated=True,
                disclaimer=row["disclaimer"],
                latency_ms=int(row["latency_ms"]),
                timestamp_utc=row["timestamp_utc"],
                timestamp_ms=int(row["timestamp_ms"]),
            )
            for row in rows
        ]

    def _delete_thumbnail_if_exists(self, filename: str | None) -> int:
        if not filename:
            return 0
        p = self.thumbnails_dir / Path(filename).name
        if p.exists() and p.is_file():
            try:
                p.unlink()
                return 1
            except OSError:
                return 0
        return 0

    def _compute_storage_bytes(self) -> int:
        total = 0
        if self.db.db_path.exists():
            total += self.db.db_path.stat().st_size
        if self.thumbnails_dir.exists():
            for item in self.thumbnails_dir.iterdir():
                if item.is_file():
                    total += item.stat().st_size
        return total

    async def run_retention_purge(
        self,
        *,
        retention_days: int | None = None,
        max_storage_mb: int | None = None,
        now_ms: int | None = None,
    ) -> dict[str, int]:
        """Delete expired events/descriptions/thumbnails by age and total storage cap."""
        days = retention_days if retention_days is not None else settings.retention_days
        cap_mb = max_storage_mb if max_storage_mb is not None else settings.max_storage_mb
        ref_ms = now_ms if now_ms is not None else int(time.time() * 1000)

        deleted_events = 0
        deleted_descriptions = 0
        deleted_files = 0

        if days >= 0:
            cutoff_ms = ref_ms - int(days * 86_400 * 1000)
            async with self.db.conn.execute(
                "SELECT id, evidence_path FROM events WHERE timestamp_ms < ?", (cutoff_ms,)
            ) as cur:
                old_events = await cur.fetchall()
            for row in old_events:
                deleted_files += self._delete_thumbnail_if_exists(row["evidence_path"])
                await self.db.conn.execute("DELETE FROM events_fts WHERE event_id = ?", (row["id"],))
            if old_events:
                await self.db.conn.execute("DELETE FROM events WHERE timestamp_ms < ?", (cutoff_ms,))
                deleted_events += len(old_events)

            async with self.db.conn.execute(
                "SELECT id, thumbnail_path FROM descriptions WHERE timestamp_ms < ?", (cutoff_ms,)
            ) as cur:
                old_descs = await cur.fetchall()
            for row in old_descs:
                deleted_files += self._delete_thumbnail_if_exists(row["thumbnail_path"])
                await self.db.conn.execute(
                    "DELETE FROM descriptions_fts WHERE description_id = ?", (row["id"],)
                )
            if old_descs:
                await self.db.conn.execute(
                    "DELETE FROM descriptions WHERE timestamp_ms < ?", (cutoff_ms,)
                )
                deleted_descriptions += len(old_descs)

        cap_bytes = max(1, cap_mb) * 1024 * 1024
        while self._compute_storage_bytes() > cap_bytes:
            async with self.db.conn.execute(
                "SELECT id, evidence_path FROM events ORDER BY timestamp_ms ASC LIMIT 25"
            ) as cur:
                batch_ev = await cur.fetchall()
            async with self.db.conn.execute(
                "SELECT id, thumbnail_path FROM descriptions ORDER BY timestamp_ms ASC LIMIT 25"
            ) as cur:
                batch_ds = await cur.fetchall()

            if not batch_ev and not batch_ds:
                break

            for row in batch_ev:
                deleted_files += self._delete_thumbnail_if_exists(row["evidence_path"])
                await self.db.conn.execute("DELETE FROM events_fts WHERE event_id = ?", (row["id"],))
                await self.db.conn.execute("DELETE FROM events WHERE id = ?", (row["id"],))
                deleted_events += 1

            for row in batch_ds:
                deleted_files += self._delete_thumbnail_if_exists(row["thumbnail_path"])
                await self.db.conn.execute(
                    "DELETE FROM descriptions_fts WHERE description_id = ?", (row["id"],)
                )
                await self.db.conn.execute("DELETE FROM descriptions WHERE id = ?", (row["id"],))
                deleted_descriptions += 1

        await self.db.conn.commit()
        return {
            "deleted_events": deleted_events,
            "deleted_descriptions": deleted_descriptions,
            "deleted_files": deleted_files,
        }

    def get_storage_bytes(self) -> int:
        return self._compute_storage_bytes()

    async def get_settings_overrides(self) -> dict[str, Any]:
        async with self.db.conn.execute("SELECT key, value_json FROM app_settings") as cur:
            rows = await cur.fetchall()
        out: dict[str, Any] = {}
        for row in rows:
            try:
                out[row["key"]] = json.loads(row["value_json"])
            except Exception:
                continue
        return out

    async def upsert_settings_overrides(self, updates: dict[str, Any]) -> dict[str, Any]:
        now = datetime.now(timezone.utc).isoformat()
        for key, value in updates.items():
            await self.db.conn.execute(
                """
                INSERT INTO app_settings (key, value_json, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    value_json = excluded.value_json,
                    updated_at = excluded.updated_at
                """,
                (key, json.dumps(value), now),
            )
        await self.db.conn.commit()
        return await self.get_settings_overrides()

    async def list_triggers(self) -> list[TriggerRuleRecord]:
        async with self.db.conn.execute(
            "SELECT * FROM trigger_rules ORDER BY created_at DESC"
        ) as cur:
            rows = await cur.fetchall()
        return [
            TriggerRuleRecord(
                id=row["id"],
                name=row["name"],
                source_id=row["source_id"],
                event_type=row["event_type"],
                min_confidence=float(row["min_confidence"]),
                action_type=row["action_type"],
                action_config=json.loads(row["action_config_json"] or "{}"),
                enabled=bool(row["enabled"]),
                dry_run=True,
                created_at=row["created_at"],
            )
            for row in rows
        ]

    async def create_trigger(self, trigger_id: str, payload: TriggerRuleCreate) -> TriggerRuleRecord:
        now = datetime.now(timezone.utc).isoformat()
        await self.db.conn.execute(
            """
            INSERT INTO trigger_rules (
                id, name, source_id, event_type, min_confidence,
                action_type, action_config_json, enabled, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                trigger_id,
                payload.name,
                payload.source_id,
                payload.event_type,
                float(payload.min_confidence),
                payload.action_type,
                json.dumps(payload.action_config),
                1 if payload.enabled else 0,
                now,
            ),
        )
        await self.db.conn.commit()
        return TriggerRuleRecord(
            id=trigger_id,
            name=payload.name,
            source_id=payload.source_id,
            event_type=payload.event_type,
            min_confidence=float(payload.min_confidence),
            action_type=payload.action_type,
            action_config=payload.action_config,
            enabled=payload.enabled,
            dry_run=True,
            created_at=now,
        )

    async def delete_trigger(self, trigger_id: str) -> bool:
        cur = await self.db.conn.execute("DELETE FROM trigger_rules WHERE id = ?", (trigger_id,))
        await self.db.conn.commit()
        return cur.rowcount > 0

    async def list_source_modules(
        self,
        *,
        source_id: str | None = None,
    ) -> list[SourceModuleState]:
        if source_id:
            sql = "SELECT * FROM source_modules WHERE source_id = ? ORDER BY module_id"
            params: tuple[Any, ...] = (source_id,)
        else:
            sql = "SELECT * FROM source_modules ORDER BY source_id, module_id"
            params = ()
        async with self.db.conn.execute(sql, params) as cur:
            rows = await cur.fetchall()
        return [
            SourceModuleState(
                source_id=row["source_id"],
                module_id=row["module_id"],
                enabled=bool(row["enabled"]),
                config=json.loads(row["config_json"] or "{}"),
                updated_at=row["updated_at"],
            )
            for row in rows
        ]

    async def upsert_source_module(
        self,
        *,
        source_id: str,
        module_id: str,
        enabled: bool,
        config: dict[str, Any],
    ) -> SourceModuleState:
        now = datetime.now(timezone.utc).isoformat()
        await self.db.conn.execute(
            """
            INSERT INTO source_modules (source_id, module_id, enabled, config_json, updated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(source_id, module_id) DO UPDATE SET
                enabled = excluded.enabled,
                config_json = excluded.config_json,
                updated_at = excluded.updated_at
            """,
            (source_id, module_id, 1 if enabled else 0, json.dumps(config), now),
        )
        await self.db.conn.commit()
        return SourceModuleState(
            source_id=source_id,
            module_id=module_id,
            enabled=enabled,
            config=config,
            updated_at=now,
        )
