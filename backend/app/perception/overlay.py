"""OpenCV detection overlay renderer and JPEG encoder with GodsEyE green palette."""

from __future__ import annotations

import time

import cv2
import numpy as np

from app.capture.base import TrackDetection
from app.config import settings

# OpenCV uses BGR byte ordering:
# - #10B981 (primary emerald accent) -> BGR (129, 185, 16)
# - #A3E635 (lime accent for track IDs) -> BGR (53, 230, 163)
# - #04120C (deep canvas background) -> BGR (12, 18, 4)
# - #ECFDF5 (primary crisp text) -> BGR (245, 253, 236)
BOX_COLOR_BGR = (129, 185, 16)
TRACK_ID_COLOR_BGR = (53, 230, 163)
PILL_BG_BGR = (12, 18, 4)
HUD_TEXT_BGR = (245, 253, 236)


def render_overlay_and_encode(
    frame_bgr: np.ndarray,
    detections: list[TrackDetection],
    *,
    frame_id: int,
    capture_fps: float,
    detection_fps: float,
    dropped_frames: int,
    roi_polygons: list[list[list[float]]] | None = None,
    stage_timings: dict[str, float] | None = None,
) -> tuple[bytes, int, int]:
    """Draw emerald (#10B981) bounding boxes, lime (#A3E635) track IDs, and optional ROI polygons.

    Returns ``(jpeg_bytes, output_width, output_height)``.
    """
    t_draw0 = time.perf_counter()
    orig_h, orig_w = frame_bgr.shape[:2]
    if orig_w > settings.max_stream_width:
        scale = settings.max_stream_width / float(orig_w)
        out_w = settings.max_stream_width
        out_h = max(1, int(round(orig_h * scale)))
        canvas = cv2.resize(frame_bgr, (out_w, out_h), interpolation=cv2.INTER_AREA)
    else:
        scale = 1.0
        out_w, out_h = orig_w, orig_h
        canvas = frame_bgr.copy()
    h, w = out_h, out_w

    if roi_polygons:
        for poly in roi_polygons:
            if len(poly) < 3:
                continue
            pts = np.array(
                [[int(round(pt[0] * w)), int(round(pt[1] * h))] for pt in poly],
                dtype=np.int32,
            ).reshape((-1, 1, 2))
            cv2.polylines(canvas, [pts], isClosed=True, color=TRACK_ID_COLOR_BGR, thickness=2, lineType=cv2.LINE_AA)
            rx, ry = int(pts[0][0][0]), int(pts[0][0][1])
            cv2.putText(
                canvas,
                "ROI",
                (max(4, rx + 4), max(16, ry + 16)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.45,
                TRACK_ID_COLOR_BGR,
                1,
                cv2.LINE_AA,
            )

    for det in detections:
        x1, y1, x2, y2 = det.bbox_xyxy
        if scale != 1.0:
            x1 = int(round(x1 * scale))
            y1 = int(round(y1 * scale))
            x2 = int(round(x2 * scale))
            y2 = int(round(y2 * scale))
        x1 = max(0, min(w - 1, x1))
        y1 = max(0, min(h - 1, y1))
        x2 = max(0, min(w - 1, x2))
        y2 = max(0, min(h - 1, y2))

        cv2.rectangle(canvas, (x1, y1), (x2, y2), BOX_COLOR_BGR, 2)

        track_tag = f"#{det.track_id}"
        rest_tag = f" {det.class_name} {det.confidence:.2f}"
        (id_w, id_h), id_base = cv2.getTextSize(
            track_tag, cv2.FONT_HERSHEY_SIMPLEX, 0.55, 2
        )
        (rw, rh), r_base = cv2.getTextSize(
            rest_tag, cv2.FONT_HERSHEY_SIMPLEX, 0.50, 1
        )
        th = max(id_h, rh)
        baseline = max(id_base, r_base)

        pill_top = max(0, y1 - th - baseline - 8)
        pill_bottom = max(th + baseline + 8, y1)
        pill_right = min(w - 1, x1 + id_w + rw + 14)

        cv2.rectangle(canvas, (x1, pill_top), (pill_right, pill_bottom), PILL_BG_BGR, -1)
        cv2.rectangle(canvas, (x1, pill_top), (pill_right, pill_bottom), BOX_COLOR_BGR, 1)

        text_y = pill_bottom - baseline - 4
        cv2.putText(
            canvas,
            track_tag,
            (x1 + 5, text_y),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.55,
            TRACK_ID_COLOR_BGR,
            2,
            cv2.LINE_AA,
        )
        cv2.putText(
            canvas,
            rest_tag,
            (x1 + 5 + id_w, text_y),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.50,
            HUD_TEXT_BGR,
            1,
            cv2.LINE_AA,
        )

    hud_text = (
        f"FPS: {capture_fps:.1f} | DET FPS: {detection_fps:.1f} | "
        f"TRACKS: {len(detections)} | DROPPED: {dropped_frames} | FRAME #{frame_id}"
    )
    (hw, hh), h_base = cv2.getTextSize(
        hud_text, cv2.FONT_HERSHEY_SIMPLEX, 0.52, 1
    )
    cv2.rectangle(canvas, (8, 8), (min(w - 8, 22 + hw), 22 + hh + h_base), PILL_BG_BGR, -1)
    cv2.rectangle(canvas, (8, 8), (min(w - 8, 22 + hw), 22 + hh + h_base), BOX_COLOR_BGR, 1)
    cv2.putText(
        canvas,
        hud_text,
        (14, 16 + hh),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.52,
        HUD_TEXT_BGR,
        1,
        cv2.LINE_AA,
    )

    t_draw1 = time.perf_counter()

    ok, encoded = cv2.imencode(
        ".jpg",
        canvas,
        [int(cv2.IMWRITE_JPEG_QUALITY), settings.jpeg_quality],
    )
    if not ok:
        raise RuntimeError("Failed to JPEG-encode annotated frame")
    t_enc1 = time.perf_counter()
    if stage_timings is not None:
        stage_timings["overlay_draw_ms"] = (t_draw1 - t_draw0) * 1000.0
        stage_timings["jpeg_encode_ms"] = (t_enc1 - t_draw1) * 1000.0

    return encoded.tobytes(), out_w, out_h


def encode_raw_jpeg(bgr: np.ndarray) -> bytes:
    """Encode an unannotated BGR frame to JPEG for VLM consumption."""
    h, w = bgr.shape[:2]
    canvas = bgr
    if w > settings.max_stream_width:
        scale = settings.max_stream_width / float(w)
        out_w = settings.max_stream_width
        out_h = max(1, int(round(h * scale)))
        canvas = cv2.resize(bgr, (out_w, out_h), interpolation=cv2.INTER_AREA)

    ok, encoded = cv2.imencode(
        ".jpg",
        canvas,
        [int(cv2.IMWRITE_JPEG_QUALITY), settings.jpeg_quality],
    )
    if not ok:
        raise RuntimeError("Failed to JPEG-encode raw frame")

    return encoded.tobytes()
