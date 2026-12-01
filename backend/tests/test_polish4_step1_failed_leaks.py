"""Step 1 regression test: failed RTSP connections never leak credentials across API, errors, logs, or WS."""

from __future__ import annotations

import json
import logging
import socket
import time
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.config import settings
from app.main import app


class _StubDetector:
    device_info = {
        "device": "cpu",
        "device_name": "StubCPU",
        "cuda_available": False,
        "fp16_enabled": False,
        "yolo_model": "stub",
        "torch_version": "0.0",
    }

    def create_tracker(self):
        return object()

    def track_frame(self, frame_bgr, tracker):
        return []


def _free_closed_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def test_failed_rtsp_connections_never_leak_passwords_in_api_errors_logs_or_ws(
    tmp_path: Path, monkeypatch, caplog
) -> None:
    db_path = tmp_path / "failed_rtsp_leaks.db"
    thumb_dir = tmp_path / "thumbs"
    monkeypatch.setattr(settings, "db_path", db_path)
    monkeypatch.setattr(settings, "thumbnails_dir", thumb_dir)
    monkeypatch.setattr(settings, "vlm_interval_sec", 999.0)
    monkeypatch.setattr(settings, "rtsp_reconnect_delays", [0.1, 0.1])

    good_secret = "TestPass123"
    wrong_secret = "WrongPass999"
    unused_port = _free_closed_port()
    uris = [
        f"rtsp://cam:{wrong_secret}@127.0.0.1:8554/x",
        f"rtsp://cam:{good_secret}@127.0.0.1:8554/nopath",
        f"rtsp://cam:{good_secret}@127.0.0.1:{unused_port}/x",
    ]

    class _FailCap:
        def __init__(self, *args, **kwargs) -> None:
            pass

        def isOpened(self) -> bool:
            return False

        def release(self) -> None:
            return None

    caplog.set_level(logging.INFO)
    ws_messages: list[str] = []

    with (
        patch("app.main.YoloByteTracker", return_value=_StubDetector()),
        patch("app.capture.worker.cv2.VideoCapture", side_effect=_FailCap),
    ):
        with TestClient(app) as client:
            with client.websocket_connect("/ws/feed") as ws:
                src_ids: list[str] = []
                for idx, uri in enumerate(uris):
                    resp = client.post(
                        "/api/sources",
                        json={
                            "name": f"Failed RTSP {idx}",
                            "kind": "rtsp",
                            "uri": uri,
                            "enabled": True,
                        },
                    )
                    assert resp.status_code == 201
                    src_ids.append(resp.json()["id"])

                time.sleep(0.5)

                # Drain queued WS source_status envelopes published on create/start
                for _ in range(len(uris)):
                    ws_messages.append(ws.receive_text())

            sources_payload = client.get("/api/sources").json()
            sources_txt = json.dumps(sources_payload)
            health_txt = json.dumps(client.get("/api/health").json())
            events_txt = json.dumps(client.get("/api/events").json())

            assert len(sources_payload) == 3
            for item in sources_payload:
                assert item["state"] in {"connecting", "reconnecting"}
                assert "***:***" in item["uri"]

            for sid in src_ids:
                assert client.delete(f"/api/sources/{sid}").status_code == 204

    ws_blob = "\n".join(ws_messages)
    for secret in (good_secret, wrong_secret):
        assert secret not in sources_txt
        assert secret not in health_txt
        assert secret not in events_txt
        assert secret not in ws_blob
        assert secret not in caplog.text

    assert "***:***" in ws_blob
