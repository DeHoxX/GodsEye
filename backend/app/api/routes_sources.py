"""CRUD and lifecycle control endpoints for video sources."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request, status

from app.capture.base import SourceCreate, SourcePublic, SourceUpdate

router = APIRouter(prefix="/api/sources", tags=["sources"])


@router.get("", response_model=list[SourcePublic])
async def list_sources(request: Request) -> list[SourcePublic]:
    """Return all registered sources with live status and FPS telemetry."""
    manager = request.app.state.source_manager
    return manager.list_sources()


@router.post("", response_model=SourcePublic, status_code=status.HTTP_201_CREATED)
async def create_source(payload: SourceCreate, request: Request) -> SourcePublic:
    """Register a webcam, RTSP, or file source, persist to SQLite, and start if enabled."""
    manager = request.app.state.source_manager
    repo = getattr(request.app.state, "repo", None)
    want_enabled = payload.enabled
    try:
        # Persist the source row before starting workers so FK constraints on events never race.
        deferred = payload.model_copy(update={"enabled": False}) if repo is not None else payload
        created = manager.create_source(deferred)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    if repo is not None:
        cfg = manager.get_config(created.id)
        if cfg is not None:
            if want_enabled or manager.get_worker(created.id) is None:
                cfg.enabled = want_enabled
            await repo.upsert_source(cfg)
        if want_enabled and (not created.enabled or manager.get_worker(created.id) is None):
            started = manager.start_source(created.id)
            if started is not None:
                created = started

    bus = getattr(request.app.state, "event_bus", None)
    if bus is not None:
        await bus.publish("source_status", created.model_dump())
    return created


@router.patch("/{source_id}", response_model=SourcePublic)
async def update_source(
    source_id: str,
    payload: SourceUpdate,
    request: Request,
) -> SourcePublic:
    """Update source settings (frame_skip, URI, name, target_fps, loop_file)."""
    manager = request.app.state.source_manager
    updated = manager.update_source(source_id, payload)
    if updated is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Source not found")
    repo = getattr(request.app.state, "repo", None)
    if repo is not None:
        cfg = manager.get_config(source_id)
        if cfg is not None:
            await repo.upsert_source(cfg)
    bus = getattr(request.app.state, "event_bus", None)
    if bus is not None:
        await bus.publish("source_status", updated.model_dump())
    return updated


@router.delete("/{source_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_source(source_id: str, request: Request) -> None:
    """Stop workers and remove a registered or persisted source."""
    manager = request.app.state.source_manager
    removed_in_manager = manager.delete_source(source_id)
    repo = getattr(request.app.state, "repo", None)
    removed_in_repo = False
    if repo is not None:
        persisted = await repo.list_sources()
        if any(s.id == source_id for s in persisted):
            await repo.delete_source(source_id)
            removed_in_repo = True
    if not removed_in_manager and not removed_in_repo:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Source not found")
    bus = getattr(request.app.state, "event_bus", None)
    if bus is not None:
        await bus.publish("source_status", {"id": source_id, "source_id": source_id, "state": "deleted"})


@router.post("/{source_id}/start", response_model=SourcePublic)
async def start_source(source_id: str, request: Request) -> SourcePublic:
    """Start or restart capture and perception workers for a source."""
    manager = request.app.state.source_manager
    source = manager.start_source(source_id)
    if source is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Source not found")
    repo = getattr(request.app.state, "repo", None)
    if repo is not None:
        cfg = manager.get_config(source_id)
        if cfg is not None:
            await repo.upsert_source(cfg)
    bus = getattr(request.app.state, "event_bus", None)
    if bus is not None:
        await bus.publish("source_status", source.model_dump())
    return source


@router.post("/{source_id}/stop", response_model=SourcePublic)
async def stop_source(source_id: str, request: Request) -> SourcePublic:
    """Stop capture and perception workers for a source."""
    manager = request.app.state.source_manager
    source = manager.stop_source(source_id)
    if source is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Source not found")
    repo = getattr(request.app.state, "repo", None)
    if repo is not None:
        cfg = manager.get_config(source_id)
        if cfg is not None:
            await repo.upsert_source(cfg)
    bus = getattr(request.app.state, "event_bus", None)
    if bus is not None:
        await bus.publish("source_status", source.model_dump())
    return source
