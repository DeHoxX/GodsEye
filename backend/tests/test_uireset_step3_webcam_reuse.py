"""UI Reset Step 3 test: enforce single (kind='webcam', uri='0') reuse."""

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


def test_default_webcam_zero_is_reused_not_duplicated(tmp_path: Path, monkeypatch) -> None:
    db_path = tmp_path / "webcam_reuse.db"
    thumb_dir = tmp_path / "thumbs"
    monkeypatch.setattr(settings, "db_path", db_path)
    monkeypatch.setattr(settings, "thumbnails_dir", thumb_dir)

    with patch("app.main.YoloByteTracker", return_value=_StubDetector()):
        with TestClient(app) as client:
            first = client.post(
                "/api/sources",
                json={
                    "name": "Default Webcam",
                    "kind": "webcam",
                    "uri": "0",
                    "enabled": False,
                },
            )
            assert first.status_code == 201
            first_id = first.json()["id"]

            second = client.post(
                "/api/sources",
                json={
                    "name": "Primary Webcam",
                    "kind": "webcam",
                    "uri": "0",
                    "enabled": False,
                },
            )
            assert second.status_code in (200, 201)
            assert second.json()["id"] == first_id

            listing = client.get("/api/sources")
            assert listing.status_code == 200
            webcams = [
                item
                for item in listing.json()
                if item["kind"] == "webcam" and item["uri"] == "0"
            ]
            assert len(webcams) == 1
            assert webcams[0]["id"] == first_id

        # After restart, creating (webcam, 0) again still reuses the persisted source
        # and starts it without creating a second row.
        with TestClient(app) as client2:
            manager = app.state.source_manager
            with patch.object(manager, "_start_workers_locked") as start_mock:
                reused = client2.post(
                    "/api/sources",
                    json={
                        "name": "Primary Webcam",
                        "kind": "webcam",
                        "uri": "0",
                        "enabled": True,
                    },
                )
            assert reused.status_code in (200, 201)
            assert reused.json()["id"] == first_id
            assert start_mock.call_count == 1

            listing2 = client2.get("/api/sources")
            assert listing2.status_code == 200
            webcams2 = [
                item
                for item in listing2.json()
                if item["kind"] == "webcam" and item["uri"] == "0"
            ]
            assert len(webcams2) == 1
            assert webcams2[0]["id"] == first_id
