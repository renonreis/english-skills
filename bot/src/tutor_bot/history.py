"""Session history on disk: one SQLite file the bot writes as each talk happens (spec 0006).

The file is `history.sqlite3` in the app's Application Support folder. It keeps
text only: each session, its turns (yours and Sam's, in the order they
started), and later the feedback review. The schema is numbered and only ever
grows by new tables and columns, so later features add to it without
reshaping saved talks.

`open_history` returns a `History` or a `HistoryFailure` value, never raises:
a broken history must never stop a talk. Every `History` method runs its SQL
on one worker thread that owns the connection, so the audio pipeline never
waits on the disk. `SessionRecorder` is the observer that turns a talk's frames
into rows; its decisions live in the pure helpers above it.
"""

from __future__ import annotations

import asyncio
import os
import sqlite3
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, TypeVar

from loguru import logger
from pipecat.frames.frames import (
    BotStartedSpeakingFrame,
    BotStoppedSpeakingFrame,
    InterruptionFrame,
    TranscriptionFrame,
    TTSTextFrame,
    UserStartedSpeakingFrame,
    UserStoppedSpeakingFrame,
)
from pipecat.observers.base_observer import BaseObserver, FramePushed
from pipecat.processors.frame_processor import FrameDirection

_T = TypeVar("_T")

# The default scenario until feature 7 passes the one you pick: (id, name).
FREE_TALK = ("free_talk", "Free talk")
# Why a session ended: Stop or app quit, one of spec 0004's engine_error codes, or
# closed at the next start because the last run never closed it.
END_REASONS = ("stopped", "internet", "gemini_quota", "gemini_key_invalid", "gemini_error", "lost")
FEEDBACK_STATUSES = ("ready", "too_short", "failed")
FEEDBACK_KINDS = ("mistake", "phrase", "vocabulary")
LIST_LIMIT_RANGE = (1, 200)

_SCHEMA_V1 = """
CREATE TABLE session (
    id INTEGER PRIMARY KEY,
    started_at TEXT NOT NULL,
    ended_at TEXT,
    end_reason TEXT,
    scenario_id TEXT NOT NULL,
    scenario_name TEXT NOT NULL,
    model TEXT NOT NULL,
    voice TEXT NOT NULL,
    prompt TEXT NOT NULL,
    CHECK ((ended_at IS NULL) = (end_reason IS NULL))
) STRICT;
CREATE INDEX session_newest ON session (started_at DESC, id DESC);
CREATE TABLE turn (
    id INTEGER PRIMARY KEY,
    session_id INTEGER NOT NULL REFERENCES session (id) ON DELETE CASCADE,
    seq INTEGER NOT NULL,
    speaker TEXT NOT NULL CHECK (speaker IN ('learner', 'tutor')),
    text TEXT NOT NULL CHECK (text <> ''),
    at TEXT NOT NULL,
    interrupted INTEGER NOT NULL DEFAULT 0,
    CHECK (interrupted IN (0, 1) AND (speaker = 'tutor' OR interrupted = 0)),
    UNIQUE (session_id, seq)
) STRICT;
CREATE TABLE feedback (
    session_id INTEGER PRIMARY KEY REFERENCES session (id) ON DELETE CASCADE,
    created_at TEXT NOT NULL,
    status TEXT NOT NULL,
    model TEXT NOT NULL
) STRICT;
CREATE TABLE feedback_item (
    id INTEGER PRIMARY KEY,
    session_id INTEGER NOT NULL REFERENCES feedback (session_id) ON DELETE CASCADE,
    seq INTEGER NOT NULL,
    kind TEXT NOT NULL,
    quote TEXT,
    better TEXT NOT NULL,
    note TEXT,
    turn_id INTEGER REFERENCES turn (id) ON DELETE SET NULL,
    UNIQUE (session_id, seq)
) STRICT;
"""

# Index 0 builds schema version 1. Later versions only add tables and columns.
MIGRATIONS: tuple[str, ...] = (_SCHEMA_V1,)


# Values


@dataclass(frozen=True)
class SessionMeta:
    """What a session records when it starts."""

    started_at: str
    scenario_id: str
    scenario_name: str
    model: str
    voice: str
    prompt: str


@dataclass(frozen=True)
class SavedTurn:
    """One stored turn, yours or Sam's."""

    id: int
    seq: int
    speaker: str
    text: str
    at: str
    interrupted: bool


@dataclass(frozen=True)
class FeedbackItem:
    """One line of a feedback review."""

    kind: str
    better: str
    quote: str | None = None
    note: str | None = None
    turn_id: int | None = None


@dataclass(frozen=True)
class Feedback:
    """The review of one session (feature 8 decides its content)."""

    created_at: str
    status: str
    model: str
    items: tuple[FeedbackItem, ...] = ()


@dataclass(frozen=True)
class SessionSummary:
    """One row of the newest first list."""

    id: int
    started_at: str
    ended_at: str | None
    scenario_name: str
    learner_turns: int
    has_feedback: bool


@dataclass(frozen=True)
class SessionRecord:
    """A whole session: its fields, its turns by seq, and its feedback if any."""

    id: int
    meta: SessionMeta
    ended_at: str | None
    end_reason: str | None
    turns: tuple[SavedTurn, ...]
    feedback: Feedback | None


@dataclass(frozen=True)
class HistoryFailure:
    """History could not be opened; the talk goes on without it."""

    reason: str


# Pure helpers


def utc_iso(ts: float) -> str:
    """A Unix time as UTC ISO 8601 with milliseconds, like 2026-12-09T14:03:22.123Z (pure)."""
    return datetime.fromtimestamp(ts, UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def history_health(history: History | HistoryFailure | None) -> str:
    """The `/health` history field: on, off (HISTORY_PATH=off), or failed (pure)."""
    if history is None:
        return "off"
    return "failed" if isinstance(history, HistoryFailure) else "on"


def version_problem(version: int, known: int) -> str | None:
    """Why a file at `version` must not be written by code that knows `known` versions, or None (pure)."""
    if version > known:
        return f"schema version {version} is newer than this app knows ({known})"
    return None


def check_feedback(feedback: Feedback) -> None:
    """Raise ValueError on a status or item kind this schema does not know (a caller bug)."""
    if feedback.status not in FEEDBACK_STATUSES:
        raise ValueError(f"feedback status must be one of {FEEDBACK_STATUSES}, not {feedback.status!r}")
    for item in feedback.items:
        if item.kind not in FEEDBACK_KINDS:
            raise ValueError(f"feedback kind must be one of {FEEDBACK_KINDS}, not {item.kind!r}")


def check_limit(limit: int) -> None:
    """Raise ValueError when a page size is outside 1 to 200 (a caller bug)."""
    low, high = LIST_LIMIT_RANGE
    if not low <= limit <= high:
        raise ValueError(f"limit must be from {low} to {high}, not {limit}")


# The SQL, run on the worker thread only


def _open(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(path.parent, 0o700)
    os.close(os.open(path, os.O_CREAT | os.O_RDWR, 0o600))
    os.chmod(path, 0o600)
    conn = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
    try:
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        problem = version_problem(version, len(MIGRATIONS))
        if problem:
            raise _NewerFile(problem)
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA synchronous = NORMAL")
        conn.execute("PRAGMA secure_delete = ON")
        for number in range(version, len(MIGRATIONS)):
            conn.executescript(f"BEGIN;\n{MIGRATIONS[number]}\nPRAGMA user_version = {number + 1};\nCOMMIT;")
    except BaseException:
        conn.close()
        raise
    return conn


class _NewerFile(Exception):
    pass


def _start_session(conn: sqlite3.Connection, meta: SessionMeta) -> int:
    cur = conn.execute(
        "INSERT INTO session (started_at, scenario_id, scenario_name, model, voice, prompt) VALUES (?, ?, ?, ?, ?, ?)",
        (meta.started_at, meta.scenario_id, meta.scenario_name, meta.model, meta.voice, meta.prompt),
    )
    return int(cur.lastrowid or 0)


def _add_turn(
    conn: sqlite3.Connection, session_id: int, seq: int, speaker: str, text: str, at: str, interrupted: bool
) -> int:
    cur = conn.execute(
        "INSERT INTO turn (session_id, seq, speaker, text, at, interrupted) VALUES (?, ?, ?, ?, ?, ?)",
        (session_id, seq, speaker, text, at, int(interrupted)),
    )
    return int(cur.lastrowid or 0)


def _append_learner_text(conn: sqlite3.Connection, turn_id: int, text: str) -> None:
    conn.execute("UPDATE turn SET text = text || ' ' || ? WHERE id = ? AND speaker = 'learner'", (text, turn_id))


def _has_learner_turn(conn: sqlite3.Connection, session_id: int) -> bool:
    row = conn.execute("SELECT 1 FROM turn WHERE session_id = ? AND speaker = 'learner' LIMIT 1", (session_id,))
    return row.fetchone() is not None


def _end_session(conn: sqlite3.Connection, session_id: int, ended_at: str, reason: str) -> bool:
    if reason not in END_REASONS:
        raise ValueError(f"end reason must be one of {END_REASONS}, not {reason!r}")
    with _transaction(conn):
        if not _has_learner_turn(conn, session_id):
            conn.execute("DELETE FROM session WHERE id = ?", (session_id,))
            return False
        conn.execute(
            "UPDATE session SET ended_at = ?, end_reason = ? WHERE id = ? AND ended_at IS NULL",
            (ended_at, reason, session_id),
        )
        return True


def _recover(conn: sqlite3.Connection) -> tuple[int, int]:
    with _transaction(conn):
        removed = conn.execute(
            "DELETE FROM session WHERE NOT EXISTS "
            "(SELECT 1 FROM turn WHERE turn.session_id = session.id AND speaker = 'learner')"
        ).rowcount
        closed = conn.execute(
            "UPDATE session SET end_reason = 'lost', "
            "ended_at = (SELECT max(at) FROM turn WHERE turn.session_id = session.id) "
            "WHERE ended_at IS NULL"
        ).rowcount
    return closed, removed


def _list_sessions(conn: sqlite3.Connection, limit: int, before: tuple[str, int] | None) -> list[SessionSummary]:
    check_limit(limit)
    where, args = ("WHERE (s.started_at, s.id) < (?, ?)", [*before]) if before else ("", [])
    rows = conn.execute(
        "SELECT s.id, s.started_at, s.ended_at, s.scenario_name, "
        "(SELECT count(*) FROM turn t WHERE t.session_id = s.id AND t.speaker = 'learner'), "
        "EXISTS (SELECT 1 FROM feedback f WHERE f.session_id = s.id) "
        f"FROM session s {where} ORDER BY s.started_at DESC, s.id DESC LIMIT ?",
        (*args, limit),
    ).fetchall()
    return [SessionSummary(r[0], r[1], r[2], r[3], r[4], bool(r[5])) for r in rows]


def _get_session(conn: sqlite3.Connection, session_id: int) -> SessionRecord | None:
    row = conn.execute(
        "SELECT started_at, scenario_id, scenario_name, model, voice, prompt, ended_at, end_reason "
        "FROM session WHERE id = ?",
        (session_id,),
    ).fetchone()
    if row is None:
        return None
    turns = tuple(
        SavedTurn(r[0], r[1], r[2], r[3], r[4], bool(r[5]))
        for r in conn.execute(
            "SELECT id, seq, speaker, text, at, interrupted FROM turn WHERE session_id = ? ORDER BY seq",
            (session_id,),
        )
    )
    feedback = None
    head = conn.execute("SELECT created_at, status, model FROM feedback WHERE session_id = ?", (session_id,)).fetchone()
    if head is not None:
        items = tuple(
            FeedbackItem(kind=r[0], better=r[1], quote=r[2], note=r[3], turn_id=r[4])
            for r in conn.execute(
                "SELECT kind, better, quote, note, turn_id FROM feedback_item WHERE session_id = ? ORDER BY seq",
                (session_id,),
            )
        )
        feedback = Feedback(created_at=head[0], status=head[1], model=head[2], items=items)
    return SessionRecord(session_id, SessionMeta(*row[:6]), row[6], row[7], turns, feedback)


def _save_feedback(conn: sqlite3.Connection, session_id: int, feedback: Feedback) -> bool:
    check_feedback(feedback)
    with _transaction(conn):
        if conn.execute("SELECT 1 FROM session WHERE id = ?", (session_id,)).fetchone() is None:
            return False
        conn.execute("DELETE FROM feedback WHERE session_id = ?", (session_id,))
        conn.execute(
            "INSERT INTO feedback (session_id, created_at, status, model) VALUES (?, ?, ?, ?)",
            (session_id, feedback.created_at, feedback.status, feedback.model),
        )
        conn.executemany(
            "INSERT INTO feedback_item (session_id, seq, kind, quote, better, note, turn_id) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            [
                (session_id, n, i.kind, i.quote, i.better, i.note, i.turn_id)
                for n, i in enumerate(feedback.items, start=1)
            ],
        )
    return True


def _delete_session(conn: sqlite3.Connection, session_id: int) -> bool:
    return conn.execute("DELETE FROM session WHERE id = ?", (session_id,)).rowcount > 0


class _transaction:
    """BEGIN, then COMMIT, or ROLLBACK on an exception (the connection runs in autocommit)."""

    def __init__(self, conn: sqlite3.Connection):
        self._conn = conn

    def __enter__(self) -> None:
        self._conn.execute("BEGIN")

    def __exit__(self, kind: Any, _value: Any, _tb: Any) -> None:
        self._conn.execute("ROLLBACK" if kind else "COMMIT")


# The store


@dataclass
class History:
    """The open history file. Every method runs on its one worker thread, in call order."""

    path: Path
    _conn: sqlite3.Connection = field(repr=False)
    _worker: ThreadPoolExecutor = field(default_factory=lambda: ThreadPoolExecutor(max_workers=1), repr=False)

    async def _run(self, fn: Callable[..., _T], *args: Any) -> _T:
        return await asyncio.wrap_future(self._worker.submit(fn, self._conn, *args))

    async def recover(self) -> tuple[int, int]:
        """Close sessions the last run left open (as `lost`), remove ones with no turn of yours: (closed, removed)."""
        return await self._run(_recover)

    async def start_session(self, meta: SessionMeta) -> int:
        """Insert an open session and return its id."""
        return await self._run(_start_session, meta)

    async def add_turn(
        self, session_id: int, seq: int, speaker: str, text: str, at: str, interrupted: bool = False
    ) -> int:
        """Insert one turn and return its id."""
        return await self._run(_add_turn, session_id, seq, speaker, text, at, interrupted)

    async def append_learner_text(self, turn_id: int, text: str) -> None:
        """Add later words to one of your turns, joined with one space."""
        await self._run(_append_learner_text, turn_id, text)

    async def end_session(self, session_id: int, ended_at: str, reason: str) -> bool:
        """Close a session; remove it instead when it has no turn of yours. True when it was kept."""
        return await self._run(_end_session, session_id, ended_at, reason)

    async def list_sessions(self, limit: int = 50, before: tuple[str, int] | None = None) -> list[SessionSummary]:
        """Sessions newest first, `limit` at a time; the last row's (started_at, id) as `before` gives the next page."""
        return await self._run(_list_sessions, limit, before)

    async def get_session(self, session_id: int) -> SessionRecord | None:
        """One session with its turns in order and its feedback, or None."""
        return await self._run(_get_session, session_id)

    async def save_feedback(self, session_id: int, feedback: Feedback) -> bool:
        """Store a session's feedback, replacing any earlier one; False for an unknown session."""
        return await self._run(_save_feedback, session_id, feedback)

    async def delete_session(self, session_id: int) -> bool:
        """Delete a session with its turns and feedback; False for an unknown id."""
        return await self._run(_delete_session, session_id)

    def close(self) -> None:
        """Finish pending writes and close the file."""
        self._worker.submit(self._conn.close).result()
        self._worker.shutdown()


def open_history(path: Path) -> History | HistoryFailure:
    """Open (and create or migrate) the history file; a failure is a value, never a raise."""
    worker = ThreadPoolExecutor(max_workers=1)
    try:
        conn = worker.submit(_open, path).result()
    except _NewerFile as e:
        worker.shutdown()
        return HistoryFailure(f"{path}: {e}")
    except (OSError, sqlite3.Error) as e:
        worker.shutdown()
        return HistoryFailure(f"{path}: {e}")
    return History(path, conn, worker)


# Recording a talk


@dataclass
class OpenTurn:
    """A turn being recorded: its order, start time, words so far, and row once written."""

    seq: int
    at: str
    texts: list[str] = field(default_factory=list)
    row_id: int | None = None
    interrupted: bool = False


def joined(texts: list[str]) -> str:
    """The words of a turn as one line (pure)."""
    return " ".join(texts)


def learner_target(speaking: OpenTurn | None, last: OpenTurn | None) -> OpenTurn | None:
    """Which turn of yours a transcript belongs to: the one you are in, else your last one (pure).

    Gemini can send your words after Sam has started to answer; they still
    belong to the turn you just finished, not to the next one (spec 0006, AC-2).
    """
    return speaking if speaking is not None else last


class SessionRecorder(BaseObserver):
    """Writes one talk into the history as it happens (spec 0006).

    Your turn opens at UserStartedSpeaking and its row is written at its first
    transcript text; Sam's turn opens at BotStartedSpeaking (or its first text)
    and is written at BotStoppedSpeaking. Turns are numbered in the order they
    started. A write error is logged and the talk goes on.
    """

    def __init__(self, history: History, clock: Callable[[], float] = time.time):
        super().__init__()
        self._history = history
        self._clock = clock
        self._session_id: int | None = None
        self._seq = 0
        self._speaking: OpenTurn | None = None  # your turn, while you speak
        self._last: OpenTurn | None = None  # your last finished turn
        self._tutor: OpenTurn | None = None  # Sam's turn, while Sam speaks

    @property
    def session_id(self) -> int | None:
        """The session row this talk writes to, once started."""
        return self._session_id

    async def start(self, meta: SessionMeta) -> None:
        """Insert this talk's session row."""
        self._session_id = await self._safe(self._history.start_session(meta))

    async def finish(self, reason: str) -> None:
        """Write Sam's open turn, then close the session (removed if you never spoke)."""
        await self._write_tutor()
        if self._session_id is not None:
            await self._safe(self._history.end_session(self._session_id, utc_iso(self._clock()), reason))

    def _open(self) -> OpenTurn:
        self._seq += 1
        return OpenTurn(seq=self._seq, at=utc_iso(self._clock()))

    async def on_push_frame(self, data: FramePushed):
        if not data.first_push or self._session_id is None:
            return
        frame = data.frame
        downstream = data.direction == FrameDirection.DOWNSTREAM
        if isinstance(frame, UserStartedSpeakingFrame) and downstream:
            self._speaking = self._open()
        elif isinstance(frame, UserStoppedSpeakingFrame) and downstream:
            if self._speaking is not None:
                self._last, self._speaking = self._speaking, None
        elif isinstance(frame, TranscriptionFrame) and frame.text.strip():
            await self._learner_words(frame.text.strip())
        elif isinstance(frame, BotStartedSpeakingFrame) and downstream:
            if self._tutor is None:
                self._tutor = self._open()
        elif isinstance(frame, TTSTextFrame) and frame.text.strip():
            if self._tutor is None:
                self._tutor = self._open()
            self._tutor.texts.append(frame.text.strip())
        elif isinstance(frame, InterruptionFrame) and downstream:
            if self._tutor is not None:
                self._tutor.interrupted = True
        elif isinstance(frame, BotStoppedSpeakingFrame) and downstream:
            await self._write_tutor()

    async def _learner_words(self, text: str) -> None:
        turn = learner_target(self._speaking, self._last)
        if turn is None:  # words with no turn signal before them: give them a turn of their own
            turn = self._last = self._open()
        turn.texts.append(text)
        if turn.row_id is None and self._session_id is not None:
            turn.row_id = await self._safe(
                self._history.add_turn(self._session_id, turn.seq, "learner", joined(turn.texts), turn.at)
            )
        elif turn.row_id is not None:
            await self._safe(self._history.append_learner_text(turn.row_id, text))

    async def _write_tutor(self) -> None:
        turn, self._tutor = self._tutor, None
        if turn is None or not turn.texts or self._session_id is None:
            return
        await self._safe(
            self._history.add_turn(self._session_id, turn.seq, "tutor", joined(turn.texts), turn.at, turn.interrupted)
        )

    async def _safe(self, call: Any) -> Any:
        try:
            return await call
        except sqlite3.Error as e:
            logger.error(f"History write failed: {e}")
            return None
