"""The session history store and recorder (spec 0006, AC-1 to AC-7, AC-9, AC-10)."""

import asyncio
import sqlite3
import stat
from typing import Any
from unittest.mock import MagicMock

import pytest
from pipecat.frames.frames import (
    BotStartedSpeakingFrame,
    BotStoppedSpeakingFrame,
    InterruptionFrame,
    TranscriptionFrame,
    TTSTextFrame,
    UserStartedSpeakingFrame,
    UserStoppedSpeakingFrame,
)
from pipecat.observers.base_observer import FramePushed
from pipecat.processors.frame_processor import FrameDirection
from pipecat.transports.base_output import BaseOutputTransport

from tutor_bot import gemini, history
from tutor_bot.config import Config
from tutor_bot.history import Feedback, FeedbackItem, History, HistoryFailure, SessionMeta
from tutor_bot.voices import VoiceChoice


def run(coro):
    return asyncio.run(coro)


def meta(started_at: str = "2026-12-09T10:00:00.000Z") -> SessionMeta:
    return SessionMeta(started_at, "free_talk", "Free talk", "gemini-4-live", "Kore", "persona_v5")


@pytest.fixture
def store(tmp_path):
    opened = history.open_history(tmp_path / "es" / "history.sqlite3")
    assert isinstance(opened, History)
    yield opened
    opened.close()


def rows(store: History, sql: str) -> list[tuple]:
    conn = sqlite3.connect(store.path)
    try:
        return conn.execute(sql).fetchall()
    finally:
        conn.close()


# Opening the file


def test_a_new_file_gets_schema_1_private_and_with_its_pragmas(store):
    assert rows(store, "PRAGMA user_version") == [(1,)]
    tables = {r[0] for r in rows(store, "SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert tables == {"session", "turn", "feedback", "feedback_item"}
    assert stat.S_IMODE(store.path.stat().st_mode) == 0o600
    assert stat.S_IMODE(store.path.parent.stat().st_mode) == 0o700
    assert rows(store, "PRAGMA journal_mode") == [("wal",)]


def test_reopening_runs_no_migration_again(tmp_path):
    path = tmp_path / "history.sqlite3"
    first = history.open_history(path)
    assert isinstance(first, History)
    first.close()
    again = history.open_history(path)
    assert isinstance(again, History)
    again.close()


def test_a_newer_file_is_never_written(tmp_path):
    path = tmp_path / "history.sqlite3"
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA user_version = 2")
    conn.close()
    before = path.read_bytes()
    opened = history.open_history(path)
    assert isinstance(opened, HistoryFailure)
    assert str(path) in opened.reason and "version 2" in opened.reason
    assert path.read_bytes() == before


def test_a_file_that_cannot_be_opened_is_a_failure_value(tmp_path):
    folder = tmp_path / "history.sqlite3"
    folder.mkdir()
    assert isinstance(history.open_history(folder), HistoryFailure)


def test_history_health():
    assert history.history_health(None) == "off"
    assert history.history_health(HistoryFailure("x")) == "failed"


def test_utc_iso():
    assert history.utc_iso(0.1234) == "1970-01-01T00:00:00.123Z"


def test_end_reasons_cover_every_engine_error_code():
    assert set(gemini.ENGINE_ERROR_CODES) <= set(history.END_REASONS)


def test_session_meta_is_free_talk_with_the_talks_settings():
    choice = VoiceChoice("en-gb-tutor-1", "en-GB", "Tutor 1")
    m = gemini.session_meta(Config(port=1, token="t"), 0.0, voice=choice)
    assert (m.scenario_id, m.scenario_name, m.model, m.voice, m.prompt) == (
        "free_talk",
        "Free talk",
        "gemini-4-live",
        "en-gb-tutor-1",
        "persona_v5",
    )


# The store


async def a_talk(store: History, started_at: str, learner_words: list[str]) -> int:
    sid = await store.start_session(meta(started_at))
    seq = 1
    await store.add_turn(sid, seq, "tutor", "Hi! How is your day going?", started_at)
    for words in learner_words:
        seq += 1
        await store.add_turn(sid, seq, "learner", words, started_at)
        seq += 1
        await store.add_turn(sid, seq, "tutor", "Nice.", started_at)
    await store.end_session(sid, started_at, "stopped")
    return sid


def test_list_is_newest_first_a_page_at_a_time(store):
    async def go():
        ids = [await a_talk(store, f"2026-12-0{d}T10:00:00.000Z", ["I go to work."]) for d in (1, 2, 3)]
        first = await store.list_sessions(limit=2)
        assert [s.id for s in first] == [ids[2], ids[1]]
        assert first[0].learner_turns == 1 and not first[0].has_feedback
        rest = await store.list_sessions(limit=2, before=(first[-1].started_at, first[-1].id))
        assert [s.id for s in rest] == [ids[0]]
        with pytest.raises(ValueError, match="limit"):
            await store.list_sessions(limit=0)

    run(go())


def test_get_returns_turns_in_order_and_the_feedback(store):
    async def go():
        sid = await a_talk(store, "2026-12-09T10:00:00.000Z", ["I make a cake.", "It was good."])
        record = await store.get_session(sid)
        assert record is not None
        assert [t.speaker for t in record.turns] == ["tutor", "learner", "tutor", "learner", "tutor"]
        assert record.end_reason == "stopped" and record.meta == meta()
        assert record.feedback is None
        learner = record.turns[1]
        first = Feedback(
            "2026-12-09T10:05:00.000Z",
            "ready",
            "gemini-x",
            (FeedbackItem("mistake", "I made a cake.", "I make a cake.", turn_id=learner.id),),
        )
        second = Feedback(
            "2026-12-09T10:06:00.000Z",
            "ready",
            "gemini-x",
            (FeedbackItem("vocabulary", "delicious"), FeedbackItem("phrase", "It turned out great")),
        )
        assert await store.save_feedback(sid, first)
        assert await store.save_feedback(sid, second)
        again = await store.get_session(sid)
        assert again is not None and again.feedback == second
        assert await store.get_session(999) is None
        assert not await store.save_feedback(999, first)

    run(go())


def test_feedback_with_an_unknown_kind_or_status_is_a_caller_bug(store):
    async def go():
        sid = await a_talk(store, "2026-12-09T10:00:00.000Z", ["Hello."])
        with pytest.raises(ValueError, match="kind"):
            await store.save_feedback(sid, Feedback("t", "ready", "m", (FeedbackItem("grammar", "x"),)))
        with pytest.raises(ValueError, match="status"):
            await store.save_feedback(sid, Feedback("t", "done", "m"))

    run(go())


def test_delete_takes_the_turns_and_feedback_with_it(store):
    async def go():
        sid = await a_talk(store, "2026-12-09T10:00:00.000Z", ["I make a cake."])
        keep = await a_talk(store, "2026-12-09T11:00:00.000Z", ["Hello."])
        await store.save_feedback(sid, Feedback("t", "ready", "m", (FeedbackItem("vocabulary", "cake"),)))
        assert await store.delete_session(sid)
        assert not await store.delete_session(sid)
        return keep

    keep = run(go())
    assert rows(store, "SELECT id FROM session") == [(keep,)]
    assert rows(store, f"SELECT count(*) FROM turn WHERE session_id <> {keep}") == [(0,)]
    assert rows(store, "SELECT count(*) FROM feedback") == [(0,)]
    assert rows(store, "SELECT count(*) FROM feedback_item") == [(0,)]


def test_a_session_with_no_turn_of_yours_is_removed_at_its_end(store):
    async def go():
        sid = await store.start_session(meta())
        await store.add_turn(sid, 1, "tutor", "Hi!", "2026-12-09T10:00:00.000Z")
        assert not await store.end_session(sid, "2026-12-09T10:01:00.000Z", "stopped")
        with pytest.raises(ValueError, match="end reason"):
            await store.end_session(sid, "t", "closed")

    run(go())
    assert rows(store, "SELECT count(*) FROM session") == [(0,)]


def test_recover_closes_open_sessions_as_lost_and_removes_empty_ones(store):
    async def go():
        kept = await store.start_session(meta())
        await store.add_turn(kept, 1, "tutor", "Hi!", "2026-12-09T10:00:01.000Z")
        await store.add_turn(kept, 2, "learner", "I make a cake.", "2026-12-09T10:00:05.000Z")
        empty = await store.start_session(meta("2026-12-09T11:00:00.000Z"))
        await store.add_turn(empty, 1, "tutor", "Hi!", "2026-12-09T11:00:01.000Z")
        assert await store.recover() == (1, 1)
        record = await store.get_session(kept)
        assert record is not None
        assert (record.ended_at, record.end_reason) == ("2026-12-09T10:00:05.000Z", "lost")
        assert await store.get_session(empty) is None

    run(go())


def test_the_database_refuses_an_empty_turn_and_an_interrupted_learner(store):
    async def go():
        sid = await store.start_session(meta())
        with pytest.raises(sqlite3.IntegrityError):
            await store.add_turn(sid, 1, "tutor", "", "t")
        with pytest.raises(sqlite3.IntegrityError):
            await store.add_turn(sid, 2, "learner", "Hi", "t", interrupted=True)

    run(go())


# The recorder


def downstream(frame) -> FramePushed:
    no_processor: Any = None  # the recorder reads only Sam's words' source: the audio output
    source = MagicMock(spec=BaseOutputTransport) if isinstance(frame, TTSTextFrame) else no_processor
    return FramePushed(
        source=source, destination=no_processor, frame=frame, direction=FrameDirection.DOWNSTREAM, timestamp=0
    )


def you(text: str) -> TranscriptionFrame:
    return TranscriptionFrame(text=text, user_id="", timestamp="")


def sam(text: str) -> TTSTextFrame:
    return TTSTextFrame(text=text, text_type="sentence")


def record(store: History, frames: list, reason: str = "stopped"):
    """Play frames through a SessionRecorder, finish the talk, and return the saved record (or None)."""
    clock = {"now": 1_765_274_400.0}

    def tick() -> float:
        clock["now"] += 1
        return clock["now"]

    async def go():
        recorder = history.SessionRecorder(store, clock=tick)
        await recorder.start(meta())
        sid = recorder.session_id
        for frame in frames:
            await recorder.on_push_frame(downstream(frame))
        await recorder.finish(reason)
        assert sid is not None
        return await store.get_session(sid)

    return run(go())


GREETING = [BotStartedSpeakingFrame(), sam("Hi! How is your day going?"), BotStoppedSpeakingFrame()]


def test_a_plain_talk_is_saved_in_order(store):
    saved = record(
        store,
        [
            *GREETING,
            UserStartedSpeakingFrame(),
            you("I make a cake"),
            you("yesterday."),
            UserStoppedSpeakingFrame(),
            BotStartedSpeakingFrame(),
            sam("Oh, you made a cake yesterday?"),
            sam("What kind?"),
            BotStoppedSpeakingFrame(),
        ],
    )
    assert saved is not None and saved.end_reason == "stopped"
    assert [(t.seq, t.speaker, t.text, t.interrupted) for t in saved.turns] == [
        (1, "tutor", "Hi! How is your day going?", False),
        (2, "learner", "I make a cake yesterday.", False),
        (3, "tutor", "Oh, you made a cake yesterday? What kind?", False),
    ]
    assert [t.at for t in saved.turns] == sorted(t.at for t in saved.turns)


def test_late_words_stay_on_your_turn(store):
    saved = record(
        store,
        [
            *GREETING,
            UserStartedSpeakingFrame(),
            you("I went"),
            UserStoppedSpeakingFrame(),
            BotStartedSpeakingFrame(),
            you("to the park."),  # Gemini's transcript lands after Sam has started
            sam("The park sounds nice."),
            BotStoppedSpeakingFrame(),
        ],
    )
    assert saved is not None
    assert [(t.speaker, t.text) for t in saved.turns][1:] == [
        ("learner", "I went to the park."),
        ("tutor", "The park sounds nice."),
    ]


def test_a_cut_reply_is_saved_as_interrupted_with_what_was_sent(store):
    saved = record(
        store,
        [
            *GREETING,
            UserStartedSpeakingFrame(),
            you("Tell me a story."),
            UserStoppedSpeakingFrame(),
            BotStartedSpeakingFrame(),
            sam("Once upon a time,"),
            UserStartedSpeakingFrame(),
            InterruptionFrame(),
            BotStoppedSpeakingFrame(),
            you("Sorry, wait."),
            UserStoppedSpeakingFrame(),
        ],
    )
    assert saved is not None
    assert [(t.speaker, t.text, t.interrupted) for t in saved.turns][1:] == [
        ("learner", "Tell me a story.", False),
        ("tutor", "Once upon a time,", True),
        ("learner", "Sorry, wait.", False),
    ]


def test_a_talk_where_you_say_nothing_leaves_no_session(store):
    assert record(store, [*GREETING, UserStartedSpeakingFrame(), UserStoppedSpeakingFrame()]) is None
    assert rows(store, "SELECT count(*) FROM session") == [(0,)]


def test_a_talk_gemini_ends_keeps_its_reason_and_the_open_reply(store):
    saved = record(
        store,
        [
            *GREETING,
            UserStartedSpeakingFrame(),
            you("Hello there."),
            UserStoppedSpeakingFrame(),
            BotStartedSpeakingFrame(),
            sam("Hi, so"),
        ],
        reason="internet",
    )
    assert saved is not None and saved.end_reason == "internet"
    assert [(t.speaker, t.text) for t in saved.turns][-1] == ("tutor", "Hi, so")
