"""Ask-the-video natural language Q&A endpoint with SQLite FTS5 retrieval and strict grounding."""

from __future__ import annotations

import logging
import re
import time
from datetime import datetime, timedelta
from typing import Any

from fastapi import APIRouter, HTTPException, Request, status

from app.vlm.base import (
    AI_DISCLAIMER,
    NO_EVIDENCE_MESSAGE,
    ChatAskRequest,
    ChatAskResponse,
    ChatCitation,
    ChatContextItem,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["chat"])

_GENERAL_INTENT_WORDS = {
    "when",
    "where",
    "what",
    "who",
    "which",
    "how",
    "did",
    "do",
    "does",
    "was",
    "were",
    "is",
    "are",
    "has",
    "have",
    "had",
    "can",
    "could",
    "the",
    "a",
    "an",
    "in",
    "on",
    "at",
    "to",
    "by",
    "for",
    "of",
    "with",
    "from",
    "into",
    "any",
    "there",
    "this",
    "that",
    "last",
    "past",
    "recent",
    "recently",
    "today",
    "yesterday",
    "minute",
    "minutes",
    "hour",
    "hours",
    "second",
    "seconds",
    "summarize",
    "summary",
    "describe",
    "happened",
    "happen",
    "happening",
    "activity",
    "scene",
    "video",
    "camera",
    "feed",
    "events",
    "event",
    "many",
    "count",
    "room",
    "area",
    "frame",
    "time",
    "pass",
    "passed",
    "passing",
    "go",
    "went",
    "going",
    "see",
    "seen",
    "show",
    "anybody",
}

_SYNONYMS: dict[str, list[str]] = {
    "someone": ["person", "people", "entered"],
    "somebody": ["person", "people", "entered"],
    "anyone": ["person", "people"],
    "people": ["person", "people"],
    "persons": ["person"],
    "man": ["person"],
    "woman": ["person"],
    "human": ["person"],
    "enter": ["enter", "entered", "entering"],
    "entered": ["entered", "enter"],
    "arrived": ["entered"],
    "came": ["entered"],
    "leave": ["left", "leave"],
    "exited": ["left"],
    "left": ["left"],
    "bag": ["bag", "backpack", "handbag", "suitcase"],
    "bags": ["bag", "backpack", "handbag", "suitcase"],
    "loiter": ["loitering", "loiter"],
    "loitered": ["loitering"],
    "zone": ["zone", "roi", "intrusion"],
    "intrusion": ["intrusion", "zone"],
    "stationary": ["stationary"],
}

_UUID_OR_ID_RE = re.compile(r"\b[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\b|\b[0-9a-f]{24,32}\b", re.IGNORECASE)
_ISO_TS_RE = re.compile(r"\b\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})?\b")


def _coerce_ts_ms(val: str | int | None) -> int | None:
    if val is None or val == "":
        return None
    if isinstance(val, int):
        return val
    s = str(val).strip()
    if s.isdigit():
        return int(s)
    dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    return int(round(dt.timestamp() * 1000))


def parse_time_window(
    question: str,
    *,
    from_ts: str | int | None = None,
    to_ts: str | int | None = None,
    now_ms: int | None = None,
) -> tuple[int | None, int | None]:
    """Deterministically parse natural-language time phrases ('last 5 minutes', 'today', etc.)."""
    explicit_from = _coerce_ts_ms(from_ts)
    explicit_to = _coerce_ts_ms(to_ts)
    if explicit_from is not None or explicit_to is not None:
        return explicit_from, explicit_to

    ref_ms = now_ms if now_ms is not None else int(time.time() * 1000)
    q_lower = question.lower()

    m_sec = re.search(r"\b(?:last|past)\s+(?:(\d+)\s+)?seconds?\b", q_lower)
    if m_sec:
        n = int(m_sec.group(1) or 1)
        return ref_ms - n * 1000, ref_ms

    m_min = re.search(r"\b(?:last|past)\s+(?:(\d+)\s+)?minutes?\b", q_lower)
    if m_min:
        n = int(m_min.group(1) or 1)
        return ref_ms - n * 60_000, ref_ms

    m_hr = re.search(r"\b(?:last|past)\s+(?:(\d+)\s+)?hours?\b", q_lower)
    if m_hr:
        n = int(m_hr.group(1) or 1)
        return ref_ms - n * 3_600_000, ref_ms

    if re.search(r"\btoday\b", q_lower):
        local_now = datetime.fromtimestamp(ref_ms / 1000.0).astimezone()
        start_today = local_now.replace(hour=0, minute=0, second=0, microsecond=0)
        return int(start_today.timestamp() * 1000), ref_ms

    if re.search(r"\byesterday\b", q_lower):
        local_now = datetime.fromtimestamp(ref_ms / 1000.0).astimezone()
        start_today = local_now.replace(hour=0, minute=0, second=0, microsecond=0)
        start_yday = start_today - timedelta(days=1)
        return int(start_yday.timestamp() * 1000), int(start_today.timestamp() * 1000) - 1

    return None, None


def extract_query_terms(question: str) -> tuple[list[str], list[str]]:
    """Return ``(fts_search_terms, specific_subject_terms)`` from ``question``."""
    raw_tokens = re.findall(r"[a-zA-Z0-9_]+", question.lower())
    fts_terms: list[str] = []
    specific_terms: list[str] = []

    for tok in raw_tokens:
        if len(tok) <= 1 or tok.isdigit() or tok in _GENERAL_INTENT_WORDS:
            continue
        expanded = _SYNONYMS.get(tok, [tok])
        for term in expanded:
            if term not in fts_terms:
                fts_terms.append(term)
        if tok not in specific_terms:
            specific_terms.append(tok)

    return fts_terms, specific_terms


def _item_matches_terms(item: ChatContextItem, specific_terms: list[str]) -> bool:
    hay = f"{item.type} {item.text}".lower()
    for term in specific_terms:
        variants = _SYNONYMS.get(term, [term])
        if any(v in hay for v in variants):
            return True
    return False


def enforce_grounding(
    answer: str,
    cited_ids: list[str],
    retrieved_items: list[ChatContextItem],
) -> tuple[str, list[ChatCitation]]:
    """Keep only cited IDs/timestamps that exist verbatim in ``retrieved_items``."""
    valid_by_id = {item.id: item for item in retrieved_items}
    valid_ts = {item.timestamp for item in retrieved_items}
    # Also allow matching up to second precision (e.g. without microseconds)
    valid_ts_prefixes = {ts[:19] for ts in valid_ts if len(ts) >= 19}

    verified: list[ChatCitation] = []
    seen_ids: set[str] = set()
    rejected_any_id = False

    for cid in cited_ids:
        item = valid_by_id.get(cid)
        if item is not None:
            if cid not in seen_ids:
                seen_ids.add(cid)
                verified.append(
                    ChatCitation(
                        id=item.id,
                        timestamp=item.timestamp,
                        type=item.type,
                        text=item.text,
                        thumbnail_url=item.thumbnail_url,
                    )
                )
        else:
            rejected_any_id = True

    cleaned_answer = (answer or "").strip()

    # Check inline IDs inside the prose
    for match in _UUID_OR_ID_RE.findall(cleaned_answer):
        if match not in valid_by_id:
            cleaned_answer = cleaned_answer.replace(match, "[unverified-id-removed]")
            rejected_any_id = True

    # Check inline ISO timestamps inside the prose
    for ts_match in _ISO_TS_RE.findall(cleaned_answer):
        if ts_match not in valid_ts and ts_match[:19] not in valid_ts_prefixes:
            cleaned_answer = cleaned_answer.replace(ts_match, "[unverified-time-removed]")

    if not cleaned_answer or cleaned_answer == NO_EVIDENCE_MESSAGE:
        return NO_EVIDENCE_MESSAGE, []

    if rejected_any_id and not verified and cited_ids:
        return NO_EVIDENCE_MESSAGE, []

    return cleaned_answer, verified


@router.post("/chat/ask", response_model=ChatAskResponse)
async def ask_video_chat(payload: ChatAskRequest, request: Request) -> ChatAskResponse:
    """Answer a question over persisted events & descriptions with strict grounding."""
    repo = request.app.state.repo
    vlm_worker = getattr(request.app.state, "vlm_worker", None)
    question = payload.question.strip()

    from_ms, to_ms = parse_time_window(
        question,
        from_ts=payload.from_ts,
        to_ts=payload.to_ts,
    )
    fts_terms, specific_terms = extract_query_terms(question)
    fts_query = " ".join(fts_terms) if fts_terms else None

    fts_events = (
        await repo.query_events(
            source_id=payload.source_id,
            from_ts_ms=from_ms,
            to_ts_ms=to_ms,
            q=fts_query,
            fts_operator="OR",
            limit=30,
        )
        if fts_query
        else []
    )
    fts_descs = (
        await repo.query_descriptions(
            source_id=payload.source_id,
            from_ts_ms=from_ms,
            to_ts_ms=to_ms,
            q=fts_query,
            fts_operator="OR",
            limit=20,
        )
        if fts_query
        else []
    )
    count_events = await repo.query_events(
        source_id=payload.source_id,
        event_type="count_changed",
        from_ts_ms=from_ms,
        to_ts_ms=to_ms,
        limit=25,
    )
    recent_events = await repo.query_events(
        source_id=payload.source_id,
        from_ts_ms=from_ms,
        to_ts_ms=to_ms,
        limit=20,
    )
    recent_descs = await repo.query_descriptions(
        source_id=payload.source_id,
        from_ts_ms=from_ms,
        to_ts_ms=to_ms,
        limit=10,
    )

    merged: dict[str, ChatContextItem] = {}

    def _add_ev(ev: Any) -> None:
        if ev.id not in merged:
            merged[ev.id] = ChatContextItem(
                id=ev.id,
                timestamp=ev.timestamp_utc,
                timestamp_ms=ev.timestamp_ms,
                type=ev.event_type,
                text=ev.label,
                source=ev.source_id,
                thumbnail_url=ev.evidence_url,
            )

    def _add_desc(desc: Any) -> None:
        if desc.id not in merged:
            merged[desc.id] = ChatContextItem(
                id=desc.id,
                timestamp=desc.timestamp_utc,
                timestamp_ms=desc.timestamp_ms,
                type="scene_description",
                text=desc.summary,
                source=desc.source_id,
                thumbnail_url=desc.thumbnail_url,
            )

    for ev in fts_events:
        _add_ev(ev)
    for ds in fts_descs:
        _add_desc(ds)
    for ev in count_events:
        _add_ev(ev)
    for ev in recent_events:
        _add_ev(ev)
    for ds in recent_descs:
        _add_desc(ds)

    all_items = sorted(merged.values(), key=lambda x: x.timestamp_ms, reverse=True)

    # Check if there is any relevant evidence in the retrieved pool.
    if not all_items:
        return ChatAskResponse(
            answer=NO_EVIDENCE_MESSAGE,
            citations=[],
            is_ai_generated=True,
            disclaimer=AI_DISCLAIMER,
        )

    if specific_terms and not fts_events and not fts_descs:
        if not any(_item_matches_terms(item, specific_terms) for item in all_items):
            return ChatAskResponse(
                answer=NO_EVIDENCE_MESSAGE,
                citations=[],
                is_ai_generated=True,
                disclaimer=AI_DISCLAIMER,
            )

    context_slice = all_items[:35]

    if vlm_worker is None or vlm_worker.provider is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="VLM provider is not initialized.",
        )

    health = await vlm_worker.provider.health_check()
    if health.status != "healthy":
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"VLM provider unavailable: {health.detail}",
        )

    try:
        raw_qa = await vlm_worker.provider.answer_query(question, context_slice)
    except Exception as exc:
        logger.warning("Ask-the-video provider failure: %s: %s", type(exc).__name__, exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"VLM query failed ({type(exc).__name__}).",
        ) from exc

    verified_answer, verified_citations = enforce_grounding(
        raw_qa.answer,
        raw_qa.cited_ids,
        context_slice,
    )
    return ChatAskResponse(
        answer=verified_answer,
        citations=verified_citations,
        is_ai_generated=True,
        disclaimer=AI_DISCLAIMER,
    )
