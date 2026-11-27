"""Event history, description history, media serving, and live WS feed routes."""

from __future__ import annotations

import asyncio
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query, Request, WebSocket, WebSocketDisconnect, status
from fastapi.responses import FileResponse

from app.config import settings
from app.db.models import DescriptionRecord, EventRecord

router = APIRouter(tags=["events"])


@router.get("/api/events", response_model=list[EventRecord])
async def list_events(
    request: Request,
    source_id: str | None = None,
    event_type: str | None = None,
    module_id: str | None = None,
    min_confidence: float | None = Query(default=None, ge=0.0, le=1.0),
    from_ts_ms: int | None = None,
    to_ts_ms: int | None = None,
    q: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> list[EventRecord]:
    """Query persisted events with optional filters and SQLite FTS5 keyword search."""
    repo = request.app.state.repo
    return await repo.query_events(
        source_id=source_id,
        event_type=event_type,
        module_id=module_id,
        min_confidence=min_confidence,
        from_ts_ms=from_ts_ms,
        to_ts_ms=to_ts_ms,
        q=q,
        limit=limit,
        offset=offset,
    )


@router.get("/api/descriptions", response_model=list[DescriptionRecord])
async def list_descriptions(
    request: Request,
    source_id: str | None = None,
    from_ts_ms: int | None = None,
    to_ts_ms: int | None = None,
    q: str | None = None,
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> list[DescriptionRecord]:
    """Query AI-generated VLM scene descriptions with optional FTS5 keyword search."""
    repo = request.app.state.repo
    return await repo.query_descriptions(
        source_id=source_id,
        from_ts_ms=from_ts_ms,
        to_ts_ms=to_ts_ms,
        q=q,
        limit=limit,
        offset=offset,
    )


@router.get("/api/media/{filename}")
async def get_media_file(filename: str) -> FileResponse:
    """Safely serve saved JPEG evidence thumbnails from data/thumbnails/."""
    safe_name = Path(filename).name
    if safe_name != filename or ".." in filename:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid filename")

    base_dir = settings.thumbnails_dir.resolve()
    target = (base_dir / safe_name).resolve()
    if target.parent != base_dir or not target.exists() or not target.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Thumbnail not found")

    return FileResponse(path=str(target), media_type="image/jpeg")


@router.websocket("/ws/feed")
async def live_feed_ws(websocket: WebSocket, source_id: str | None = None) -> None:
    """Stream real-time events, VLM scene descriptions, and source status updates."""
    bus = websocket.app.state.event_bus
    await websocket.accept()
    client_q = bus.register_ws_client()
    disconnect_event = asyncio.Event()

    async def _watch_disconnect() -> None:
        try:
            while True:
                msg = await websocket.receive()
                if msg.get("type") == "websocket.disconnect":
                    disconnect_event.set()
                    return
        except WebSocketDisconnect:
            disconnect_event.set()
        except Exception:
            disconnect_event.set()

    watcher = asyncio.create_task(_watch_disconnect())
    try:
        while not disconnect_event.is_set():
            try:
                envelope = await asyncio.wait_for(client_q.get(), timeout=0.25)
            except asyncio.TimeoutError:
                continue

            if source_id and envelope.get("payload", {}).get("source_id") != source_id:
                continue
            await websocket.send_json(envelope)
    except WebSocketDisconnect:
        return
    except Exception:
        return
    finally:
        bus.unregister_ws_client(client_q)
        watcher.cancel()
        await asyncio.gather(watcher, return_exceptions=True)
