"""Live WebSocket, MJPEG, and snapshot endpoints for annotated video frames."""

from __future__ import annotations

import asyncio
import json
import struct
from typing import AsyncIterator

from fastapi import APIRouter, HTTPException, Request, WebSocket, WebSocketDisconnect, status
from fastapi.responses import Response, StreamingResponse

from app.capture.base import AnnotatedFramePacket

router = APIRouter(tags=["streams"])


def _encode_ws_packet(packet: AnnotatedFramePacket, skipped_for_client: int) -> bytes:
    header = {
        "frame_id": packet.frame_id,
        "captured_wall_time_ms": packet.captured_wall_time_ms,
        "processed_wall_time_ms": packet.processed_wall_time_ms,
        "capture_fps": round(packet.capture_fps, 2),
        "detection_fps": round(packet.detection_fps, 2),
        "dropped_frames": packet.capture_dropped_frames,
        "stream_skipped_frames": skipped_for_client,
        "active_tracks": len(packet.detections),
        "width": packet.width,
        "height": packet.height,
        "detections": [
            {
                "track_id": d.track_id,
                "class_name": d.class_name,
                "confidence": round(d.confidence, 3),
                "bbox": list(d.bbox_xyxy),
            }
            for d in packet.detections
        ],
    }
    header_bytes = json.dumps(header, separators=(",", ":")).encode("utf-8")
    return struct.pack(">I", len(header_bytes)) + header_bytes + packet.jpeg_bytes


@router.websocket("/ws/sources/{source_id}/stream")
async def stream_ws(websocket: WebSocket, source_id: str) -> None:
    """Push latest annotated frames as binary [4B header_len][JSON][JPEG] packets."""
    manager = websocket.app.state.source_manager
    if not manager.has_source(source_id):
        await websocket.close(code=4404, reason="Source not found")
        return

    await websocket.accept()
    disconnect_event = asyncio.Event()

    async def _watch_disconnect() -> None:
        try:
            while True:
                msg = await websocket.receive()
                if msg.get("type") == "websocket.disconnect":
                    disconnect_event.set()
                    return
        except WebSocketDisconnect:
            disconnect_event.set()
        except Exception:
            disconnect_event.set()

    watcher_task = asyncio.create_task(_watch_disconnect())
    last_seq = 0
    tracked_pipe = None
    try:
        while not disconnect_event.is_set():
            pipeline = manager.get_pipeline(source_id)
            if pipeline is not tracked_pipe:
                if tracked_pipe is not None:
                    tracked_pipe.exit_stream_consumer()
                tracked_pipe = pipeline
                if tracked_pipe is not None:
                    tracked_pipe.enter_stream_consumer()
            if pipeline is None:
                if not manager.has_source(source_id):
                    await websocket.close(code=4404, reason="Source deleted")
                    return
                await asyncio.sleep(0.1)
                continue

            item = await asyncio.to_thread(
                pipeline.annotated_slot.get_latest,
                last_seq,
                0.15,
                True,
            )
            if item is None or disconnect_event.is_set():
                continue

            new_seq, packet = item
            skipped = max(0, new_seq - last_seq - 1) if last_seq > 0 else 0
            last_seq = new_seq
            if not packet.jpeg_bytes:
                await asyncio.to_thread(pipeline.ensure_packet_jpeg, packet)
            payload = _encode_ws_packet(packet, skipped)
            await websocket.send_bytes(payload)
    except WebSocketDisconnect:
        return
    except Exception:
        return
    finally:
        if tracked_pipe is not None:
            tracked_pipe.exit_stream_consumer()
        watcher_task.cancel()
        await asyncio.gather(watcher_task, return_exceptions=True)


@router.get("/api/sources/{source_id}/stream.mjpg")
async def stream_mjpeg(source_id: str, request: Request) -> StreamingResponse:
    """Multipart MJPEG fallback stream reading only the newest annotated frame."""
    manager = request.app.state.source_manager
    if not manager.has_source(source_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Source not found")

    async def frame_generator() -> AsyncIterator[bytes]:
        last_seq = 0
        tracked_pipe = None
        try:
            while True:
                if await request.is_disconnected():
                    break
                pipeline = manager.get_pipeline(source_id)
                if pipeline is not tracked_pipe:
                    if tracked_pipe is not None:
                        tracked_pipe.exit_stream_consumer()
                    tracked_pipe = pipeline
                    if tracked_pipe is not None:
                        tracked_pipe.enter_stream_consumer()
                if pipeline is None:
                    if not manager.has_source(source_id):
                        break
                    await asyncio.sleep(0.1)
                    continue

                item = await asyncio.to_thread(
                    pipeline.annotated_slot.get_latest,
                    last_seq,
                    0.25,
                    True,
                )
                if item is None:
                    continue

                new_seq, packet = item
                last_seq = new_seq
                if not packet.jpeg_bytes:
                    await asyncio.to_thread(pipeline.ensure_packet_jpeg, packet)
                yield (
                    b"--frame\r\n"
                    b"Content-Type: image/jpeg\r\n"
                    + f"Content-Length: {len(packet.jpeg_bytes)}\r\n\r\n".encode("ascii")
                    + packet.jpeg_bytes
                    + b"\r\n"
                )
        finally:
            if tracked_pipe is not None:
                tracked_pipe.exit_stream_consumer()

    return StreamingResponse(
        frame_generator(),
        media_type="multipart/x-mixed-replace; boundary=frame",
        headers={"Cache-Control": "no-store"},
    )


@router.get("/api/sources/{source_id}/snapshot")
async def get_snapshot(source_id: str, request: Request) -> Response:
    """Return the latest annotated JPEG snapshot for a source."""
    manager = request.app.state.source_manager
    pipeline = manager.get_pipeline(source_id)
    if pipeline is None:
        if not manager.has_source(source_id):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Source not found")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Source stream is not active",
        )

    item = pipeline.annotated_slot.peek_latest()
    if item is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="No frame available yet",
        )

    _, packet = item
    content = packet.jpeg_bytes or await asyncio.to_thread(pipeline.ensure_packet_jpeg, packet)
    return Response(
        content=content,
        media_type="image/jpeg",
        headers={"Cache-Control": "no-store"},
    )
