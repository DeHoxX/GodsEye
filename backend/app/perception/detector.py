"""Ultralytics YOLO + per-source ByteTrack tracker with automatic CUDA/CPU fallback."""

from __future__ import annotations

import logging
import os
import threading
import time
from pathlib import Path
from typing import Any

from app.capture.base import TrackDetection
from app.config import settings

# Keep Ultralytics settings inside the project data folder so runs never fail in restricted environments.
_yolo_cfg_dir = settings.data_dir / ".ultralytics"
_yolo_cfg_dir.mkdir(parents=True, exist_ok=True)
os.environ.setdefault("YOLO_CONFIG_DIR", str(_yolo_cfg_dir))

import numpy as np
import cv2
import torch
from ultralytics import YOLO
from ultralytics.trackers.byte_tracker import BYTETracker
from ultralytics.utils import YAML, IterableSimpleNamespace
from ultralytics.utils.checks import check_yaml

logger = logging.getLogger(__name__)


class YoloByteTracker:
    """Shared YOLO detector paired with isolated per-source ByteTrack instances.

    Strictly emits COCO object classes and session-scoped integer track IDs
    (zero face detection or biometric embeddings).
    """

    def __init__(
        self,
        model_name: str | None = None,
        conf: float | None = None,
        imgsz: int | None = None,
    ) -> None:
        self._model_name = model_name or settings.yolo_model
        self._conf = conf if conf is not None else settings.yolo_conf
        self._imgsz = imgsz if imgsz is not None else settings.yolo_imgsz
        self._infer_lock = threading.Lock()
        self.last_stage_timings: dict[str, float] = {}

        self.cuda_available = bool(torch.cuda.is_available())
        self.device = "cuda:0" if self.cuda_available else "cpu"
        self.device_name = (
            torch.cuda.get_device_name(0) if self.cuda_available else "CPU"
        )
        self.fp16_enabled = self.cuda_available
        self.torch_version = str(torch.__version__)

        model_path = self._resolve_model_path(self._model_name)
        self._model = YOLO(model_path)
        try:
            self._model.to(self.device)
        except Exception as exc:  # pragma: no cover - defensive GPU fallback
            logger.warning(
                "Could not move YOLO model to %s (%s); falling back to CPU.",
                self.device,
                exc,
            )
            self.cuda_available = False
            self.device = "cpu"
            self.device_name = "CPU (CUDA fallback)"
            self.fp16_enabled = False
            self._model.to("cpu")

        self._tracker_cfg = YAML.load(check_yaml("bytetrack.yaml"))
        self._tracker_cfg.update(
            {
                "track_buffer": 45,
                "track_high_thresh": 0.45,
                "track_low_thresh": 0.15,
                "new_track_thresh": 0.45,
                "match_thresh": 0.70,
                "fuse_score": True,
            }
        )

    @staticmethod
    def _resolve_model_path(model_name: str) -> str:
        candidate = Path(model_name)
        if candidate.is_absolute() or candidate.exists():
            return str(candidate)
        root_candidate = settings.project_root / model_name
        if root_candidate.exists():
            return str(root_candidate)
        return model_name

    @property
    def device_info(self) -> dict[str, Any]:
        return {
            "device": self.device,
            "device_name": self.device_name,
            "cuda_available": self.cuda_available,
            "fp16_enabled": self.fp16_enabled,
            "yolo_model": self._model_name,
            "torch_version": self.torch_version,
        }

    def create_tracker(self) -> BYTETracker:
        """Create an isolated ByteTrack tracker for a single video source."""
        args = IterableSimpleNamespace(**self._tracker_cfg)
        return BYTETracker(args)

    def _predict_frame(self, frame_bgr: np.ndarray) -> Any:
        """Run thread-safe YOLO model prediction on a BGR frame."""
        with self._infer_lock:
            return self._model.predict(
                frame_bgr,
                conf=self._conf,
                imgsz=self._imgsz,
                device=self.device,
                quantize=16 if self.fp16_enabled else 32,
                verbose=False,
            )

    def warmup(self) -> None:
        """Run one dummy inference on a blank frame to warm model/CUDA kernels before streaming."""
        size = max(1, int(self._imgsz))
        blank = np.zeros((size, size, 3), dtype=np.uint8)
        self._predict_frame(blank)

    def track_frame(
        self,
        frame_bgr: np.ndarray,
        tracker: BYTETracker,
    ) -> list[TrackDetection]:
        """Run YOLO inference under lock and update the source's ByteTrack state."""
        t0 = time.perf_counter()
        orig_h, orig_w = frame_bgr.shape[:2]
        det_bgr = frame_bgr
        scale_x = 1.0
        scale_y = 1.0
        explicit_pre_ms = 0.0
        if orig_w > settings.max_stream_width:
            t_res0 = time.perf_counter()
            det_w = settings.max_stream_width
            det_h = max(1, int(round(orig_h * (det_w / float(orig_w)))))
            det_bgr = cv2.resize(frame_bgr, (det_w, det_h), interpolation=cv2.INTER_AREA)
            scale_x = orig_w / float(det_w)
            scale_y = orig_h / float(det_h)
            explicit_pre_ms = (time.perf_counter() - t_res0) * 1000.0

        results = self._predict_frame(det_bgr)

        result = results[0]
        speed = getattr(result, "speed", None)
        ultra_pre_ms = float(speed.get("preprocess", 0.0)) if isinstance(speed, dict) else 0.0
        pre_ms = explicit_pre_ms + ultra_pre_ms
        names = result.names
        boxes = result.boxes
        det_np = boxes.cpu().numpy() if boxes is not None else None
        if det_np is None:
            total_ms = (time.perf_counter() - t0) * 1000.0
            self.last_stage_timings = {
                "preprocess_ms": pre_ms,
                "yolo_tracker_ms": max(0.0, total_ms - pre_ms),
            }
            return []

        tracked = tracker.update(det_np, det_bgr)
        total_ms = (time.perf_counter() - t0) * 1000.0
        self.last_stage_timings = {
            "preprocess_ms": pre_ms,
            "yolo_tracker_ms": max(0.0, total_ms - pre_ms),
        }
        if tracked is None or len(tracked) == 0:
            return []

        detections: list[TrackDetection] = []
        for row in tracked:
            x1, y1, x2, y2, track_id, score, cls_id = row[:7]
            cls_int = int(cls_id)
            cls_name = (
                names.get(cls_int, str(cls_int))
                if isinstance(names, dict)
                else str(names[cls_int])
            )
            if scale_x != 1.0 or scale_y != 1.0:
                bbox = (
                    int(round(x1 * scale_x)),
                    int(round(y1 * scale_y)),
                    int(round(x2 * scale_x)),
                    int(round(y2 * scale_y)),
                )
            else:
                bbox = (int(x1), int(y1), int(x2), int(y2))
            detections.append(
                TrackDetection(
                    track_id=int(track_id),
                    class_id=cls_int,
                    class_name=cls_name,
                    confidence=float(score),
                    bbox_xyxy=bbox,
                )
            )
        return detections
