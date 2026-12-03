"""Application configuration loaded from backend/.env and environment variables."""

from __future__ import annotations

from pathlib import Path

from dotenv import dotenv_values
from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_ROOT = Path(__file__).resolve().parents[1]
PROJECT_ROOT = BACKEND_ROOT.parent
ENV_FILE_PATH = BACKEND_ROOT / ".env"
DATA_DIR = PROJECT_ROOT / "data"
SAMPLE_VIDEOS_DIR = DATA_DIR / "sample_videos"
THUMBNAILS_DIR = DATA_DIR / "thumbnails"
TEST_OUTPUTS_DIR = DATA_DIR / "test_outputs"
DB_PATH = DATA_DIR / "godseye.db"


class Settings(BaseSettings):
    """Runtime settings for the GodsEyE backend."""

    model_config = SettingsConfigDict(
        env_prefix="GODSEYE_",
        env_file=str(ENV_FILE_PATH),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    host: str = "127.0.0.1"
    port: int = 8000
    cors_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:5173", "http://127.0.0.1:5173"]
    )

    yolo_model: str = "yolo11n.pt"
    yolo_conf: float = 0.35
    yolo_imgsz: int = 640
    default_frame_skip: int = 1

    jpeg_quality: int = 80
    max_stream_width: int = 1280
    rtsp_reconnect_delays: list[float] = Field(
        default_factory=lambda: [1.0, 2.0, 5.0, 10.0, 15.0]
    )

    # Event Engine & Retention (Milestone B)
    stationary_seconds: float = 10.0
    stationary_iou_threshold: float = 0.85
    containment_overlap_threshold: float = 0.85
    retention_days: int = 7
    max_storage_mb: int = 512

    # VLM Providers (Milestone C) — keys live only in backend/.env
    vlm_provider: str = "gemini"
    vlm_interval_sec: float = 2.0
    vlm_min_gap_sec: float = 5.0
    vlm_heartbeat_sec: float = 30.0
    gemini_api_key: str = Field(
        default="",
        validation_alias=AliasChoices("GEMINI_API_KEY", "GODSEYE_GEMINI_API_KEY"),
    )
    gemini_model: str = Field(
        default="",
        validation_alias=AliasChoices("GEMINI_MODEL", "GODSEYE_GEMINI_MODEL"),
    )
    anthropic_api_key: str = Field(
        default="",
        validation_alias=AliasChoices("ANTHROPIC_API_KEY", "GODSEYE_ANTHROPIC_API_KEY"),
    )
    anthropic_model: str = "claude-3-5-haiku-latest"
    qwen_base_url: str = "http://127.0.0.1:11434/v1"
    qwen_model: str = "qwen2.5vl:3b"

    project_root: Path = PROJECT_ROOT
    backend_root: Path = BACKEND_ROOT
    env_file_path: Path = ENV_FILE_PATH
    data_dir: Path = DATA_DIR
    sample_videos_dir: Path = SAMPLE_VIDEOS_DIR
    thumbnails_dir: Path = THUMBNAILS_DIR
    test_outputs_dir: Path = TEST_OUTPUTS_DIR
    db_path: Path = DB_PATH


def read_backend_env_values() -> dict[str, str]:
    """Read current values from backend/.env without logging or caching secrets."""
    if not ENV_FILE_PATH.exists():
        return {}
    raw = dotenv_values(ENV_FILE_PATH)
    return {k: (v or "") for k, v in raw.items() if k is not None}


settings = Settings()
