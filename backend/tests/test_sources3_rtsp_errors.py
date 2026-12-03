"""Sources 3: RTSP error classification and credential-redaction tests (fake socket servers, no MediaMTX/Gemini)."""

from __future__ import annotations

import logging
import socket
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.routes_health import router as health_router
from app.api.routes_sources import router as sources_router
from app.capture.base import STREAM_ERROR_MESSAGES, SourceRuntimeConfig
from app.capture.manager import SourceManager
from app.capture.worker import CaptureWorker
from app.config import settings


def _get_closed_localhost_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class _FakeRTSPServer:
    """Minimal TCP socket server returning fixed RTSP status lines (200/401/404/timeout)."""

    def __init__(self, mode: str) -> None:
        self.mode = mode
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._sock.bind(("127.0.0.1", 0))
        self._sock.listen(16)
        self._sock.settimeout(0.2)
        self.port = int(self._sock.getsockname()[1])
        self._stop = threading.Event()
        self._conns: list[socket.socket] = []
        self._thread = threading.Thread(target=self._serve, daemon=True)

    def __enter__(self) -> _FakeRTSPServer:
        self._thread.start()
        return self

    def __exit__(self, *args: object) -> None:
        self._stop.set()
        for conn in self._conns:
            try:
                conn.close()
            except OSError:
                pass
        try:
            self._sock.close()
        except OSError:
            pass
        self._thread.join(timeout=2.0)

    def _serve(self) -> None:
        while not self._stop.is_set():
            try:
                conn, _ = self._sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            self._conns.append(conn)
            threading.Thread(target=self._handle_client, args=(conn,), daemon=True).start()

    def _handle_client(self, conn: socket.socket) -> None:
        conn.settimeout(1.0)
        try:
            if self.mode == "timeout":
                while not self._stop.is_set():
                    time.sleep(0.1)
                return
            while not self._stop.is_set():
                try:
                    data = conn.recv(4096)
                except socket.timeout:
                    continue
                if not data:
                    break
                text = data.decode("utf-8", errors="ignore")
                cseq = "1"
                for line in text.splitlines():
                    if line.lower().startswith("cseq:"):
                        cseq = line.split(":", 1)[1].strip()
                        break
                method = text.split(" ", 1)[0].strip().upper()
                if self.mode == "401":
                    resp = (
                        f"RTSP/1.0 401 Unauthorized\r\n"
                        f"CSeq: {cseq}\r\n"
                        f'WWW-Authenticate: Basic realm="cam"\r\n\r\n'
                    )
                    conn.sendall(resp.encode("ascii"))
                    break
                if self.mode == "404":
                    resp = f"RTSP/1.0 404 Not Found\r\nCSeq: {cseq}\r\n\r\n"
                    conn.sendall(resp.encode("ascii"))
                    break
                if self.mode == "200":
                    if method in {"OPTIONS", "DESCRIBE"}:
                        resp = f"RTSP/1.0 200 OK\r\nCSeq: {cseq}\r\nContent-Length: 0\r\n\r\n"
                        conn.sendall(resp.encode("ascii"))
                        if method == "DESCRIBE":
                            # Close right after DESCRIBE so OpenCV fails fast with no media stream.
                            break
                    else:
                        resp = f"RTSP/1.0 415 Unsupported Media Type\r\nCSeq: {cseq}\r\n\r\n"
                        conn.sendall(resp.encode("ascii"))
                        break
        except OSError:
            pass
        finally:
            try:
                conn.close()
            except OSError:
                pass


def _run_one_open(uri: str) -> CaptureWorker:
    cfg = SourceRuntimeConfig(
        id="src-rtsp-test",
        name="RTSP Test",
        kind="rtsp",
        uri=uri,
        enabled=True,
    )
    worker = CaptureWorker(cfg)
    cap, _fps, err = worker._open_capture()
    if cap is not None:
        cap.release()
    worker._set_state("reconnecting", err, worker._last_probe_error_code)
    return worker


def test_rtsp_auth_failed_401() -> None:
    with _FakeRTSPServer("401") as srv:
        worker = _run_one_open(f"rtsp://cam:WrongPass999@127.0.0.1:{srv.port}/stream1")
    assert worker.last_error_code == "auth_failed"
    assert worker.last_error == STREAM_ERROR_MESSAGES["auth_failed"]


def test_rtsp_stream_not_found_404() -> None:
    with _FakeRTSPServer("404") as srv:
        worker = _run_one_open(f"rtsp://cam:TestPass123@127.0.0.1:{srv.port}/badpath")
    assert worker.last_error_code == "stream_not_found"
    assert worker.last_error == STREAM_ERROR_MESSAGES["stream_not_found"]


def test_rtsp_decode_failed_200() -> None:
    with _FakeRTSPServer("200") as srv:
        worker = _run_one_open(f"rtsp://cam:TestPass123@127.0.0.1:{srv.port}/stream1")
    assert worker.last_error_code == "decode_failed"
    assert worker.last_error == STREAM_ERROR_MESSAGES["decode_failed"]


def test_rtsp_connection_refused_closed_port() -> None:
    closed_port = _get_closed_localhost_port()
    worker = _run_one_open(f"rtsp://cam:TestPass123@127.0.0.1:{closed_port}/stream1")
    assert worker.last_error_code == "connection_refused"
    assert worker.last_error == STREAM_ERROR_MESSAGES["connection_refused"]


def test_rtsp_timeout_silent_server(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(
        "OPENCV_FFMPEG_CAPTURE_OPTIONS",
        "rtsp_transport;tcp|timeout;500000|stimeout;500000|rw_timeout;500000",
    )
    with _FakeRTSPServer("timeout") as srv:
        worker = _run_one_open(f"rtsp://cam:TestPass123@127.0.0.1:{srv.port}/stream1")
    assert worker.last_error_code == "timeout"
    assert worker.last_error == STREAM_ERROR_MESSAGES["timeout"]


def test_rtsp_no_password_leak_across_api_health_and_logs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(settings, "rtsp_reconnect_delays", [1.0])
    monkeypatch.setenv(
        "OPENCV_FFMPEG_CAPTURE_OPTIONS",
        "rtsp_transport;tcp|timeout;500000|stimeout;500000|rw_timeout;500000",
    )

    dummy_detector = SimpleNamespace(
        create_tracker=lambda: object(),
        device_info={
            "device": "cpu",
            "device_name": "CPU",
            "cuda_available": False,
            "fp16_enabled": False,
            "yolo_model": "fake",
            "torch_version": "0.0",
        },
    )
    manager = SourceManager(detector=dummy_detector)  # type: ignore[arg-type]
    app = FastAPI()
    app.include_router(sources_router)
    app.include_router(health_router)
    app.state.source_manager = manager
    app.state.detector = dummy_detector

    closed_port = _get_closed_localhost_port()
    caplog.set_level(logging.DEBUG)

    try:
        with TestClient(app) as client, _FakeRTSPServer("401") as s401, _FakeRTSPServer(
            "404"
        ) as s404, _FakeRTSPServer("200") as s200, _FakeRTSPServer("timeout") as stimeout:
            try:
                cases = [
                    (f"rtsp://cam:WrongPass999@127.0.0.1:{s401.port}/stream1", "auth_failed"),
                    (f"rtsp://cam:TestPass123@127.0.0.1:{s404.port}/missing", "stream_not_found"),
                    (f"rtsp://cam:TestPass123@127.0.0.1:{s200.port}/stream1", "decode_failed"),
                    (f"rtsp://cam:TestPass123@127.0.0.1:{closed_port}/stream1", "connection_refused"),
                    (f"rtsp://cam:TestPass123@127.0.0.1:{stimeout.port}/stream1", "timeout"),
                ]
                created_ids: list[str] = []
                for idx, (uri, expected_code) in enumerate(cases):
                    resp = client.post(
                        "/api/sources",
                        json={"name": f"Cam {idx}", "kind": "rtsp", "uri": uri, "enabled": True},
                    )
                    assert resp.status_code == 201
                    created_ids.append(resp.json()["id"])

                deadline = time.monotonic() + 12.0
                latest_sources: list[dict] = []
                while time.monotonic() < deadline:
                    latest_sources = client.get("/api/sources").json()
                    if all(s.get("last_error_code") is not None for s in latest_sources):
                        break
                    time.sleep(0.1)

                by_id = {s["id"]: s for s in latest_sources}
                for sid, (_uri, expected_code) in zip(created_ids, cases):
                    item = by_id[sid]
                    assert item["last_error_code"] == expected_code
                    assert item["last_error"] == STREAM_ERROR_MESSAGES[expected_code]  # type: ignore[index]

                sources_text = client.get("/api/sources").text
                health_text = client.get("/api/health").text
                log_text = caplog.text
                for secret in ("WrongPass999", "TestPass123"):
                    assert secret not in sources_text
                    assert secret not in health_text
                    assert secret not in log_text
            finally:
                manager.shutdown_all()
    finally:
        manager.shutdown_all()
