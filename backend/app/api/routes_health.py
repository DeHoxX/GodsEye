"""Health, compute-device, and VLM readiness diagnostics endpoint."""

from __future__ import annotations

from fastapi import APIRouter, Request

from app.capture.base import HealthResponse
from app.config import settings

router = APIRouter(prefix="/api", tags=["health"])


@router.get("/health", response_model=HealthResponse)
async def get_health(request: Request) -> HealthResponse:
    """Return backend health, active source count, GPU/CPU details, and VLM readiness."""
    detector = request.app.state.detector
    manager = request.app.state.source_manager
    vlm_worker = getattr(request.app.state, "vlm_worker", None)
    info = detector.device_info
    test_video = settings.sample_videos_dir / "test.mp4"

    if vlm_worker is not None:
        if hasattr(vlm_worker, "get_cached_health"):
            vlm_health = vlm_worker.get_cached_health()
        else:
            vlm_health = await vlm_worker.check_health()
        vlm_status = vlm_health.status
        vlm_provider = vlm_health.provider
        vlm_model = vlm_health.model
        vlm_detail = vlm_health.detail
        vlm_key_configured = vlm_health.key_configured
        vlm_last_ok_at = vlm_health.last_ok_at
        vlm_last_error = vlm_health.last_error
        vlm_dict = vlm_health.model_dump()
    else:
        vlm_status = "unknown"
        vlm_provider = settings.vlm_provider
        vlm_model = ""
        vlm_detail = "VLM worker not initialized"
        vlm_key_configured = False
        vlm_last_ok_at = None
        vlm_last_error = None
        vlm_dict = {
            "provider": vlm_provider,
            "model": vlm_model,
            "status": vlm_status,
            "detail": vlm_detail,
            "key_configured": vlm_key_configured,
            "last_ok_at": vlm_last_ok_at,
            "last_error": vlm_last_error,
        }

    return HealthResponse(
        status="ok",
        device=info["device"],
        device_name=info["device_name"],
        cuda_available=info["cuda_available"],
        fp16_enabled=info["fp16_enabled"],
        yolo_model=info["yolo_model"],
        torch_version=info["torch_version"],
        active_sources=manager.active_count(),
        total_sources=manager.total_count(),
        vlm_status=vlm_status,
        vlm_provider=vlm_provider,
        vlm_model=vlm_model,
        vlm_detail=vlm_detail,
        vlm_key_configured=vlm_key_configured,
        vlm_last_ok_at=vlm_last_ok_at,
        vlm_last_error=vlm_last_error,
        extra={
            "sample_test_video_exists": test_video.exists(),
            "sample_test_video_path": str(test_video),
            "vlm": vlm_dict,
        },
    )
