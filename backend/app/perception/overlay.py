"""OpenCV detection overlay renderer and JPEG encoder."""

from __future__ import annotations

import cv2
import numpy as np

from app.capture.base import TrackDetection
from app.config import settings

# Neutral high-contrast palette for Milestone A (green theme tokens come in Milestone D).
_PALETTE: tuple[tuple[int, int, int], ...] = (
    (72, 199, 142),
    (235, 168, 52),
    (86, 180, 233),
    (240, 128, 128),
    (178, 140, 255),
    (80, 210, 210),
)


def _color_for_track(track_id: int) -> tuple[int, int, int]:
    return _PALETTE[abs(track_id) % len(_PALETTE)]


def render_overlay_and_encode(
    frame_bgr: np.ndarray,
    detections: list[TrackDetection],
    *,
    frame_id: int,
    capture_fps: float,
    detection_fps: float,
    dropped_frames: int,
) -> tuple[bytes, int, int]:
    """Draw bounding boxes, track IDs, and FPS HUD onto a copy of ``frame_bgr``.

    Returns ``(jpeg_bytes, output_width, output_height)``.
    """
    canvas = frame_bgr.copy()
    h, w = canvas.shape[:2]

    for det in detections:
        x1, y1, x2, y2 = det.bbox_xyxy
        x1 = max(0, min(w - 1, x1))
        y1 = max(0, min(h - 1, y1))
        x2 = max(0, min(w - 1, x2))
        y2 = max(0, min(h - 1, y2))
        color = _color_for_track(det.track_id)

        cv2.rectangle(canvas, (x1, y1), (x2, y2), color, 2)

        label = f"{det.class_name} #{det.track_id} {det.confidence:.2f}"
        (tw, th), baseline = cv2.getTextSize(
            label, cv2.FONT_HERSHEY_SIMPLEX, 0.55, 2
        )
        pill_top = max(0, y1 - th - baseline - 8)
        pill_bottom = max(th + baseline + 8, y1)
        pill_right = min(w - 1, x1 + tw + 10)
        cv2.rectangle(canvas, (x1, pill_top), (pill_right, pill_bottom), color, -1)
        cv2.putText(
            canvas,
            label,
            (x1 + 5, pill_bottom - baseline - 4),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.55,
            (15, 15, 15),
            2,
            cv2.LINE_AA,
        )

    hud_text = (
        f"FPS: {capture_fps:.1f} | DET FPS: {detection_fps:.1f} | "
        f"TRACKS: {len(detections)} | DROPPED: {dropped_frames} | FRAME #{frame_id}"
    )
    (hw, hh), h_base = cv2.getTextSize(
        hud_text, cv2.FONT_HERSHEY_SIMPLEX, 0.55, 2
    )
    cv2.rectangle(canvas, (8, 8), (min(w - 8, 22 + hw), 22 + hh + h_base), (20, 20, 20), -1)
    cv2.putText(
        canvas,
        hud_text,
        (14, 16 + hh),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.55,
        (245, 245, 245),
        2,
        cv2.LINE_AA,
    )

    if w > settings.max_stream_width:
        scale = settings.max_stream_width / float(w)
        out_w = settings.max_stream_width
        out_h = max(1, int(round(h * scale)))
        canvas = cv2.resize(canvas, (out_w, out_h), interpolation=cv2.INTER_AREA)
    else:
        out_w, out_h = w, h

    ok, encoded = cv2.imencode(
        ".jpg",
        canvas,
        [int(cv2.IMWRITE_JPEG_QUALITY), settings.jpeg_quality],
    )
    if not ok:
        raise RuntimeError("Failed to JPEG-encode annotated frame")

    return encoded.tobytes(), out_w, out_h
