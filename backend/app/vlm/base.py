"""Abstract provider contract, frame compression, and shared schemas for VLM."""

from __future__ import annotations

import json
import re
from abc import ABC, abstractmethod
from typing import Any, Literal

import cv2
import numpy as np
from pydantic import BaseModel, Field

AI_DISCLAIMER = "AI-generated description; may be inaccurate."
NO_EVIDENCE_MESSAGE = "No matching evidence found in the recorded events"


def prepare_vlm_jpeg(
    frame_jpeg: bytes,
    *,
    max_side: int = 768,
    quality: int = 70,
) -> bytes:
    """Downscale image so longest side <= ``max_side`` px and re-encode at JPEG ``quality``."""
    if not frame_jpeg:
        return frame_jpeg
    arr = np.frombuffer(frame_jpeg, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        return frame_jpeg

    h, w = img.shape[:2]
    longest = max(h, w)
    if longest > max_side and longest > 0:
        scale = max_side / float(longest)
        new_w = max(1, int(round(w * scale)))
        new_h = max(1, int(round(h * scale)))
        img = cv2.resize(img, (new_w, new_h), interpolation=cv2.INTER_AREA)

    ok, encoded = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), int(quality)])
    if not ok:
        return frame_jpeg
    return encoded.tobytes()


class DetectorSummary(BaseModel):
    """Structured YOLO+ByteTrack summary passed alongside the newest frame."""

    source_id: str
    frame_id: int
    total_tracks: int
    class_counts: dict[str, int] = Field(default_factory=dict)
    tracks: list[dict[str, Any]] = Field(default_factory=list)


class VLMDescriptionResult(BaseModel):
    """Output produced by any VLMProvider implementation."""

    summary: str
    provider: str
    model: str
    confidence: float | None = None
    tags: list[str] = Field(default_factory=list)
    latency_ms: int = 0
    is_ai_generated: Literal[True] = True
    disclaimer: str = AI_DISCLAIMER


class ChatContextItem(BaseModel):
    """Normalized event or scene description row sent to the VLM for grounded Q&A."""

    id: str
    timestamp: str
    timestamp_ms: int
    type: str
    text: str
    source: str
    thumbnail_url: str | None = None


class ChatCitation(BaseModel):
    """Verified evidence citation returned to the frontend."""

    id: str
    timestamp: str
    type: str
    text: str
    thumbnail_url: str | None = None


class ChatAskRequest(BaseModel):
    """Request body for POST /api/chat/ask."""

    question: str = Field(min_length=1, max_length=500)
    source_id: str | None = None
    from_ts: str | int | None = None
    to_ts: str | int | None = None


class ChatAskResponse(BaseModel):
    """Grounded chat response with verified citations and mandatory AI disclaimer."""

    answer: str
    citations: list[ChatCitation] = Field(default_factory=list)
    is_ai_generated: Literal[True] = True
    disclaimer: str = AI_DISCLAIMER


class VLMQueryResult(BaseModel):
    """Structured Q&A answer + raw cited item IDs returned by a VLMProvider."""

    answer: str
    cited_ids: list[str] = Field(default_factory=list)


class ProviderHealth(BaseModel):
    """Non-secret readiness status reported on /api/health."""

    provider: str
    model: str
    status: Literal["healthy", "unhealthy"]
    detail: str


class VLMProvider(ABC):
    """Swappable VLM interface supporting Gemini, Claude, and local Qwen2.5-VL."""

    provider_name: str

    @abstractmethod
    async def describe_scene(
        self,
        frame_jpeg: bytes,
        detector_summary: DetectorSummary,
        recent_events: list[dict[str, Any]],
    ) -> VLMDescriptionResult:
        """Describe the current scene grounded in the newest JPEG and detector context."""

    @abstractmethod
    async def answer_query(
        self,
        question: str,
        context_items: list[ChatContextItem],
    ) -> VLMQueryResult:
        """Answer a natural-language video history question citing retrieved item IDs."""

    @abstractmethod
    async def health_check(self) -> ProviderHealth:
        """Check whether credentials/endpoint are configured without leaking secrets."""


def build_scene_prompt(
    detector_summary: DetectorSummary,
    recent_events: list[dict[str, Any]],
) -> str:
    """Create a concise, strictly grounded prompt for low-latency scene narration."""
    counts = (
        ", ".join(f"{cnt} {cls}" for cls, cnt in sorted(detector_summary.class_counts.items()))
        or "none"
    )
    events_lines = [
        f"{ev.get('event_type')}: {ev.get('label')}"
        for ev in recent_events[:3]
    ]
    events_block = "; ".join(events_lines) if events_lines else "none"

    return (
        "Fixed-camera security log. Describe ONLY visible facts consistent with counts in 1-2 short "
        "plain sentences. Never guess identity, age, gender, or motives; state if unclear.\n"
        f"Detections (#{detector_summary.frame_id}): {counts}. Recent: {events_block}."
    )


def build_qa_prompt(question: str, context_items: list[ChatContextItem]) -> str:
    """Build a strict grounded Q&A prompt instructing the model to cite exact item IDs."""
    records = [
        {
            "id": item.id,
            "timestamp": item.timestamp,
            "type": item.type,
            "text": item.text,
            "source": item.source,
        }
        for item in context_items
    ]
    records_json = json.dumps(records, separators=(",", ":"))
    return (
        "You answer questions about recorded security camera events using ONLY the retrieved JSON items below.\n"
        "Strict rules:\n"
        "1. Only state facts supported by the retrieved items; never invent events, timestamps, or IDs.\n"
        "2. Respond as valid JSON with keys \"answer\" (concise 1-3 sentence plain-English answer mentioning timestamps) "
        "and \"cited_ids\" (array of exact item \"id\" strings from the retrieved list).\n"
        "3. If the items do not answer the question, reply with "
        f"\"answer\": \"{NO_EVIDENCE_MESSAGE}\" and \"cited_ids\": [].\n\n"
        f"Question: {question}\n"
        f"Retrieved items: {records_json}"
    )


def parse_qa_json_response(raw_text: str) -> VLMQueryResult:
    """Extract JSON answer + cited_ids from LLM text, falling back safely if unformatted."""
    cleaned = (raw_text or "").strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned).strip()

    try:
        parsed = json.loads(cleaned)
        if isinstance(parsed, dict):
            answer = str(parsed.get("answer") or "").strip() or NO_EVIDENCE_MESSAGE
            raw_ids = parsed.get("cited_ids") or []
            cited_ids = [str(cid).strip() for cid in raw_ids if str(cid).strip()]
            return VLMQueryResult(answer=answer, cited_ids=cited_ids)
    except Exception:
        pass

    return VLMQueryResult(answer=cleaned or NO_EVIDENCE_MESSAGE, cited_ids=[])
