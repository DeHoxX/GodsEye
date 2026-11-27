"""Detection module listing and per-source configuration endpoints (Milestone E)."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request, status

from app.db.models import ModuleDescriptor, SourceModuleState, SourceModuleUpdate

router = APIRouter(prefix="/api", tags=["modules"])


@router.get("/modules", response_model=list[ModuleDescriptor])
async def list_modules(request: Request) -> list[ModuleDescriptor]:
    """List all discovered detection modules and their per-source configurations."""
    registry = request.app.state.module_registry
    return registry.list_descriptors()


@router.put("/sources/{source_id}/modules/{module_id}", response_model=SourceModuleState)
async def configure_source_module(
    source_id: str,
    module_id: str,
    payload: SourceModuleUpdate,
    request: Request,
) -> SourceModuleState:
    """Enable, disable, and configure a detection module for a specific video source."""
    manager = request.app.state.source_manager
    registry = request.app.state.module_registry
    repo = request.app.state.repo

    if not manager.has_source(source_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Source not found")

    if registry.get_module(module_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Detection module not found")

    try:
        updated_state = registry.set_source_module(
            source_id=source_id,
            module_id=module_id,
            enabled=payload.enabled,
            config=payload.config,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    persisted = await repo.upsert_source_module(
        source_id=source_id,
        module_id=module_id,
        enabled=updated_state.enabled,
        config=updated_state.config,
    )
    return persisted
