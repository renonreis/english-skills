"""Past talks for the window: list, open, delete, and review a saved talk (spec 0012).

The pure helpers turn history rows into what the window reads; `add_past_talk_routes`
puts the four routes on the bot's app, behind the same guard as the rest. A talk
still open is left out and answers 404, so nothing is read or deleted while it is
being written. The log gets talk ids, never words.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Awaitable, Callable

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from loguru import logger

from .history import Feedback, History, HistoryFailure, SessionRecord, SessionSummary, history_health
from .review import Reviews, review_body, too_short
from .turns import Turn

PAGE_SIZE = 50


# Pure helpers


def page_body(rows: list[SessionSummary], size: int) -> dict:
    """One page of the list from up to `size + 1` rows: the extra one only says there are more (pure)."""
    return {
        "sessions": [
            {"id": r.id, "started_at": r.started_at, "ended_at": r.ended_at, "scenario_name": r.scenario_name}
            for r in rows[:size]
        ],
        "more": len(rows) > size,
    }


def stored_review(feedback: Feedback | None) -> dict | None:
    """A saved review in the shape of `/api/review`, or None for a talk without one (pure).

    The history keeps no failure reason, so a saved failure answers none.
    """
    if feedback is None:
        return None
    return {
        "status": feedback.status,
        "reason": None,
        "items": [{"kind": i.kind, "quote": i.quote, "better": i.better, "note": i.note} for i in feedback.items],
    }


def session_body(record: SessionRecord, review: dict | None) -> dict:
    """One whole talk as the window reads it: its fields, its turns by seq, and its review (pure)."""
    return {
        "id": record.id,
        "started_at": record.meta.started_at,
        "ended_at": record.ended_at,
        "scenario_name": record.meta.scenario_name,
        "turns": [
            {"seq": t.seq, "speaker": t.speaker, "text": t.text, "interrupted": t.interrupted} for t in record.turns
        ],
        "review": review,
    }


def saved_turns(record: SessionRecord) -> tuple[Turn, ...]:
    """A saved talk's turns as the review reads them (pure)."""
    return tuple(Turn(t.seq, t.speaker, t.text, t.interrupted, False) for t in record.turns)


# The routes


def add_past_talk_routes(
    app: FastAPI,
    history: History | HistoryFailure | None,
    reviews: Reviews,
    gemini_key: Callable[[], Awaitable[tuple[str | None, str]]],
) -> None:
    """Add the past talk routes; `gemini_key` answers (key, "") when a review can be asked, else (None, why)."""

    def store() -> History:
        if not isinstance(history, History):
            raise HTTPException(status_code=503, detail=f"history_{history_health(history)}")
        return history

    async def ended_talk(session_id: int) -> SessionRecord:
        record = await store().get_session(session_id)
        if record is None or record.ended_at is None:
            raise HTTPException(status_code=404, detail="unknown talk")
        return record

    @app.exception_handler(sqlite3.Error)
    async def history_broke(_request: Request, error: sqlite3.Error):
        logger.error(f"History request failed with {type(error).__name__}")
        return JSONResponse({"detail": "history_failed"}, status_code=503)

    @app.get("/api/sessions")
    async def sessions(before_at: str | None = None, before_id: int | None = None):
        before = (before_at, before_id) if before_at is not None and before_id is not None else None
        return page_body(await store().list_sessions(limit=PAGE_SIZE + 1, before=before), PAGE_SIZE)

    @app.get("/api/sessions/{session_id}")
    async def session(session_id: int):
        record = await ended_talk(session_id)
        # What is in memory is newer than the file, and knows why a review failed.
        held = reviews.for_session(session_id)
        return session_body(record, review_body(held) if held else stored_review(record.feedback))

    @app.delete("/api/sessions/{session_id}", status_code=204)
    async def delete(session_id: int):
        await ended_talk(session_id)
        # First, so a review being written cannot land on a later talk that gets the same id.
        reviews.forget(session_id)
        await store().delete_session(session_id)
        logger.info(f"History: deleted talk {session_id}")
        return Response(status_code=204)

    @app.post("/api/sessions/{session_id}/review", status_code=202)
    async def write_review(session_id: int):
        turns = saved_turns(await ended_talk(session_id))
        # A talk too short to judge costs no request, so it needs no key.
        key, why = ("", "") if too_short(turns) else await gemini_key()
        if key is None:
            raise HTTPException(status_code=503, detail=why)
        logger.info(f"History: writing the review of talk {session_id}")
        return review_body(reviews.write_saved(session_id, key, turns))
