"""Safe application settings endpoints (never writes or returns secret keys)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request

from app.config import read_backend_env_values, settings
from app.db.models import AppSettingsUpdate, AppSettingsView
from app.vlm.providers.factory import create_vlm_provider

router = APIRouter(prefix="/api", tags=["settings"])

SAFE_SETTING_KEYS = {
    "vlm_provider",
    "vlm_interval_sec",
    "qwen_base_url",
    "qwen_model",
    "stationary_seconds",
    "yolo_conf",
    "default_frame_skip",
    "retention_days",
    "max_storage_mb",
}


def apply_runtime_settings(app_state: Any, overrides: dict[str, Any]) -> None:
    """Apply safe persisted setting overrides to live backend components."""
    for key, val in overrides.items():
        if key in SAFE_SETTING_KEYS and hasattr(settings, key):
            setattr(settings, key, val)

    event_engine = getattr(app_state, "event_engine", None)
    if event_engine is not None:
        event_engine.stationary_seconds = settings.stationary_seconds

    vlm_worker = getattr(app_state, "vlm_worker", None)
    if vlm_worker is not None:
        vlm_worker.interval_sec = settings.vlm_interval_sec
        if "vlm_provider" in overrides or "qwen_base_url" in overrides or "qwen_model" in overrides:
            vlm_worker.provider = create_vlm_provider(settings.vlm_provider)


def _build_settings_view(storage_bytes: int) -> AppSettingsView:
    env_vals = read_backend_env_values()
    gemini_key = env_vals.get("GEMINI_API_KEY") or settings.gemini_api_key
    anthropic_key = env_vals.get("ANTHROPIC_API_KEY") or settings.anthropic_api_key
    gemini_model = env_vals.get("GEMINI_MODEL") or settings.gemini_model

    provider = settings.vlm_provider.strip().lower()
    if provider not in {"gemini", "claude", "qwen_local"}:
        provider = "gemini"

    return AppSettingsView(
        vlm_provider=provider,  # type: ignore[arg-type]
        vlm_interval_sec=settings.vlm_interval_sec,
        gemini_model=gemini_model,
        gemini_api_key_configured=bool(gemini_key.strip()),
        anthropic_model=settings.anthropic_model,
        anthropic_api_key_configured=bool(anthropic_key.strip()),
        qwen_base_url=settings.qwen_base_url,
        qwen_model=settings.qwen_model,
        stationary_seconds=settings.stationary_seconds,
        yolo_conf=settings.yolo_conf,
        default_frame_skip=settings.default_frame_skip,
        retention_days=settings.retention_days,
        max_storage_mb=settings.max_storage_mb,
        storage_bytes=storage_bytes,
    )


@router.get("/settings", response_model=AppSettingsView)
async def get_settings(request: Request) -> AppSettingsView:
    """Return non-secret runtime settings and boolean API-key presence flags."""
    repo = request.app.state.repo
    overrides = await repo.get_settings_overrides()
    if overrides:
        apply_runtime_settings(request.app.state, {k: v for k, v in overrides.items() if k != "vlm_provider"})
    return _build_settings_view(repo.get_storage_bytes())


@router.patch("/settings", response_model=AppSettingsView)
async def patch_settings(payload: AppSettingsUpdate, request: Request) -> AppSettingsView:
    """Persist safe runtime settings in SQLite and update active workers."""
    repo = request.app.state.repo
    updates = {
        k: v
        for k, v in payload.model_dump(exclude_none=True).items()
        if k in SAFE_SETTING_KEYS
    }
    if updates:
        await repo.upsert_settings_overrides(updates)
        apply_runtime_settings(request.app.state, updates)
        vlm_worker = getattr(request.app.state, "vlm_worker", None)
        if vlm_worker is not None and (
            "vlm_provider" in updates or "qwen_base_url" in updates or "qwen_model" in updates
        ):
            vlm_worker.last_health = await vlm_worker.provider.health_check()
    return _build_settings_view(repo.get_storage_bytes())
