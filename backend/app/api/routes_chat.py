"""Ask-the-video natural language Q&A endpoint with SQLite FTS5 retrieval and strict grounding."""

from __future__ import annotations

import asyncio
import inspect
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
    build_label_map,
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
    "arrive": ["entered"],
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

_ACTION_QUERY_TERMS = {
    "enter",
    "entered",
    "arrive",
    "arrived",
    "came",
    "leave",
    "exited",
    "left",
    "loiter",
    "loitered",
    "zone",
    "intrusion",
    "stationary",
}

_UUID_OR_ID_RE = re.compile(
    r"\b[0-9a-f]{8}(?:-[0-9a-f]{4}){2,3}(?:-[0-9a-f]{1,12})?\b|\b[0-9a-f]{24,32}\b",
    re.IGNORECASE,
)
_ISO_TS_RE = re.compile(r"\b\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})?\b")
_BRACKET_LABEL_GROUP_RE = re.compile(r"\[(\s*E\d+(?:\s*[,;/]\s*E\d+)*\s*)\]", re.IGNORECASE)
_BRACKET_LABEL_RE = re.compile(r"\b(E\d+)\b", re.IGNORECASE)
_LABEL_TOKEN_RE = re.compile(r"^\[?(E\d+)\]?$", re.IGNORECASE)
_TRACK_ID_RE = re.compile(r"#(\d+)")
_KNOWN_CLASSES = ("person", "backpack", "handbag", "suitcase", "bag", "bicycle", "car", "dog", "cat", "chair")


def _detect_target_event_types(question: str) -> list[str]:
    """Identify which event_type values a user question primarily asks about."""
    q_lower = question.lower()
    words = set(re.findall(r"[a-z]+", q_lower))
    targets: list[str] = []
    if words & {"enter", "entered", "entering", "entry", "arrive", "arrived", "came", "come"}:
        targets.append("entered")
    if words & {"left", "leave", "leaving", "exit", "exited", "exiting", "depart", "departed", "gone"}:
        targets.append("left")
    if words & {"count", "many", "people", "number", "total", "crowd"}:
        targets.append("count_changed")
    if (words & {"stationary", "still", "unattended", "abandoned", "parked", "stopped"}) or "left behind" in q_lower:
        targets.append("object_stationary")
    return targets


def _evenly_sample_items(items: list[ChatContextItem], max_items: int) -> list[ChatContextItem]:
    """Select up to max_items evenly spaced across a time-ordered list."""
    if len(items) <= max_items:
        return items
    if max_items <= 1:
        return items[:max_items]
    indices = [round(i * (len(items) - 1) / (max_items - 1)) for i in range(max_items)]
    return [items[idx] for idx in indices]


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
        if any(re.search(rf"\b{re.escape(v)}\b", hay) for v in variants):
            return True
    return False


def _has_relevant_evidence(all_items: list[ChatContextItem], specific_terms: list[str]) -> bool:
    """Verify whole-word subject evidence exists before invoking the LLM."""
    if not all_items:
        return False
    if not specific_terms:
        return True
    entity_terms = [t for t in specific_terms if t not in _ACTION_QUERY_TERMS]
    check_terms = entity_terms if entity_terms else specific_terms
    return any(_item_matches_terms(item, check_terms) for item in all_items)


def enforce_grounding(
    answer: str,
    cited_ids: list[str],
    retrieved_items: list[ChatContextItem],
    *,
    label_map: dict[str, ChatContextItem] | None = None,
) -> tuple[str, list[ChatCitation]]:
    """Convert valid labels (E1..En) or exact IDs to real event citations and strip unverified refs."""
    active_label_map = label_map if label_map is not None else build_label_map(retrieved_items)
    valid_by_id = {item.id: item for item in retrieved_items}
    valid_ts = {item.timestamp for item in retrieved_items}
    valid_ts_prefixes = {ts[:19] for ts in valid_ts if len(ts) >= 19}

    verified: list[ChatCitation] = []
    seen_ids: set[str] = set()

    def _add_citation(item: ChatContextItem) -> None:
        if item.id not in seen_ids:
            seen_ids.add(item.id)
            verified.append(
                ChatCitation(
                    id=item.id,
                    timestamp=item.timestamp,
                    type=item.type,
                    text=item.text,
                    thumbnail_url=item.thumbnail_url,
                )
            )

    for raw_ref in cited_ids:
        token = str(raw_ref or "").strip()
        if not token:
            continue
        lbl_match = _LABEL_TOKEN_RE.fullmatch(token)
        if lbl_match:
            mapped_item = active_label_map.get(lbl_match.group(1).upper())
            if mapped_item is not None:
                _add_citation(mapped_item)
            continue
        direct_item = valid_by_id.get(token)
        if direct_item is not None:
            _add_citation(direct_item)

    cleaned_answer = (answer or "").strip()

    # Resolve bracketed label groups like [E1] or [E28, E29, E30] to citations (when cited_ids is empty),
    # then strip all raw bracketed label tokens from the user-facing answer prose.
    for group_text in _BRACKET_LABEL_GROUP_RE.findall(cleaned_answer):
        for lbl in _BRACKET_LABEL_RE.findall(group_text):
            mapped_item = active_label_map.get(lbl.upper())
            if mapped_item is not None and not cited_ids:
                _add_citation(mapped_item)

    cleaned_answer = _BRACKET_LABEL_GROUP_RE.sub("", cleaned_answer)
    cleaned_answer = re.sub(r"[ \t]{2,}", " ", cleaned_answer)
    cleaned_answer = re.sub(r"\s+([.,;:!?])", r"\1", cleaned_answer).strip()

    # Check inline IDs inside the prose
    for match in _UUID_OR_ID_RE.findall(cleaned_answer):
        if match not in valid_by_id:
            cleaned_answer = cleaned_answer.replace(match, "[unverified-id-removed]")

    # Check inline ISO timestamps inside the prose
    for ts_match in _ISO_TS_RE.findall(cleaned_answer):
        if ts_match not in valid_ts and ts_match[:19] not in valid_ts_prefixes:
            cleaned_answer = cleaned_answer.replace(ts_match, "[unverified-time-removed]")

    if not cleaned_answer or cleaned_answer == NO_EVIDENCE_MESSAGE:
        return NO_EVIDENCE_MESSAGE, verified

    return cleaned_answer, verified


def build_deterministic_fallback(
    context_items: list[ChatContextItem],
    specific_terms: list[str],
    *,
    degraded: bool = False,
) -> ChatAskResponse:
    """Build a deterministic, non-AI response from retrieved events when LLM citations stay empty or fail."""
    matched = (
        [item for item in context_items if _item_matches_terms(item, specific_terms)]
        if specific_terms
        else []
    )
    selected = matched if matched else list(context_items)
    # Prefer concrete detection events over generic scene descriptions when available.
    event_only = [item for item in selected if item.type != "scene_description"]
    if event_only:
        selected = event_only
    selected = sorted(selected[:10], key=lambda item: item.timestamp_ms)

    track_ids: list[str] = []
    classes: list[str] = []
    for item in selected:
        for tid in _TRACK_ID_RE.findall(item.text):
            tag = f"#{tid}"
            if tag not in track_ids:
                track_ids.append(tag)
        lowered = item.text.lower()
        for cls_name in _KNOWN_CLASSES:
            if re.search(rf"\b{re.escape(cls_name)}\b", lowered) and cls_name not in classes:
                classes.append(cls_name)

    track_str = ", ".join(track_ids) if track_ids else "none"
    class_str = ", ".join(classes) if classes else "recorded objects"
    details = "; ".join(f"{item.type}: {item.text} ({item.timestamp})" for item in selected[:6])
    extra_note = f" (+{len(selected) - 6} more)" if len(selected) > 6 else ""

    answer = (
        f"Recorded {len(selected)} matching event(s) for classes [{class_str}] "
        f"(track IDs: {track_str}): {details}{extra_note}."
    )
    citations = [
        ChatCitation(
            id=item.id,
            timestamp=item.timestamp,
            type=item.type,
            text=item.text,
            thumbnail_url=item.thumbnail_url,
        )
        for item in selected
    ]
    return ChatAskResponse(
        answer=answer,
        citations=citations,
        is_ai_generated=False,
        degraded=degraded,
        disclaimer=(
            "Generated from recorded events (AI unavailable)."
            if degraded
            else "Deterministic summary built from recorded event logs (no AI generation)."
        ),
    )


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
    target_types = _detect_target_event_types(question)

    typed_events: list[Any] = []
    for et in target_types:
        typed_events.extend(
            await repo.query_events(
                source_id=payload.source_id,
                event_type=et,
                from_ts_ms=from_ms,
                to_ts_ms=to_ms,
                limit=100,
            )
        )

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
    count_events = (
        await repo.query_events(
            source_id=payload.source_id,
            event_type="count_changed",
            from_ts_ms=from_ms,
            to_ts_ms=to_ms,
            limit=25,
        )
        if "count_changed" not in target_types
        else []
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

    for ev in typed_events:
        _add_ev(ev)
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
    if not _has_relevant_evidence(all_items, specific_terms):
        return ChatAskResponse(
            answer=NO_EVIDENCE_MESSAGE,
            citations=[],
            is_ai_generated=False,
            degraded=False,
            disclaimer="No matching evidence found in the recorded event logs (no AI generation).",
        )

    if target_types:
        target_set = set(target_types)
        typed_items = [item for item in all_items if item.type in target_set]
        other_items = [item for item in all_items if item.type not in target_set]
        prioritized = _evenly_sample_items(typed_items, 25)
        remaining_slots = max(0, 35 - len(prioritized))
        context_slice = sorted(
            prioritized + other_items[:remaining_slots],
            key=lambda x: x.timestamp_ms,
            reverse=True,
        )
    else:
        context_slice = all_items[:35]
    label_map = build_label_map(context_slice)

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

    raw_qa = None
    try:
        raw_qa = await asyncio.wait_for(
            vlm_worker.provider.answer_query(question, context_slice),
            timeout=8.0,
        )
    except Exception as first_exc:
        logger.warning(
            "Ask-the-video provider failure (%s: %s); retrying once after 1 s.",
            type(first_exc).__name__,
            first_exc,
        )
        await asyncio.sleep(1.0)
        try:
            raw_qa = await asyncio.wait_for(
                vlm_worker.provider.answer_query(question, context_slice),
                timeout=8.0,
            )
        except Exception as retry_exc:
            logger.warning(
                "Ask-the-video retry failed (%s: %s); returning degraded deterministic fallback.",
                type(retry_exc).__name__,
                retry_exc,
            )
            return build_deterministic_fallback(context_slice, specific_terms, degraded=True)

    verified_answer, verified_citations = enforce_grounding(
        raw_qa.answer,
        raw_qa.cited_ids,
        context_slice,
        label_map=label_map,
    )

    if not verified_citations:
        logger.info("Ask-the-video returned 0 valid citations; retrying once with stricter instruction.")
        sig_params = inspect.signature(vlm_worker.provider.answer_query).parameters
        try:
            if "strict_retry" in sig_params:
                retry_qa = await vlm_worker.provider.answer_query(
                    question,
                    context_slice,
                    strict_retry=True,
                )
            else:
                retry_qa = await vlm_worker.provider.answer_query(
                    f"{question} (IMPORTANT: You MUST cite valid labels like [E1] in cited_ids.)",
                    context_slice,
                )
            verified_answer, verified_citations = enforce_grounding(
                retry_qa.answer,
                retry_qa.cited_ids,
                context_slice,
                label_map=label_map,
            )
        except Exception as exc:
            logger.warning("Ask-the-video retry failed (%s); falling back deterministically.", exc)
            verified_citations = []

    if not verified_citations:
        return build_deterministic_fallback(context_slice, specific_terms)

    return ChatAskResponse(
        answer=verified_answer,
        citations=verified_citations,
        is_ai_generated=True,
        disclaimer=AI_DISCLAIMER,
    )
