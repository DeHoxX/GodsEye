"""Dry-run trigger rules endpoints (full outbound action execution comes in Milestone F)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, HTTPException, Request, status

from app.db.models import TriggerRuleCreate, TriggerRuleRecord

router = APIRouter(prefix="/api", tags=["triggers"])


@router.get("/triggers", response_model=list[TriggerRuleRecord])
async def list_triggers(request: Request) -> list[TriggerRuleRecord]:
    """List saved dry-run trigger rules."""
    repo = request.app.state.repo
    return await repo.list_triggers()


@router.post("/triggers", response_model=TriggerRuleRecord, status_code=status.HTTP_201_CREATED)
async def create_trigger(payload: TriggerRuleCreate, request: Request) -> TriggerRuleRecord:
    """Create a dry-run trigger rule preview (outbound delivery arrives in Milestone F)."""
    repo = request.app.state.repo
    trigger_id = uuid.uuid4().hex[:12]
    return await repo.create_trigger(trigger_id, payload)


@router.delete("/triggers/{trigger_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_trigger(trigger_id: str, request: Request) -> None:
    """Delete a saved trigger rule."""
    repo = request.app.state.repo
    removed = await repo.delete_trigger(trigger_id)
    if not removed:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Trigger rule not found")
