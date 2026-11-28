"""Milestone (f) & (g) tests: chat grounding, retrieval, privacy boundaries, and trigger dry-run checks."""

from __future__ import annotations

import ast
import asyncio
import logging
import smtplib
import socket
import sys
from pathlib import Path
from typing import Any

import httpx
import numpy as np
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.routes_chat import parse_time_window, router as chat_router
from app.api.routes_health import router as health_router
from app.api.routes_settings import router as settings_router
from app.api.routes_sources import router as sources_router
from app.api.routes_triggers import router as triggers_router
from app.capture.base import FramePacket, SourceRuntimeConfig, TrackDetection
from app.capture.manager import SourceManager
from app.config import settings as app_cfg
from app.db.database import Database
from app.db.models import DescriptionRecord, EventRecord
from app.db.repositories import GodsEyeRepository
from app.events.bus import EventBus
from app.events.engine import CandidateEvent, EventEngine
from app.perception.detector import YoloByteTracker
from app.vlm.base import (
    NO_EVIDENCE_MESSAGE,
    ChatContextItem,
    DetectorSummary,
    ProviderHealth,
    VLMDescriptionResult,
    VLMProvider,
    VLMQueryResult,
)


class _GroundedMockVLM(VLMProvider):
    provider_name = "mock_vlm"

    def __init__(
        self,
        *,
        healthy: bool = True,
        raise_on_qa: bool = False,
        return_fake_ids: bool = False,
        only_fake_ids: bool = False,
        custom_result: VLMQueryResult | None = None,
    ) -> None:
        self.healthy = healthy
        self.raise_on_qa = raise_on_qa
        self.return_fake_ids = return_fake_ids
        self.only_fake_ids = only_fake_ids
        self.custom_result = custom_result
        self.qa_called = False
        self.qa_calls = 0
        self.last_prompt = ""

    async def describe_scene(
        self,
        frame_jpeg: bytes,
        detector_summary: DetectorSummary,
        recent_events: list[dict[str, Any]],
    ) -> VLMDescriptionResult:
        return VLMDescriptionResult(summary="Mock scene.", provider=self.provider_name, model="mock")

    async def health_check(self) -> ProviderHealth:
        return ProviderHealth(
            provider=self.provider_name,
            model="mock-qa",
            status="healthy" if self.healthy else "unhealthy",
            detail="OK" if self.healthy else "Mock key missing",
        )

    async def answer_query(
        self,
        question: str,
        context_items: list[ChatContextItem],
        *,
        strict_retry: bool = False,
    ) -> VLMQueryResult:
        from app.vlm.base import build_qa_prompt

        self.qa_called = True
        self.qa_calls += 1
        self.last_prompt = build_qa_prompt(question, context_items, strict_retry=strict_retry)
        if self.raise_on_qa:
            raise RuntimeError("Simulated provider outage")
        if self.custom_result is not None:
            return self.custom_result
        first = context_items[0]
        if self.only_fake_ids:
            return VLMQueryResult(
                answer="Someone entered at 2099-01-01T00:00:00Z referencing deadbeef-0000-0000-0000-000000000000.",
                cited_ids=["deadbeef-0000-0000-0000-000000000000"],
            )
        if self.return_fake_ids:
            return VLMQueryResult(
                answer=(
                    f"Person entered at {first.timestamp} (see deadbeef-0000-0000-0000-000000000000 "
                    "and 2099-12-31T23:59:59Z)."
                ),
                cited_ids=[first.id, "deadbeef-0000-0000-0000-000000000000"],
            )
        return VLMQueryResult(
            answer=f"A person entered at {first.timestamp}.",
            cited_ids=[first.id],
        )


class _DummyWorker:
    def __init__(self, provider: VLMProvider) -> None:
        self.provider = provider
        self.interval_sec = 2.0

    async def check_health(self) -> ProviderHealth:
        return await self.provider.health_check()


def _seed_sample_db(db_path: Path, thumbs_dir: Path, sample_video: Path):
    async def _prep():
        db = Database(db_path=db_path)
        await db.connect()
        repo = GodsEyeRepository(db=db, thumbnails_dir=thumbs_dir)
        cfg = SourceRuntimeConfig(
            id="src-1",
            name="Front Door",
            kind="file",
            uri=str(sample_video),
            enabled=False,
        )
        await repo.upsert_source(cfg)
        await repo.insert_event(
            EventRecord(
                id="11111111-1111-1111-1111-111111111111",
                source_id="src-1",
                module_id="core.event_engine",
                event_type="entered",
                label="person #1 entered scene",
                confidence=0.91,
                track_id=1,
                object_class="person",
                timestamp_utc="2026-11-27T05:00:00+00:00",
                timestamp_ms=1_795_755_600_000,
            )
        )
        await repo.insert_description(
            DescriptionRecord(
                id="22222222-2222-2222-2222-222222222222",
                source_id="src-1",
                summary="One person walks across the wooden floor in the room.",
                provider="gemini",
                model="gemini-3.5-flash-lite",
                timestamp_utc="2026-11-27T05:00:02+00:00",
                timestamp_ms=1_795_755_602_000,
            )
        )
        return db, repo

    return _prep()


def test_chat_time_word_parsing() -> None:
    now_ms = 1_795_755_600_000
    f5, t5 = parse_time_window("who entered in the last 5 minutes?", now_ms=now_ms)
    assert f5 == now_ms - 5 * 60_000 and t5 == now_ms

    fh, th = parse_time_window("activity over the last hour", now_ms=now_ms)
    assert fh == now_ms - 3_600_000 and th == now_ms

    fs, ts = parse_time_window("past 30 seconds", now_ms=now_ms)
    assert fs == now_ms - 30_000 and ts == now_ms

    ft, tt = parse_time_window("did anyone walk in today?", now_ms=now_ms)
    assert ft is not None and tt == now_ms and ft <= tt


def _run_chat_test(tmp_path: Path, monkeypatch, fn) -> None:
    sample_video = Path(__file__).resolve().parents[2] / "data" / "sample_videos" / "test.mp4"
    monkeypatch.setattr(app_cfg, "thumbnails_dir", tmp_path / "thumbs")
    monkeypatch.setattr(app_cfg, "db_path", tmp_path / "chat.db")

    async def _run() -> None:
        db, repo = await _seed_sample_db(tmp_path / "chat.db", tmp_path / "thumbs", sample_video)
        try:
            app = FastAPI()
            app.state.repo = repo
            app.include_router(chat_router)
            await fn(app)
        finally:
            await db.close()

    asyncio.run(_run())


def test_chat_grounding_mixed_ids_and_unhealthy_provider(tmp_path: Path, monkeypatch) -> None:
    async def _check(app: FastAPI) -> None:
        # 1. Mixed real + fabricated ID/timestamp -> fabricated removed, real preserved
        mock_mixed = _GroundedMockVLM(return_fake_ids=True)
        app.state.vlm_worker = _DummyWorker(mock_mixed)
        with TestClient(app) as client:
            r1 = client.post("/api/chat/ask", json={"question": "When did someone enter the room?"})
            assert r1.status_code == 200
            b1 = r1.json()
            assert b1["is_ai_generated"] is True
            assert "may be inaccurate" in b1["disclaimer"]
            assert [c["id"] for c in b1["citations"]] == ["22222222-2222-2222-2222-222222222222"]
            assert "deadbeef-0000-0000-0000-000000000000" not in b1["answer"]
            assert "2099-12-31T23:59:59Z" not in b1["answer"]

        # 2. Only fabricated citations -> retries once, then deterministic fallback cites real events
        mock_bad = _GroundedMockVLM(only_fake_ids=True)
        app.state.vlm_worker = _DummyWorker(mock_bad)
        with TestClient(app) as client:
            r2 = client.post("/api/chat/ask", json={"question": "When did someone enter the room?"})
            assert r2.status_code == 200
            b2 = r2.json()
            assert mock_bad.qa_calls == 2
            assert b2["is_ai_generated"] is False
            assert len(b2["citations"]) >= 1
            assert b2["citations"][0]["id"] == "11111111-1111-1111-1111-111111111111"
            assert "person" in b2["answer"].lower()
            assert "#1" in b2["answer"]

        # 5. Unhealthy provider returns clean 503
        app.state.vlm_worker = _DummyWorker(_GroundedMockVLM(healthy=False))
        with TestClient(app) as client:
            r5 = client.post("/api/chat/ask", json={"question": "When did someone enter?"})
            assert r5.status_code == 503

    _run_chat_test(tmp_path, monkeypatch, _check)


def test_chat_llm_failure_with_evidence_returns_deterministic_answer(tmp_path: Path, monkeypatch) -> None:
    from google.genai import errors as genai_errors
    from app.api import routes_chat

    sleep_delays: list[float] = []

    async def _fast_sleep(delay: float) -> None:
        sleep_delays.append(delay)

    monkeypatch.setattr(routes_chat.asyncio, "sleep", _fast_sleep)

    class _ServerErrorVLM(_GroundedMockVLM):
        def __init__(self, fail_mode: str = "503") -> None:
            super().__init__()
            self.fail_mode = fail_mode

        async def answer_query(
            self,
            question: str,
            context_items: list[ChatContextItem],
            *,
            strict_retry: bool = False,
        ) -> VLMQueryResult:
            self.qa_called = True
            self.qa_calls += 1
            if self.fail_mode == "timeout":
                raise asyncio.TimeoutError("Simulated LLM timeout")
            raise genai_errors.ServerError(
                503,
                {"error": {"code": 503, "message": "Service unavailable", "status": "UNAVAILABLE"}},
            )

    async def _check(app: FastAPI) -> None:
        # 503 ServerError with retrieved evidence -> waits 1 s, retries once, returns HTTP 200 deterministic degraded answer
        mock_503 = _ServerErrorVLM("503")
        app.state.vlm_worker = _DummyWorker(mock_503)
        with TestClient(app) as client:
            resp = client.post("/api/chat/ask", json={"question": "When did someone enter the room?"})
            assert resp.status_code == 200
            body = resp.json()
            assert mock_503.qa_calls == 2
            assert sleep_delays == [1.0]
            assert body["is_ai_generated"] is False
            assert body["degraded"] is True
            assert len(body["citations"]) >= 1
            assert "11111111-1111-1111-1111-111111111111" in [c["id"] for c in body["citations"]]

            # Query with no retrieved evidence makes zero LLM calls even if the LLM would fail
            no_ev_mock = _ServerErrorVLM("503")
            app.state.vlm_worker = _DummyWorker(no_ev_mock)
            no_ev = client.post("/api/chat/ask", json={"question": "Did a car pass by?"})
            assert no_ev.status_code == 200
            assert no_ev.json()["answer"] == NO_EVIDENCE_MESSAGE
            assert no_ev_mock.qa_called is False
            assert no_ev_mock.qa_calls == 0

            # Timeout also falls back cleanly to HTTP 200 deterministic degraded answer after retry
            mock_to = _ServerErrorVLM("timeout")
            app.state.vlm_worker = _DummyWorker(mock_to)
            to_resp = client.post("/api/chat/ask", json={"question": "When did someone enter?"})
            assert to_resp.status_code == 200
            to_body = to_resp.json()
            assert mock_to.qa_calls == 2
            assert to_body["is_ai_generated"] is False
            assert to_body["degraded"] is True
            assert len(to_body["citations"]) >= 1

    _run_chat_test(tmp_path, monkeypatch, _check)


def test_chat_timeout_8s_returns_degraded_deterministic_answer(tmp_path: Path, monkeypatch) -> None:
    import time

    class _HangingVLM(_GroundedMockVLM):
        async def answer_query(
            self,
            question: str,
            context_items: list[ChatContextItem],
            *,
            strict_retry: bool = False,
        ) -> VLMQueryResult:
            self.qa_called = True
            self.qa_calls += 1
            await asyncio.sleep(30.0)
            return VLMQueryResult(answer="Should not reach", cited_ids=[])

    async def _check(app: FastAPI) -> None:
        hanging = _HangingVLM()
        app.state.vlm_worker = _DummyWorker(hanging)
        with TestClient(app) as client:
            t0 = time.monotonic()
            resp = client.post("/api/chat/ask", json={"question": "When did someone enter the room?"})
            elapsed = time.monotonic() - t0
            assert resp.status_code == 200
            body = resp.json()
            assert hanging.qa_calls == 2
            assert 16.0 <= elapsed <= 19.5, f"Expected ~17s worst-case wall time, got {elapsed:.2f}s"
            assert body["degraded"] is True
            assert body["is_ai_generated"] is False
            assert len(body["citations"]) >= 1

    _run_chat_test(tmp_path, monkeypatch, _check)


def test_chat_labels_map_to_real_event_ids(tmp_path: Path, monkeypatch) -> None:
    async def _check(app: FastAPI) -> None:
        mock_labels = _GroundedMockVLM(
            custom_result=VLMQueryResult(
                answer="Person #1 entered [E2] and was seen in [E1].",
                cited_ids=["[E1]", "E2"],
            )
        )
        app.state.vlm_worker = _DummyWorker(mock_labels)
        with TestClient(app) as client:
            r2a = client.post("/api/chat/ask", json={"question": "When did someone enter the room?"})
            assert r2a.status_code == 200
            b2a = r2a.json()
            assert b2a["is_ai_generated"] is True
            assert [c["id"] for c in b2a["citations"]] == [
                "22222222-2222-2222-2222-222222222222",
                "11111111-1111-1111-1111-111111111111",
            ]
            assert "[E1]" not in b2a["answer"]
            assert "[E2]" not in b2a["answer"]
            assert "11111111-1111-1111-1111-111111111111" not in mock_labels.last_prompt
            assert '"label":"E1"' in mock_labels.last_prompt

    _run_chat_test(tmp_path, monkeypatch, _check)


def test_chat_strips_grouped_label_tokens_keeps_citations(tmp_path: Path, monkeypatch) -> None:
    async def _check(app: FastAPI) -> None:
        mock_grouped = _GroundedMockVLM(
            custom_result=VLMQueryResult(
                answer="Someone entered [E1, E2] and lingered near the doorway [E2].",
                cited_ids=["[E1]", "[E2]"],
            )
        )
        app.state.vlm_worker = _DummyWorker(mock_grouped)
        with TestClient(app) as client:
            resp = client.post("/api/chat/ask", json={"question": "When did someone enter?"})
            assert resp.status_code == 200
            body = resp.json()
            assert body["is_ai_generated"] is True
            assert body["answer"] == "Someone entered and lingered near the doorway."
            assert [c["id"] for c in body["citations"]] == [
                "22222222-2222-2222-2222-222222222222",
                "11111111-1111-1111-1111-111111111111",
            ]

    _run_chat_test(tmp_path, monkeypatch, _check)


def test_chat_truncated_uuid_triggers_retry_and_deterministic_fallback(tmp_path: Path, monkeypatch) -> None:
    async def _check(app: FastAPI) -> None:
        mock_trunc = _GroundedMockVLM(
            custom_result=VLMQueryResult(
                answer="Person entered.",
                cited_ids=["abbf9a73-5640-4cba-b737-6714c0eb12"],
            )
        )
        app.state.vlm_worker = _DummyWorker(mock_trunc)
        with TestClient(app) as client:
            r2b = client.post("/api/chat/ask", json={"question": "When did someone enter the room?"})
            assert r2b.status_code == 200
            b2b = r2b.json()
            assert mock_trunc.qa_calls == 2
            assert b2b["is_ai_generated"] is False
            assert len(b2b["citations"]) >= 1
            assert "11111111-1111-1111-1111-111111111111" in [c["id"] for c in b2b["citations"]]

    _run_chat_test(tmp_path, monkeypatch, _check)


def test_chat_unmapped_label_is_dropped_valid_kept(tmp_path: Path, monkeypatch) -> None:
    async def _check(app: FastAPI) -> None:
        mock_unmapped = _GroundedMockVLM(
            custom_result=VLMQueryResult(
                answer="Observed in [E1] and [E999].",
                cited_ids=["[E1]", "[E999]"],
            )
        )
        app.state.vlm_worker = _DummyWorker(mock_unmapped)
        with TestClient(app) as client:
            r2c = client.post("/api/chat/ask", json={"question": "When did someone enter the room?"})
            assert r2c.status_code == 200
            b2c = r2c.json()
            assert b2c["is_ai_generated"] is True
            assert [c["id"] for c in b2c["citations"]] == ["22222222-2222-2222-2222-222222222222"]
            assert "[E999]" not in b2c["answer"]

    _run_chat_test(tmp_path, monkeypatch, _check)


def test_chat_no_evidence_returns_exact_message_without_llm_call(tmp_path: Path, monkeypatch) -> None:
    async def _check(app: FastAPI) -> None:
        mock_spy = _GroundedMockVLM(raise_on_qa=True)
        app.state.vlm_worker = _DummyWorker(mock_spy)
        with TestClient(app) as client:
            r3 = client.post("/api/chat/ask", json={"question": "Did a car pass by?"})
            assert r3.status_code == 200
            b3 = r3.json()
            assert b3["answer"] == NO_EVIDENCE_MESSAGE
            assert b3["citations"] == []
            assert b3["is_ai_generated"] is False
            assert mock_spy.qa_called is False

            r3b = client.post("/api/chat/ask", json={"question": "when did a red car arrive?"})
            assert r3b.status_code == 200
            b3b = r3b.json()
            assert b3b["answer"] == NO_EVIDENCE_MESSAGE
            assert b3b["citations"] == []
            assert b3b["is_ai_generated"] is False
            assert mock_spy.qa_called is False

    _run_chat_test(tmp_path, monkeypatch, _check)


def test_chat_retrieval_prioritizes_event_type_across_multiple_runs(tmp_path: Path, monkeypatch) -> None:
    import time
    from datetime import datetime, timezone

    monkeypatch.setattr(app_cfg, "thumbnails_dir", tmp_path / "thumbs")
    monkeypatch.setattr(app_cfg, "db_path", tmp_path / "chat_runs.db")

    class _CaptureContextVLM(_GroundedMockVLM):
        def __init__(self) -> None:
            super().__init__()
            self.seen_items: list[ChatContextItem] = []

        async def answer_query(
            self,
            question: str,
            context_items: list[ChatContextItem],
            *,
            strict_retry: bool = False,
        ) -> VLMQueryResult:
            self.seen_items = list(context_items)
            return VLMQueryResult(
                answer="People entered across runs [E1].",
                cited_ids=["[E1]"],
            )

    async def _run() -> None:
        db = Database(db_path=tmp_path / "chat_runs.db")
        await db.connect()
        try:
            repo = GodsEyeRepository(db=db, thumbnails_dir=tmp_path / "thumbs")
            await repo.upsert_source(SourceRuntimeConfig(id="cam-runs", name="Cam Runs", kind="file", uri="test.mp4"))

            now_ms = int(time.time() * 1000)
            # Insert 20 "entered" events spread across 3 runs (oldest=run1, middle=run2, newest=run3)
            # interleaved with 200 newer/surrounding non-entered events.
            run_offsets_ms = [-120_000, -60_000, -10_000]
            entered_ids_by_run: dict[int, list[str]] = {0: [], 1: [], 2: []}
            ev_idx = 0
            for run_idx, base_offset in enumerate(run_offsets_ms):
                count_for_run = 7 if run_idx < 2 else 6
                for j in range(count_for_run):
                    ts_ms = now_ms + base_offset + j * 500
                    ev_id = f"ent-run{run_idx}-{j:02d}"
                    entered_ids_by_run[run_idx].append(ev_id)
                    await repo.insert_event(
                        EventRecord(
                            id=ev_id,
                            source_id="cam-runs",
                            module_id="core",
                            event_type="entered",
                            label=f"Person #{ev_idx} entered",
                            confidence=0.9,
                            track_id=ev_idx,
                            object_class="person",
                            metadata={"run": run_idx},
                            evidence_path=None,
                            evidence_url=None,
                            evidence_kind="none",
                            is_ai_generated=False,
                            timestamp_utc=datetime.fromtimestamp(ts_ms / 1000.0, tz=timezone.utc).isoformat(),
                            timestamp_ms=ts_ms,
                        )
                    )
                    ev_idx += 1

            # Add 200 other events (count_changed, left, object_stationary) mostly more recent
            other_types = ["count_changed", "left", "object_stationary"]
            for k in range(200):
                ts_ms = now_ms - 9_000 + k * 40
                et = other_types[k % len(other_types)]
                await repo.insert_event(
                    EventRecord(
                        id=f"other-{k:03d}",
                        source_id="cam-runs",
                        module_id="core",
                        event_type=et,
                        label=f"Person #{k} {et}",
                        confidence=0.8,
                        track_id=k,
                        object_class="person",
                        metadata={},
                        evidence_path=None,
                        evidence_url=None,
                        evidence_kind="none",
                        is_ai_generated=False,
                        timestamp_utc=datetime.fromtimestamp(ts_ms / 1000.0, tz=timezone.utc).isoformat(),
                        timestamp_ms=ts_ms,
                    )
                )

            app = FastAPI()
            app.state.db = db
            app.state.repo = repo
            spy_vlm = _CaptureContextVLM()
            app.state.vlm_worker = _DummyWorker(spy_vlm)
            app.include_router(chat_router)

            with TestClient(app) as client:
                resp = client.post("/api/chat/ask", json={"question": "when did someone enter the room?"})
                assert resp.status_code == 200
                assert len(spy_vlm.seen_items) <= 35

                retrieved_ids = {item.id for item in spy_vlm.seen_items}
                entered_items = [item for item in spy_vlm.seen_items if item.type == "entered"]
                assert len(entered_items) == 20
                for run_idx in (0, 1, 2):
                    assert any(eid in retrieved_ids for eid in entered_ids_by_run[run_idx]), (
                        f"Missing entered events from run {run_idx}"
                    )
        finally:
            await db.close()

    asyncio.run(_run())


def test_privacy_no_secrets_leaked_and_no_face_recognition(tmp_path: Path, monkeypatch, caplog) -> None:
    secret_gemini = "TEST_FAKE_GEMINI_SECRET_987654"
    secret_claude = "TEST_FAKE_ANTHROPIC_SECRET_456789"
    secret_rtsp_pw = "UltraSecretRtspPass99"

    monkeypatch.setattr(app_cfg, "gemini_api_key", secret_gemini)
    monkeypatch.setattr(app_cfg, "anthropic_api_key", secret_claude)
    monkeypatch.setattr(app_cfg, "thumbnails_dir", tmp_path / "thumbs")
    monkeypatch.setattr(app_cfg, "db_path", tmp_path / "privacy.db")

    # 1. Verify no face-detection / face-recognition imports anywhere in backend/app/
    forbidden_modules = {
        "face_recognition",
        "deepface",
        "insightface",
        "mediapipe",
        "facenet_pytorch",
        "dlib",
    }
    app_root = Path(__file__).resolve().parents[1] / "app"
    for py_file in app_root.rglob("*.py"):
        src_text = py_file.read_text(encoding="utf-8")
        assert "CascadeClassifier" not in src_text
        tree = ast.parse(src_text)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert alias.name.split(".")[0] not in forbidden_modules
            elif isinstance(node, ast.ImportFrom) and node.module:
                assert node.module.split(".")[0] not in forbidden_modules

    # 2. Verify API endpoints and logs never expose secrets or RTSP passwords, and DB stores only session track_id + object_class
    async def _run() -> None:
        db = Database(db_path=tmp_path / "privacy.db")
        await db.connect()
        repo = GodsEyeRepository(db=db, thumbnails_dir=tmp_path / "thumbs")
        detector = YoloByteTracker()
        manager = SourceManager(detector=detector)

        # Check events table has only track_id (INTEGER) + object_class (TEXT), no embedding/identity column
        async with db.conn.execute("PRAGMA table_info(events)") as cur:
            col_names = {row["name"] for row in await cur.fetchall()}
        assert {"track_id", "object_class"}.issubset(col_names)
        assert not (col_names & {"face_embedding", "embedding", "identity", "person_name", "face_id"})

        app = FastAPI()
        app.state.db = db
        app.state.repo = repo
        app.state.detector = detector
        app.state.source_manager = manager
        app.state.event_engine = EventEngine()
        app.state.vlm_worker = _DummyWorker(_GroundedMockVLM())
        app.include_router(sources_router)
        app.include_router(settings_router)
        app.include_router(health_router)

        with caplog.at_level(logging.INFO), caplog.at_level(logging.DEBUG, logger="app"):
            with TestClient(app) as client:
                r_src = client.post(
                    "/api/sources",
                    json={
                        "name": "Yard RTSP",
                        "kind": "rtsp",
                        "uri": f"rtsp://admin:{secret_rtsp_pw}@10.0.0.15:554/stream1",
                        "enabled": False,
                    },
                )
                assert r_src.status_code == 201
                blobs = [
                    r_src.text,
                    client.get("/api/sources").text,
                    client.get("/api/settings").text,
                    client.get("/api/health").text,
                    caplog.text,
                ]
                for blob in blobs:
                    assert secret_rtsp_pw not in blob
                    assert secret_gemini not in blob
                    assert secret_claude not in blob

        await db.close()

    asyncio.run(_run())


def test_trigger_rules_never_execute_outbound_calls(tmp_path: Path, monkeypatch) -> None:
    sample_video = Path(__file__).resolve().parents[2] / "data" / "sample_videos" / "test.mp4"
    monkeypatch.setattr(app_cfg, "thumbnails_dir", tmp_path / "thumbs")
    monkeypatch.setattr(app_cfg, "db_path", tmp_path / "triggers.db")

    async def _run() -> None:
        db = Database(db_path=tmp_path / "triggers.db")
        await db.connect()
        repo = GodsEyeRepository(db=db, thumbnails_dir=tmp_path / "thumbs")
        bus = EventBus()
        engine = EventEngine(confirm_hits=1)

        await repo.upsert_source(
            SourceRuntimeConfig(
                id="src-trig",
                name="Gate Cam",
                kind="file",
                uri=str(sample_video),
                enabled=False,
            )
        )

        # Arm outbound spies BEFORE creating triggers (covers create -> list -> EventBus -> sink).
        # In-process ASGI TestClient requests to http://testserver are permitted via _orig_httpx_sync_request
        # only when the client's transport is NOT httpx.HTTPTransport (no real TCP/TLS/external HTTP).
        import urllib.request

        outbound_calls: list[str] = []
        _orig_httpx_sync_request = httpx.Client.request
        _orig_socket_connect = socket.socket.connect
        _orig_socketpair = socket.socketpair
        _in_socketpair = False

        def _allow_socketpair(*args, **kwargs):
            nonlocal _in_socketpair
            _in_socketpair = True
            try:
                return _orig_socketpair(*args, **kwargs)
            finally:
                _in_socketpair = False

        async def _deny_httpx_async(self, *args, **kwargs):
            outbound_calls.append(f"httpx.AsyncClient.request:{args}")
            raise AssertionError("Unexpected outbound httpx.AsyncClient call")

        def _guard_httpx_sync(self, method, url, *args, **kwargs):
            url_str = str(url)
            is_testclient_asgi = (
                not isinstance(getattr(self, "_transport", None), httpx.HTTPTransport)
                and (url_str.startswith("http://testserver") or url_str.startswith("/"))
            )
            if is_testclient_asgi:
                return _orig_httpx_sync_request(self, method, url, *args, **kwargs)
            outbound_calls.append(f"httpx.Client.request:{method} {url_str}")
            raise AssertionError(f"Unexpected outbound httpx.Client call: {method} {url_str}")

        def _deny_urllib_urlopen(url, *args, **kwargs):
            outbound_calls.append(f"urllib.request.urlopen:{url}")
            raise AssertionError(f"Unexpected outbound urllib call: {url}")

        def _deny_smtp(*args, **kwargs):
            outbound_calls.append(f"smtplib.SMTP:{args}")
            raise AssertionError("Unexpected outbound SMTP call")

        def _deny_create_conn(*args, **kwargs):
            outbound_calls.append(f"socket.create_connection:{args}")
            raise AssertionError("Unexpected outbound socket.create_connection")

        def _deny_socket_connect(self, address):
            if _in_socketpair:
                return _orig_socket_connect(self, address)
            outbound_calls.append(f"socket.socket.connect:{address}")
            raise AssertionError(f"Unexpected outbound socket.connect: {address}")

        monkeypatch.setattr(socket, "socketpair", _allow_socketpair)
        monkeypatch.setattr(httpx.AsyncClient, "request", _deny_httpx_async)
        monkeypatch.setattr(httpx.Client, "request", _guard_httpx_sync)
        monkeypatch.setattr(urllib.request, "urlopen", _deny_urllib_urlopen)
        monkeypatch.setattr(smtplib, "SMTP", _deny_smtp)
        monkeypatch.setattr(socket, "create_connection", _deny_create_conn)
        monkeypatch.setattr(socket.socket, "connect", _deny_socket_connect)

        for mod_name in ("requests", "aiohttp"):
            if mod_name in sys.modules:
                mod = sys.modules[mod_name]
                if hasattr(mod, "AsyncClient"):
                    monkeypatch.setattr(mod.AsyncClient, "request", _deny_httpx_async)
                if hasattr(mod, "Client"):
                    monkeypatch.setattr(mod.Client, "request", _guard_httpx_sync)
                if hasattr(mod, "request"):
                    monkeypatch.setattr(mod, "request", _guard_httpx_sync)

        app = FastAPI()
        app.state.repo = repo
        app.include_router(triggers_router)

        with TestClient(app) as client:
            for action in ("webhook", "mqtt", "telegram", "push"):
                resp = client.post(
                    "/api/triggers",
                    json={
                        "name": f"Rule {action}",
                        "source_id": "src-trig",
                        "event_type": "entered",
                        "min_confidence": 0.3,
                        "action_type": action,
                        "action_config": {"url": "https://example.invalid/hook"},
                        "enabled": True,
                    },
                )
                assert resp.status_code == 201
                assert resp.json()["dry_run"] is True

            listed = client.get("/api/triggers")
            assert listed.status_code == 200
            assert len(listed.json()) == 4

        async def _sink(kind: str, payload: dict[str, Any]) -> None:
            if kind == "candidate_event":
                cand: CandidateEvent = payload["candidate"]
                await repo.insert_event(
                    EventRecord(
                        id=cand.id,
                        source_id=cand.source_id,
                        module_id=cand.module_id,
                        event_type=cand.event_type,
                        label=cand.label,
                        confidence=cand.confidence,
                        track_id=cand.track_id,
                        object_class=cand.object_class,
                        timestamp_utc=cand.timestamp_utc,
                        timestamp_ms=cand.timestamp_ms,
                    )
                )

        bus.subscribe(_sink)
        await bus.start()

        # Emit matching event onto the EventBus while enabled trigger rules are saved in SQLite
        frame = np.zeros((100, 100, 3), dtype=np.uint8)
        det = [TrackDetection(track_id=1, class_id=0, class_name="person", confidence=0.95, bbox_xyxy=(10, 10, 50, 80))]
        cands = engine.process_detections(
            FramePacket("src-trig", 1, 1.0, 1_795_755_600_000, frame, 100, 100),
            det,
            now_mono=1.0,
        )
        for c in cands:
            await bus.publish("candidate_event", {"candidate": c, "jpeg_bytes": None})
        await asyncio.sleep(0.15)
        await bus.stop()
        await db.close()

        assert outbound_calls == []

    asyncio.run(_run())
