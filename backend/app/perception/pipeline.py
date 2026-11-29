"""Perception loop consuming latest captured frames, running YOLO+ByteTrack, and emitting events."""

from __future__ import annotations

import logging
import os
import threading
import time
from typing import TYPE_CHECKING, Any

from app.capture.base import (
    AnnotatedFramePacket,
    LatestSlot,
    SourceRuntimeConfig,
    TrackDetection,
)
from app.capture.worker import CaptureWorker
from app.config import settings
from app.perception.detector import YoloByteTracker
from app.perception.overlay import encode_raw_jpeg, render_overlay_and_encode

if TYPE_CHECKING:
    from app.events.bus import EventBus
    from app.events.engine import EventEngine
    from app.modules.registry import ModuleRegistry

logger = logging.getLogger(__name__)


class PerceptionPipeline:
    """Runs detection/tracking on newest captured frames with configurable frame_skip."""

    def __init__(
        self,
        config: SourceRuntimeConfig,
        capture_worker: CaptureWorker,
        detector: YoloByteTracker,
        *,
        event_engine: EventEngine | None = None,
        event_bus: EventBus | None = None,
        module_registry: ModuleRegistry | None = None,
    ) -> None:
        self.config = config
        self.capture_worker = capture_worker
        self.detector = detector
        self.event_engine = event_engine
        self.event_bus = event_bus
        self.module_registry = module_registry
        self.annotated_slot: LatestSlot[AnnotatedFramePacket] = LatestSlot(track_drops=False)

        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._tracker: Any = detector.create_tracker()
        self._consumer_lock = threading.Lock()
        self._stream_consumers: int = 0

        self.detection_fps: float = 0.0
        self.active_tracks: int = 0
        self._last_detections: list[TrackDetection] = []
        self._processed_count: int = 0
        self._last_detect_ts: float | None = None

    def start(self) -> None:
        """Start the background perception thread."""
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._run_loop,
            name=f"percept-{self.config.id[:8]}",
            daemon=True,
        )
        self._thread.start()

    def stop(self, timeout: float = 3.0) -> None:
        """Stop the background perception thread."""
        self._stop_event.set()
        self.annotated_slot.clear()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=timeout)
        self._thread = None

    def reset_tracker(self) -> None:
        """Reset session-scoped ByteTrack state (e.g., on source restart)."""
        self._tracker = self.detector.create_tracker()
        self._last_detections = []
        self.active_tracks = 0
        if self.event_engine is not None:
            self.event_engine.reset_source(self.config.id)
        if self.module_registry is not None:
            self.module_registry.reset_source(self.config.id)

    def enter_stream_consumer(self) -> None:
        """Register an active browser stream consumer (WS or MJPEG)."""
        with self._consumer_lock:
            self._stream_consumers += 1

    def exit_stream_consumer(self) -> None:
        """Unregister an active browser stream consumer."""
        with self._consumer_lock:
            self._stream_consumers = max(0, self._stream_consumers - 1)

    def ensure_packet_jpeg(self, packet: AnnotatedFramePacket) -> bytes:
        """Render annotated JPEG lazily if frame was captured without stream consumers."""
        if packet.jpeg_bytes:
            return packet.jpeg_bytes
        if packet.source_bgr is None:
            return b""
        roi_polygons = (
            self.module_registry.get_active_zones(self.config.id)
            if self.module_registry is not None
            else None
        )
        jpeg_bytes, out_w, out_h = render_overlay_and_encode(
            packet.source_bgr,
            packet.detections,
            frame_id=packet.frame_id,
            capture_fps=packet.capture_fps,
            detection_fps=packet.detection_fps,
            dropped_frames=packet.capture_dropped_frames,
            roi_polygons=roi_polygons,
        )
        packet.jpeg_bytes = jpeg_bytes
        packet.width = out_w
        packet.height = out_h
        return jpeg_bytes

    def _run_loop(self) -> None:
        last_capture_seq = 0
        detect_trace_fp = None
        if os.environ.get("GODSEYE_DETECT_TRACE") == "1":
            run_tag = os.environ.get(
                "GODSEYE_DETECT_TRACE_RUN",
                os.environ.get("GODSEYE_CAPTURE_TRACE_RUN", "run"),
            )
            trace_path = settings.test_outputs_dir / "detect_trace" / f"detections_{run_tag}.csv"
            trace_path.parent.mkdir(parents=True, exist_ok=True)
            detect_trace_fp = trace_path.open("w", encoding="utf-8", buffering=1)
            detect_trace_fp.write(
                "source_id,frame_id,wall_ms,mono_s,class_name,track_id,confidence,x1,y1,x2,y2\n"
            )

        stage_trace_fp = None
        if os.environ.get("GODSEYE_STAGE_TRACE") == "1":
            stage_run_tag = os.environ.get("GODSEYE_STAGE_TRACE_RUN", "run")
            stage_path = settings.test_outputs_dir / "sources2" / f"stage_{stage_run_tag}.csv"
            stage_path.parent.mkdir(parents=True, exist_ok=True)
            stage_trace_fp = stage_path.open("w", encoding="utf-8", buffering=1)
            stage_trace_fp.write(
                "source_id,frame_id,width,height,decode_read_ms,preprocess_ms,"
                "yolo_tracker_ms,overlay_draw_ms,jpeg_encode_ms,raw_jpeg_ms,"
                "event_engine_ms,pipeline_total_ms\n"
            )

        try:
            while not self._stop_event.is_set():
                item = self.capture_worker.latest_slot.get_latest(
                    last_capture_seq,
                    timeout=0.25,
                    mark_consumed=True,
                )
                if item is None:
                    continue

                new_seq, packet = item
                last_capture_seq = new_seq
                t_pipe0 = time.perf_counter()
                preprocess_ms = 0.0
                yolo_tracker_ms = 0.0

                skip = max(1, self.config.frame_skip)
                should_detect = (self._processed_count % skip) == 0
                self._processed_count += 1

                if should_detect:
                    t_det0 = time.perf_counter()
                    try:
                        detections = self.detector.track_frame(packet.bgr, self._tracker)
                        self._last_detections = detections
                    except Exception as exc:  # pragma: no cover - defensive runtime guard
                        logger.exception("Detection failed for source %s: %s", self.config.id, exc)
                        detections = self._last_detections
                    det_wall_ms = (time.perf_counter() - t_det0) * 1000.0
                    det_timings = getattr(self.detector, "last_stage_timings", None)
                    if isinstance(det_timings, dict) and "yolo_tracker_ms" in det_timings:
                        preprocess_ms = float(det_timings.get("preprocess_ms", 0.0))
                        yolo_tracker_ms = float(det_timings.get("yolo_tracker_ms", det_wall_ms))
                    else:
                        yolo_tracker_ms = det_wall_ms

                    if detect_trace_fp is not None:
                        if detections:
                            for det in detections:
                                x1, y1, x2, y2 = det.bbox_xyxy
                                detect_trace_fp.write(
                                    f"{self.config.id},{packet.frame_id},{packet.wall_time_ms},"
                                    f"{packet.timestamp_mono:.6f},{det.class_name},{det.track_id},"
                                    f"{det.confidence:.4f},{x1},{y1},{x2},{y2}\n"
                                )
                        else:
                            detect_trace_fp.write(
                                f"{self.config.id},{packet.frame_id},{packet.wall_time_ms},"
                                f"{packet.timestamp_mono:.6f},,,,,,,\n"
                            )

                    now_mono = time.monotonic()
                    if self._last_detect_ts is not None:
                        dt = now_mono - self._last_detect_ts
                        if dt > 0.0:
                            inst = 1.0 / dt
                            self.detection_fps = (
                                inst
                                if self.detection_fps == 0.0
                                else (0.85 * self.detection_fps + 0.15 * inst)
                            )
                    self._last_detect_ts = now_mono
                else:
                    detections = self._last_detections

                self.active_tracks = len(detections)
                total_dropped = (
                    self.capture_worker.latest_slot.dropped_count
                    + self.annotated_slot.dropped_count
                )

                roi_polygons = (
                    self.module_registry.get_active_zones(self.config.id)
                    if self.module_registry is not None
                    else None
                )

                with self._consumer_lock:
                    has_consumers = self._stream_consumers > 0

                overlay_timings: dict[str, float] | None = None
                if has_consumers:
                    overlay_timings = {} if stage_trace_fp is not None else None
                    jpeg_bytes, out_w, out_h = render_overlay_and_encode(
                        packet.bgr,
                        detections,
                        frame_id=packet.frame_id,
                        capture_fps=self.capture_worker.capture_fps,
                        detection_fps=self.detection_fps,
                        dropped_frames=total_dropped,
                        roi_polygons=roi_polygons,
                        stage_timings=overlay_timings,
                    )
                else:
                    jpeg_bytes = b""
                    if packet.width > settings.max_stream_width:
                        out_w = settings.max_stream_width
                        out_h = max(1, int(round(packet.height * (out_w / float(packet.width)))))
                    else:
                        out_w, out_h = packet.width, packet.height
                raw_jpeg_ms = 0.0

                event_engine_ms = 0.0
                if should_detect and self.event_bus is not None:
                    t_ev0 = time.perf_counter()
                    all_candidates = []
                    if self.event_engine is not None:
                        try:
                            all_candidates.extend(self.event_engine.process_detections(packet, detections))
                        except Exception as exc:  # pragma: no cover - defensive runtime guard
                            logger.exception("EventEngine error for source %s: %s", self.config.id, exc)
                    if self.module_registry is not None:
                        try:
                            all_candidates.extend(self.module_registry.evaluate_frame(packet, detections))
                        except Exception as exc:  # pragma: no cover - defensive runtime guard
                            logger.exception("ModuleRegistry error for source %s: %s", self.config.id, exc)

                    if all_candidates and not jpeg_bytes:
                        jpeg_bytes, out_w, out_h = render_overlay_and_encode(
                            packet.bgr,
                            detections,
                            frame_id=packet.frame_id,
                            capture_fps=self.capture_worker.capture_fps,
                            detection_fps=self.detection_fps,
                            dropped_frames=total_dropped,
                            roi_polygons=roi_polygons,
                        )
                    for cand in all_candidates:
                        self.event_bus.publish_threadsafe(
                            "candidate_event",
                            {"candidate": cand, "jpeg_bytes": jpeg_bytes},
                        )
                    event_engine_ms = (time.perf_counter() - t_ev0) * 1000.0

                annotated = AnnotatedFramePacket(
                    source_id=self.config.id,
                    frame_id=packet.frame_id,
                    captured_wall_time_ms=packet.wall_time_ms,
                    processed_wall_time_ms=int(time.time() * 1000),
                    jpeg_bytes=jpeg_bytes,
                    width=out_w,
                    height=out_h,
                    capture_fps=self.capture_worker.capture_fps,
                    detection_fps=self.detection_fps,
                    capture_dropped_frames=total_dropped,
                    inference_ran=should_detect,
                    detections=detections,
                    raw_jpeg_bytes=None,
                    source_bgr=packet.bgr,
                )
                self.annotated_slot.put(annotated)
                if stage_trace_fp is not None:
                    total_pipe_ms = (time.perf_counter() - t_pipe0) * 1000.0
                    draw_ms = (overlay_timings or {}).get("overlay_draw_ms", 0.0)
                    enc_ms = (overlay_timings or {}).get("jpeg_encode_ms", 0.0)
                    stage_trace_fp.write(
                        f"{self.config.id},{packet.frame_id},{packet.width},{packet.height},"
                        f"{packet.read_ms:.3f},{preprocess_ms:.3f},{yolo_tracker_ms:.3f},"
                        f"{draw_ms:.3f},{enc_ms:.3f},{raw_jpeg_ms:.3f},"
                        f"{event_engine_ms:.3f},{total_pipe_ms:.3f}\n"
                    )
        finally:
            if detect_trace_fp is not None:
                detect_trace_fp.close()
            if stage_trace_fp is not None:
                stage_trace_fp.close()
