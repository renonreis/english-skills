"""The end of session review: what is sent, what is believed, and what is kept (spec 0011, AC-2 to AC-7, AC-12)."""

import asyncio
import json

import pytest
from fastapi.testclient import TestClient
from loguru import logger
from pipecat.frames.frames import TranscriptionFrame, UserStartedSpeakingFrame
from pipecat.observers.base_observer import FramePushed
from pipecat.processors.frame_processor import FrameDirection

from tutor_bot import config, history, review, server
from tutor_bot.config import Config
from tutor_bot.history import History, SessionMeta
from tutor_bot.turns import LEARNER, TUTOR, Turn, TurnFeed

FIRST = "Yesterday I go to the park with my friends and we play football, it's very good."
SECOND = "I am very interesting in music. My sister have three kids and she don't like it."


def run(coro):
    return asyncio.run(coro)


def turn(seq: int, speaker: str, text: str) -> Turn:
    return Turn(seq, speaker, text, False, False)


TALK = (
    turn(1, TUTOR, "Hi! How was your day?"),
    turn(2, LEARNER, FIRST),
    turn(3, TUTOR, "Oh, you went to the park? I have a big dog."),
    turn(4, LEARNER, SECOND),
)


def item(kind: str, quote: str, better: str, note: str = "Why.") -> dict:
    return {"kind": kind, "quote": quote, "better": better, "note": note}


def answer(items: list, thought: str | None = None) -> str:
    parts = [{"text": thought, "thought": True}] if thought else []
    parts.append({"text": json.dumps({"items": items})})
    return json.dumps({"candidates": [{"content": {"parts": parts}, "finishReason": "STOP"}]})


GOOD = [item("mistake", "I go to the park", "I went to the park")]


class FakeGoogle:
    """Answers each request with the next of `answers`, keeping what was sent."""

    def __init__(self, *answers: tuple[int | None, str]):
        self.answers = list(answers)
        self.requests: list[tuple[str, str, dict]] = []

    async def __call__(self, model: str, key: str, body: dict) -> tuple[int | None, str]:
        self.requests.append((model, key, body))
        return self.answers.pop(0)


def finished(reviews: review.Reviews, turns=TALK, talk_id="t1", session_id=None):
    async def go():
        reviews.open(talk_id)
        reviews.finish(talk_id, "key", turns, session_id)
        await reviews.wait()
        body = reviews.get(talk_id)
        assert body is not None
        return body

    return run(go())


# What is judged and sent


def test_words_ignore_case_and_punctuation_and_keep_apostrophes():
    assert review.words("Well, I DON’T know... 2 dogs!") == ["well", "i", "don't", "know", "2", "dogs"]


def test_only_your_words_are_counted():
    assert review.learner_word_count((turn(1, TUTOR, "one two three"), turn(2, LEARNER, "four five"))) == 2


def test_the_request_carries_the_transcript_and_asks_for_json():
    body = review.request_body(TALK)
    text = body["contents"][0]["parts"][0]["text"]
    assert text.splitlines()[0] == "SAM: Hi! How was your day?"
    assert text.splitlines()[1] == f"LEARNER: {FIRST}"
    assert body["generationConfig"]["responseMimeType"] == "application/json"
    assert body["generationConfig"]["thinkingConfig"] == {"thinkingLevel": "LOW"}
    assert "Never invent" in body["systemInstruction"]["parts"][0]["text"]


# What is believed


def test_a_quote_is_shown_as_the_transcript_holds_it():
    assert review.find_quote("  i go to the PARK. ", TALK) == ("I go to the park", 2)
    assert review.find_quote("she don’t like it", TALK) == ("she don't like it", 4)


@pytest.mark.parametrize(
    "quote",
    [
        "I went to the park",  # corrected by the model: not what you said
        "I have a big dog",  # Sam said it, not you
        "we play football, it's very good. I am",  # across two turns
        "go to the par",  # part of a word
        "...",
    ],
)
def test_a_quote_you_did_not_say_is_not_found(quote):
    assert review.find_quote(quote, TALK) is None


def test_items_that_do_not_hold_up_are_dropped():
    raw = [
        item("mistake", "I went to the beach", "I went to the beach"),  # invented quote
        item("mistake", "very interesting in music", "Very interesting, in music!"),  # same words
        item("opinion", "I go to the park", "I went to the park"),  # unknown kind
        item("mistake", "I go to the park", ""),  # no better version
        {"kind": "mistake", "quote": 3, "better": "x"},
        "nonsense",
        item("mistake", "My sister have three kids", " My sister has three kids ", "  "),
        item("mistake", "my sister have three kids", "My sister has three kids"),  # a repeat
    ]
    assert review.checked_items(raw, TALK) == (
        review.Item("mistake", "My sister have three kids", "My sister has three kids", None, 4),
    )


def test_items_are_grouped_by_kind_and_capped():
    spoken = FIRST.split()
    raw = [item("vocabulary", "very good", "great")]
    raw += [item("mistake", " ".join(spoken[i : i + 2]), f"better {i}") for i in range(9)]
    items = review.checked_items(raw, TALK)
    assert [i.kind for i in items] == ["mistake"] * 5 + ["vocabulary"]


@pytest.mark.parametrize(
    "body",
    [
        "not json",
        "{}",
        json.dumps({"candidates": []}),
        json.dumps({"promptFeedback": {"blockReason": "SAFETY"}}),
        json.dumps({"candidates": [{"content": {"parts": [{"text": '{"items": "no"}'}]}}]}),
        json.dumps({"candidates": [{"content": {"parts": [{"text": '{"items": ['}]}, "finishReason": "MAX_TOKENS"}]}),
    ],
)
def test_an_answer_that_cannot_be_read_is_none(body):
    assert review.answer_items(body) is None


def test_thought_parts_are_not_part_of_the_answer():
    assert review.answer_items(answer(GOOD, thought="hmm")) == GOOD


@pytest.mark.parametrize(
    ("status", "body", "reason"),
    [
        (None, review.TIMED_OUT, "timeout"),
        (None, "ConnectError", "internet"),
        (429, "quota", "gemini_quota"),
        (400, "API_KEY_INVALID", "gemini_key_invalid"),
        (403, "PERMISSION_DENIED", "gemini_key_invalid"),
        (404, "no model", "gemini_model"),
        (503, "overloaded", "gemini_error"),
        (400, "bad request", "gemini_error"),
        (200, "not json", "gemini_error"),
    ],
)
def test_failure_reasons(status, body, reason):
    assert review.failure_reason(status, body) == reason


# The life of a review


def test_a_talk_is_working_until_it_ends_then_ready():
    google = FakeGoogle((200, answer(GOOD)))
    reviews = review.Reviews("gemini-x", ask=google)

    async def go():
        reviews.open("t1")
        live = reviews.get("t1")
        reviews.finish("t1", "key", TALK, None)
        ended = reviews.get("t1")
        await reviews.wait()
        return live, ended, reviews.get("t1")

    live, ended, done = run(go())
    assert live == ended == {"status": "working", "reason": None, "items": []}
    assert done == {
        "status": "ready",
        "reason": None,
        "items": [{"kind": "mistake", "quote": "I go to the park", "better": "I went to the park", "note": "Why."}],
    }
    assert google.requests[0][:2] == ("gemini-x", "key")


def test_a_short_talk_says_so_and_costs_no_request():
    google = FakeGoogle()
    done = finished(review.Reviews("gemini-x", ask=google), turns=(turn(1, LEARNER, "Hi, I am fine."),))
    assert done == {"status": "too_short", "reason": None, "items": []}
    assert google.requests == []


def test_thirty_words_is_enough_and_twenty_nine_is_not():
    def said(n: int):
        google = FakeGoogle((200, answer([])))
        return finished(review.Reviews("m", ask=google), turns=(turn(1, LEARNER, " ".join(["word"] * n)),))

    assert said(29)["status"] == "too_short"
    assert said(30) == {"status": "ready", "reason": None, "items": []}


def test_a_failure_can_be_tried_again():
    google = FakeGoogle((429, "quota"), (200, answer(GOOD)))
    reviews = review.Reviews("m", ask=google)
    assert finished(reviews) == {"status": "failed", "reason": "gemini_quota", "items": []}

    async def again():
        first = reviews.retry("t1")
        second = reviews.retry("t1")  # already working: no second request
        await reviews.wait()
        done = reviews.get("t1")
        assert done is not None
        return first, second, done

    first, second, done = run(again())
    assert first == second == {"status": "working", "reason": None, "items": []}
    assert done["status"] == "ready"
    assert len(google.requests) == 2


def test_a_bug_while_writing_is_a_failure_not_a_hang():
    async def broken(_model, _key, _body):
        raise RuntimeError(FIRST)

    lines: list[str] = []
    sink = logger.add(lines.append, format="{message}")
    try:
        done = finished(review.Reviews("m", ask=broken))
    finally:
        logger.remove(sink)
    assert done == {"status": "failed", "reason": "gemini_error", "items": []}
    assert any("RuntimeError" in line for line in lines)
    assert not any("football" in line for line in lines)


def test_unknown_talks_and_old_ones_are_forgotten():
    reviews = review.Reviews("m", ask=FakeGoogle())
    assert reviews.get("nope") is None
    assert reviews.retry("nope") is None
    reviews.finish("nope", "key", TALK, None)
    assert reviews.get("nope") is None
    for n in range(review.KEPT_TALKS + 1):
        reviews.open(f"t{n}")
    assert reviews.get("t0") is None
    assert reviews.get("t1") is not None


def test_no_words_reach_the_log():
    lines: list[str] = []
    sink = logger.add(lines.append, format="{message}")
    try:
        finished(review.Reviews("m", ask=FakeGoogle((200, answer(GOOD)))))
        finished(review.Reviews("m", ask=FakeGoogle((200, FIRST))))
    finally:
        logger.remove(sink)
    text = "".join(lines)
    assert "Review: ready, 1 items (0 dropped)" in text
    assert "Review: failed (gemini_error), HTTP 200" in text
    assert "football" not in text and "park" not in text


# Saving with the talk


@pytest.fixture
def store(tmp_path):
    opened = history.open_history(tmp_path / "es" / "history.sqlite3")
    assert isinstance(opened, History)
    yield opened
    opened.close()


async def saved_talk(store: History) -> int:
    meta = SessionMeta("2026-12-12T10:00:00.000Z", "free_talk", "Free talk", "gemini-4-live", "Kore", "persona_v5")
    session_id = await store.start_session(meta)
    for t in TALK:
        await store.add_turn(session_id, t.seq, t.speaker, t.text, meta.started_at)
    await store.end_session(session_id, "2026-12-12T10:05:00.000Z", "stopped")
    return session_id


def test_a_review_is_saved_with_the_turn_each_item_quotes(store):
    async def go():
        session_id = await saved_talk(store)
        reviews = review.Reviews("gemini-x", store, ask=FakeGoogle((500, "boom"), (200, answer(GOOD))))
        reviews.open("t1")
        reviews.finish("t1", "key", TALK, session_id)
        await reviews.wait()
        failed = await store.get_session(session_id)
        reviews.retry("t1")
        await reviews.wait()
        return failed, await store.get_session(session_id)

    failed, record = run(go())
    assert failed is not None and failed.feedback is not None and failed.feedback.status == "failed"
    assert record is not None and record.feedback is not None
    assert (record.feedback.status, record.feedback.model) == ("ready", "gemini-x")
    (saved,) = record.feedback.items
    assert (saved.kind, saved.quote, saved.better, saved.note) == (
        "mistake",
        "I go to the park",
        "I went to the park",
        "Why.",
    )
    assert saved.turn_id == next(t.id for t in record.turns if t.seq == 2)


def test_a_short_talk_is_saved_as_too_short(store):
    async def go():
        session_id = await saved_talk(store)
        reviews = review.Reviews("m", store, ask=FakeGoogle())
        reviews.open("t1")
        reviews.finish("t1", "key", (turn(2, LEARNER, "Hi."),), session_id)
        await reviews.wait()
        return await store.get_session(session_id)

    record = run(go())
    assert record is not None and record.feedback is not None
    assert (record.feedback.status, record.feedback.items) == ("too_short", ())


def test_a_silent_talk_saves_nothing_even_if_its_id_is_reused(store):
    async def go():
        session_id = await saved_talk(store)
        reviews = review.Reviews("m", store, ask=FakeGoogle())
        reviews.open("t1")
        reviews.finish("t1", "key", (turn(1, TUTOR, "Hi!"),), session_id)
        await reviews.wait()
        return await store.get_session(session_id)

    record = run(go())
    assert record is not None and record.feedback is None


# The turns, the routes, and the config


def test_the_feed_keeps_the_turns_it_sent():
    async def notify(_data):
        pass

    feed = TurnFeed(notify)

    async def go():
        for frame in (UserStartedSpeakingFrame(), TranscriptionFrame("Hello there", "u", "now")):
            pushed = FramePushed(
                source=None,  # pyright: ignore[reportArgumentType]
                destination=None,  # pyright: ignore[reportArgumentType]
                frame=frame,
                direction=FrameDirection.DOWNSTREAM,
                timestamp=0,
            )
            await feed.on_push_frame(pushed)

    run(go())
    assert [(t.seq, t.speaker, t.text) for t in feed.turns()] == [(1, LEARNER, "Hello there")]


def test_the_routes_answer_behind_the_guard():
    reviews = review.Reviews("m", ask=FakeGoogle())
    reviews.open("t1")
    app = server.create_app(Config(port=7999, token="tok"), reviews=reviews)
    client = TestClient(app, base_url="http://127.0.0.1:7999")
    auth = {"Authorization": "Bearer tok"}
    assert client.get("/api/review/t1").status_code == 401
    assert client.post("/api/review/t1").status_code == 401
    assert client.get("/api/review/t1", headers=auth).json() == {"status": "working", "reason": None, "items": []}
    assert client.post("/api/review/t1", headers=auth).json()["status"] == "working"
    assert client.get("/api/review/other", headers=auth).status_code == 404
    assert client.post("/api/review/other", headers=auth).status_code == 404


def test_the_review_model_comes_from_the_environment(monkeypatch):
    monkeypatch.setenv("BOT_TOKEN", "tok")
    monkeypatch.delenv("GEMINI_REVIEW_MODEL", raising=False)
    assert config.load().review_model == "gemini-4-hydrogen"
    monkeypatch.setenv("GEMINI_REVIEW_MODEL", "gemini-3.5-flash-lite")
    assert config.load().review_model == "gemini-3.5-flash-lite"
    monkeypatch.setenv("GEMINI_REVIEW_MODEL", "gpt")
    with pytest.raises(SystemExit, match="GEMINI_REVIEW_MODEL must start with gemini-"):
        config.load()
