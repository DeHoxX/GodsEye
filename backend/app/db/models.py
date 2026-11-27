"""Pydantic domain and database response schemas for Milestones B and C."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class EventRecord(BaseModel):
    """Persisted rule-based or module event."""

    id: str
    source_id: str
    module_id: str
    event_type: str
    label: str
    confidence: float = Field(ge=0.0, le=1.0)
    track_id: int | None = None
    object_class: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    evidence_path: str | None = None
    evidence_url: str | None = None
    evidence_kind: Literal["frame", "clip", "none"] = "frame"
    is_ai_generated: bool = False
    timestamp_utc: str
    timestamp_ms: int


class DescriptionRecord(BaseModel):
    """Persisted VLM scene description with mandatory AI-generated disclaimer."""

    id: str
    source_id: str
    summary: str
    provider: str
    model: str
    confidence: float | None = None
    detector_context: dict[str, Any] = Field(default_factory=dict)
    thumbnail_path: str | None = None
    thumbnail_url: str | None = None
    is_ai_generated: Literal[True] = True
    disclaimer: str = "AI-generated description; may be inaccurate."
    latency_ms: int = 0
    timestamp_utc: str
    timestamp_ms: int


class FeedMessage(BaseModel):
    """Envelope emitted over WS /ws/feed."""

    kind: Literal["event", "description", "source_status"]
    payload: dict[str, Any]


class TriggerRuleRecord(BaseModel):
    """Dry-run trigger preview record (outbound actions disabled until Milestone F)."""

    id: str
    name: str
    source_id: str | None = None
    event_type: str
    min_confidence: float = Field(default=0.5, ge=0.0, le=1.0)
    action_type: Literal["log_only", "webhook", "mqtt", "telegram", "push"] = "log_only"
    action_config: dict[str, Any] = Field(default_factory=dict)
    enabled: bool = False
    dry_run: Literal[True] = True
    created_at: str


class TriggerRuleCreate(BaseModel):
    """Request body for POST /api/triggers."""

    name: str = Field(min_length=1, max_length=80)
    source_id: str | None = None
    event_type: str = Field(min_length=1, max_length=64)
    min_confidence: float = Field(default=0.5, ge=0.0, le=1.0)
    action_type: Literal["log_only", "webhook", "mqtt", "telegram", "push"] = "log_only"
    action_config: dict[str, Any] = Field(default_factory=dict)
    enabled: bool = False


class AppSettingsView(BaseModel):
    """Non-secret settings snapshot returned by GET/PATCH /api/settings."""

    vlm_provider: Literal["gemini", "claude", "qwen_local"] = "gemini"
    vlm_interval_sec: float = Field(default=2.0, ge=0.5, le=60.0)
    gemini_model: str = ""
    gemini_api_key_configured: bool = False
    anthropic_model: str = "claude-3-5-haiku-latest"
    anthropic_api_key_configured: bool = False
    qwen_base_url: str = "http://127.0.0.1:11434/v1"
    qwen_model: str = "qwen2.5vl:3b"
    stationary_seconds: float = Field(default=10.0, ge=1.0, le=600.0)
    yolo_conf: float = Field(default=0.35, ge=0.05, le=0.95)
    default_frame_skip: int = Field(default=1, ge=1, le=30)
    retention_days: int = Field(default=7, ge=1, le=365)
    max_storage_mb: int = Field(default=512, ge=32, le=51200)
    storage_bytes: int = 0


class AppSettingsUpdate(BaseModel):
    """Safe runtime settings patch (never writes API secrets)."""

    vlm_provider: Literal["gemini", "claude", "qwen_local"] | None = None
    vlm_interval_sec: float | None = Field(default=None, ge=0.5, le=60.0)
    qwen_base_url: str | None = Field(default=None, min_length=1, max_length=300)
    qwen_model: str | None = Field(default=None, min_length=1, max_length=120)
    stationary_seconds: float | None = Field(default=None, ge=1.0, le=600.0)
    yolo_conf: float | None = Field(default=None, ge=0.05, le=0.95)
    default_frame_skip: int | None = Field(default=None, ge=1, le=30)
    retention_days: int | None = Field(default=None, ge=1, le=365)
    max_storage_mb: int | None = Field(default=None, ge=32, le=51200)


class SourceModuleState(BaseModel):
    """Per-source module enablement and validated JSON config."""

    source_id: str
    module_id: str
    enabled: bool = False
    config: dict[str, Any] = Field(default_factory=dict)
    updated_at: str


class ModuleDescriptor(BaseModel):
    """Registered detection module metadata plus per-source states."""

    module_id: str
    name: str
    description: str
    event_types: list[str]
    config_schema: dict[str, Any]
    default_config: dict[str, Any]
    source_configs: list[SourceModuleState] = Field(default_factory=list)


class SourceModuleUpdate(BaseModel):
    """Request body for PUT /api/sources/{source_id}/modules/{module_id}."""

    enabled: bool = False
    config: dict[str, Any] = Field(default_factory=dict)
