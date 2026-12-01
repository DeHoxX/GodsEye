"""Regression test confirming credentialed RTSP sources do not leak passwords across logs, API, or SQLite."""

from __future__ import annotations

import json
import logging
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


def test_active_rtsp_source_masks_credentials_in_api_logs_and_sqlite(
    tmp_path: Path, monkeypatch, caplog
) -> None:
    db_path = tmp_path / "rtsp_mask.db"
    thumb_dir = tmp_path / "thumbs"
    monkeypatch.setattr(settings, "db_path", db_path)
    monkeypatch.setattr(settings, "thumbnails_dir", thumb_dir)
    monkeypatch.setattr(settings, "vlm_interval_sec", 999.0)

    secret = "TestPass123"
    uri = f"rtsp://cam:{secret}@127.0.0.1:8554/nopath"

    class _FailCap:
        def isOpened(self) -> bool:
            return False

        def release(self) -> None:
            return None

    caplog.set_level(logging.INFO)
    with (
        patch("app.main.YoloByteTracker", return_value=_StubDetector()),
        patch("app.capture.worker.cv2.VideoCapture", return_value=_FailCap()),
    ):
        with TestClient(app) as client:
            resp = client.post(
                "/api/sources",
                json={"name": "RTSP Test", "kind": "rtsp", "uri": uri, "enabled": True},
            )
            assert resp.status_code == 201
            src_id = resp.json()["id"]
            assert secret not in resp.text
            assert "***:***" in resp.text

            time.sleep(0.4)

            sources_txt = json.dumps(client.get("/api/sources").json())
            health_txt = json.dumps(client.get("/api/health").json())
            events_txt = json.dumps(client.get("/api/events").json())

            assert secret not in sources_txt
            assert "***:***" in sources_txt
            assert secret not in health_txt
            assert secret not in events_txt

            db_bytes = db_path.read_bytes() if db_path.exists() else b""
            wal_path = Path(f"{db_path}-wal")
            wal_bytes = wal_path.read_bytes() if wal_path.exists() else b""
            assert secret.encode() not in db_bytes
            assert secret.encode() not in wal_bytes
            assert b"***:***" in (db_bytes + wal_bytes)

            del_resp = client.delete(f"/api/sources/{src_id}")
            assert del_resp.status_code == 204

    assert secret not in caplog.text
