"""Step 1 test: RTSP credentials persist locally across restart while masked in API responses."""

from __future__ import annotations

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


def test_rtsp_credentials_preserved_across_restart_while_api_masked(
    tmp_path: Path, monkeypatch
) -> None:
    db_path = tmp_path / "rtsp_restart.db"
    thumb_dir = tmp_path / "thumbs"
    monkeypatch.setattr(settings, "db_path", db_path)
    monkeypatch.setattr(settings, "thumbnails_dir", thumb_dir)

    raw_uri = "rtsp://cam:TestPass123@127.0.0.1:8554/x"
    masked_uri = "rtsp://***:***@127.0.0.1:8554/x"

    with patch("app.main.YoloByteTracker", return_value=_StubDetector()):
        with TestClient(app) as client1:
            create_resp = client1.post(
                "/api/sources",
                json={
                    "name": "Auth RTSP",
                    "kind": "rtsp",
                    "uri": raw_uri,
                    "enabled": False,
                },
            )
            assert create_resp.status_code == 201
            src_id = create_resp.json()["id"]
            assert create_resp.json()["uri"] == masked_uri
            assert "TestPass123" not in create_resp.text

        with TestClient(app) as client2:
            cfg = app.state.source_manager.get_config(src_id)
            assert cfg is not None
            assert cfg.uri == raw_uri

            list_resp = client2.get("/api/sources")
            assert list_resp.status_code == 200
            items = list_resp.json()
            assert len(items) == 1
            assert items[0]["id"] == src_id
            assert items[0]["uri"] == masked_uri
            assert "TestPass123" not in list_resp.text
