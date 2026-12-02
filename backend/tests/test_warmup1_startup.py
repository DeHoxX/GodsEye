"""Warmup 1 Step 4 tests: startup dummy inference warm-up without DB/event side effects."""

from __future__ import annotations

import logging
import threading
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app import main as app_main
from app.config import settings
from app.perception.detector import YoloByteTracker
from app.vlm.base import (
    ChatContextItem,
    DetectorSummary,
    ProviderHealth,
    VLMDescriptionResult,
    VLMProvider,
    VLMQueryResult,
)


class _DummyVLMProvider(VLMProvider):
    provider_name = "gemini"

    async def describe_scene(
        self,
        frame_jpeg: bytes,
        detector_summary: DetectorSummary,
        recent_events: list[dict[str, Any]],
    ) -> VLMDescriptionResult:
        return VLMDescriptionResult(
            summary="dummy",
            provider=self.provider_name,
            model="dummy",
            latency_ms=1,
            disclaimer="",
        )

    async def answer_query(
        self,
        question: str,
        context_items: list[ChatContextItem],
        *,
        strict_retry: bool = False,
    ) -> VLMQueryResult:
        return VLMQueryResult(answer="none", cited_ids=[])

    async def health_check(self) -> ProviderHealth:
        return ProviderHealth(
            provider=self.provider_name,
            model="dummy",
            status="healthy",
            detail="dummy",
            key_configured=True,
        )


def test_app_startup_runs_one_warmup_inference_without_side_effects(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """App startup must execute exactly one detector warm-up call and write zero DB/event/thumbnail artifacts."""
    monkeypatch.setattr(settings, "db_path", tmp_path / "warmup_ok.db")
    monkeypatch.setattr(settings, "thumbnails_dir", tmp_path / "thumbs")
    monkeypatch.setattr(settings, "sample_videos_dir", tmp_path / "videos")
    monkeypatch.setattr(app_main, "create_vlm_provider", lambda: _DummyVLMProvider())

    created_stubs: list[Any] = []

    class _StubDetector:
        def __init__(self) -> None:
            self.warmup_calls = 0
            self.track_calls = 0
            self.device_info = {
                "device": "cuda:0",
                "device_name": "Stub GPU",
                "cuda_available": True,
                "fp16_enabled": True,
                "yolo_model": "yolo11n.pt",
                "torch_version": "stub",
            }
            created_stubs.append(self)

        def create_tracker(self) -> object:
            return object()

        def warmup(self) -> None:
            self.warmup_calls += 1

        def track_frame(self, frame_bgr: np.ndarray, tracker: Any) -> list[Any]:
            self.track_calls += 1
            return []

    monkeypatch.setattr(app_main, "YoloByteTracker", _StubDetector)

    with TestClient(app_main.app) as client:
        assert len(created_stubs) == 1
        assert created_stubs[0].warmup_calls == 1
        assert created_stubs[0].track_calls == 0

        health = client.get("/api/health")
        assert health.status_code == 200
        assert client.get("/api/events?limit=20").json() == []
        assert client.get("/api/descriptions?limit=20").json() == []
        assert client.get("/api/sources").json() == []
        assert list((tmp_path / "thumbs").glob("*")) == []


def test_app_startup_continues_when_warmup_raises_warning(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """A failing detector warm-up must log a WARNING and allow FastAPI startup to succeed."""
    monkeypatch.setattr(settings, "db_path", tmp_path / "warmup_fail.db")
    monkeypatch.setattr(settings, "thumbnails_dir", tmp_path / "thumbs")
    monkeypatch.setattr(settings, "sample_videos_dir", tmp_path / "videos")
    monkeypatch.setattr(app_main, "create_vlm_provider", lambda: _DummyVLMProvider())

    class _FailingWarmupDetector:
        def __init__(self) -> None:
            self.warmup_attempts = 0
            self.device_info = {
                "device": "cpu",
                "device_name": "Stub CPU",
                "cuda_available": False,
                "fp16_enabled": False,
                "yolo_model": "yolo11n.pt",
                "torch_version": "stub",
            }

        def create_tracker(self) -> object:
            return object()

        def warmup(self) -> None:
            self.warmup_attempts += 1
            raise RuntimeError("synthetic warmup failure")

    monkeypatch.setattr(app_main, "YoloByteTracker", _FailingWarmupDetector)

    with caplog.at_level(logging.WARNING, logger="app.main"):
        with TestClient(app_main.app) as client:
            assert app_main.app.state.detector.warmup_attempts == 1
            res = client.get("/api/health")
            assert res.status_code == 200

    warnings = [r for r in caplog.records if r.levelno == logging.WARNING and "warm-up" in r.getMessage().lower()]
    assert len(warnings) >= 1


def test_yolo_tracker_warmup_uses_blank_imgsz_frame_without_tracker_update() -> None:
    """YoloByteTracker.warmup must predict once on a blank imgsz x imgsz BGR frame with zero side effects."""
    calls: list[dict[str, Any]] = []

    class _FakeModel:
        def predict(self, img: np.ndarray, **kwargs: Any) -> list[Any]:
            calls.append({"img": img.copy(), "kwargs": kwargs})
            return []

    tracker = YoloByteTracker.__new__(YoloByteTracker)
    tracker._model_name = "yolo11n.pt"
    tracker._conf = settings.yolo_conf
    tracker._imgsz = settings.yolo_imgsz
    tracker._infer_lock = threading.Lock()
    tracker.last_stage_timings = {}
    tracker.cuda_available = True
    tracker.device = "cuda:0"
    tracker.fp16_enabled = True
    tracker._model = _FakeModel()

    tracker.warmup()

    assert len(calls) == 1
    img = calls[0]["img"]
    kwargs = calls[0]["kwargs"]
    assert img.shape == (settings.yolo_imgsz, settings.yolo_imgsz, 3)
    assert img.dtype == np.uint8
    assert int(img.max()) == 0
    assert kwargs["imgsz"] == settings.yolo_imgsz
    assert kwargs["device"] == "cuda:0"
    assert kwargs["quantize"] == 16
    assert kwargs["verbose"] is False
    assert tracker.last_stage_timings == {}
