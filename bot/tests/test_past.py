"""Past talks (spec 0012): the list, one talk, delete, and writing a saved talk's review."""

import asyncio
import json

import pytest
from fastapi.testclient import TestClient

from tutor_bot import past, readiness, review, server
from tutor_bot.config import Config
from tutor_bot.history import Feedback, History, HistoryFailure, SessionMeta, SessionSummary, open_history

AUTH = {"Authorization": "Bearer tok"}
LONG = "Yesterday I make a cake for my friend and she love it because it was very good and very big, we eat all of it in the garden with coffee and talk about our weekend plans."  # noqa: E501


def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def store(tmp_path):
    opened = open_history(tmp_path / "history.sqlite3")
    assert isinstance(opened, History)
    yield opened
    opened.close()


async def a_talk(store: History, day: int, words: str, end: bool = True) -> int:
    at = f"2026-12-{day:02d}T10:00:00.000Z"
    sid = await store.start_session(SessionMeta(at, "cafe_order", "Ordering at a café", "m", "Kore", "persona_v5"))
    await store.add_turn(sid, 1, "tutor", "What can I get you?", at)
    await store.add_turn(sid, 2, "learner", words, at)
    if end:
        await store.end_session(sid, f"2026-12-{day:02d}T10:06:00.000Z", "stopped")
    return sid


class Google:
    """Answers every review request with one mistake, and counts the requests."""

    def __init__(self):
        self.asked = 0

    async def __call__(self, model, key, body):
        self.asked += 1
        items = [{"kind": "mistake", "quote": "I make a cake", "better": "I made a cake", "note": "Past."}]
        text = json.dumps({"items": items})
        return 200, json.dumps({"candidates": [{"content": {"parts": [{"text": text}]}}]})


def client_for(history, reviews=None) -> TestClient:
    app = server.create_app(Config(port=7999, token="tok"), history=history, reviews=reviews)
    return TestClient(app, base_url="http://127.0.0.1:7999")


@pytest.fixture
def ready(monkeypatch):
    """A bot whose Gemini check passes, so it has a key to ask with."""

    async def health(config, state):
        state.key = "k"
        return {"status": "ready", "missing": [], "fix": None}

    monkeypatch.setattr(readiness, "health", health)


def test_a_page_says_when_there_are_more():
    rows = [SessionSummary(i, f"d{i}", f"e{i}", "Free talk", 1, False) for i in (3, 2, 1)]
    body = past.page_body(rows, 2)
    assert [s["id"] for s in body["sessions"]] == [3, 2] and body["more"]
    assert past.page_body(rows, 3)["more"] is False
    assert past.stored_review(None) is None
    assert past.stored_review(Feedback("now", "failed", "m")) == {"status": "failed", "reason": None, "items": []}


def test_the_list_skips_open_talks_and_pages(store, monkeypatch):
    monkeypatch.setattr(past, "PAGE_SIZE", 2)
    ids = [run(a_talk(store, day, "I go to work.")) for day in (1, 2, 3)]
    run(a_talk(store, 4, "I am still talking.", end=False))
    client = client_for(store)
    first = client.get("/api/sessions", headers=AUTH).json()
    assert [s["id"] for s in first["sessions"]] == [ids[2], ids[1]] and first["more"]
    last = first["sessions"][-1]
    rest = client.get(f"/api/sessions?before_at={last['started_at']}&before_id={last['id']}", headers=AUTH).json()
    assert [s["id"] for s in rest["sessions"]] == [ids[0]] and not rest["more"]


def test_one_talk_has_its_turns_and_no_review(store):
    sid = run(a_talk(store, 1, "I go to work."))
    body = client_for(store).get(f"/api/sessions/{sid}", headers=AUTH).json()
    assert body["scenario_name"] == "Ordering at a café" and body["review"] is None
    assert [(t["speaker"], t["text"]) for t in body["turns"]] == [
        ("tutor", "What can I get you?"),
        ("learner", "I go to work."),
    ]


def test_an_unknown_or_open_talk_is_not_found(store):
    open_talk = run(a_talk(store, 1, "I go to work.", end=False))
    client = client_for(store)
    for sid in (open_talk, 999):
        assert client.get(f"/api/sessions/{sid}", headers=AUTH).status_code == 404
        assert client.delete(f"/api/sessions/{sid}", headers=AUTH).status_code == 404
    assert run(store.get_session(open_talk)) is not None


def test_delete_removes_the_talk(store):
    sid = run(a_talk(store, 1, "I go to work."))
    client = client_for(store)
    assert client.delete(f"/api/sessions/{sid}", headers=AUTH).status_code == 204
    assert run(store.get_session(sid)) is None
    assert client.get("/api/sessions", headers=AUTH).json() == {"sessions": [], "more": False}


def test_a_saved_talk_gets_a_review_that_is_stored(store, ready):
    sid = run(a_talk(store, 1, LONG))
    google = Google()
    reviews = review.Reviews("m", store, ask=google)
    with client_for(store, reviews) as client:
        asked = client.post(f"/api/sessions/{sid}/review", headers=AUTH)
        assert asked.status_code == 202 and asked.json()["status"] in ("working", "ready")
        for _ in range(50):
            body = client.get(f"/api/sessions/{sid}", headers=AUTH).json()
            if body["review"]["status"] != "working":
                break
    assert body["review"]["status"] == "ready"
    assert body["review"]["items"][0]["better"] == "I made a cake"
    record = run(store.get_session(sid))
    assert record.feedback is not None and record.feedback.status == "ready"
    assert google.asked == 1


def test_a_short_talk_is_judged_without_a_key(store):
    sid = run(a_talk(store, 1, "I go to work."))
    google = Google()
    with client_for(store, review.Reviews("m", store, ask=google)) as client:
        asked = client.post(f"/api/sessions/{sid}/review", headers=AUTH)
        assert asked.status_code == 202 and asked.json()["status"] == "too_short"
    assert google.asked == 0


def test_no_review_is_asked_without_a_key(store, monkeypatch):
    async def health(config, state):
        return {"status": "missing", "missing": ["internet"], "fix": None}

    monkeypatch.setattr(readiness, "health", health)
    sid = run(a_talk(store, 1, LONG))
    answer = client_for(store).post(f"/api/sessions/{sid}/review", headers=AUTH)
    assert answer.status_code == 503 and answer.json()["detail"] == "internet"


def test_a_deleted_talks_review_cannot_reach_the_next_talk_with_its_id(store):
    async def go():
        gate = asyncio.Event()

        async def slow(model, key, body):
            await gate.wait()
            return await Google()(model, key, body)

        reviews = review.Reviews("m", store, ask=slow)
        sid = await a_talk(store, 1, LONG)
        record = await store.get_session(sid)
        assert record is not None
        reviews.write_saved(sid, "k", past.saved_turns(record))
        # Asked twice while it is being written: still one request.
        assert reviews.write_saved(sid, "k", past.saved_turns(record)).status == "working"
        reviews.forget(sid)
        await store.delete_session(sid)
        again = await a_talk(store, 2, "I go to work.")
        assert again == sid  # SQLite hands the freed id out again
        gate.set()
        await asyncio.sleep(0.05)
        assert reviews.for_session(again) is None
        newer = await store.get_session(again)
        assert newer is not None and newer.feedback is None

    run(go())


@pytest.mark.parametrize(("history", "detail"), [(None, "history_off"), (HistoryFailure("x"), "history_failed")])
def test_without_history_the_routes_say_why(history, detail):
    client = client_for(history)
    for method, path in (("get", "/api/sessions"), ("get", "/api/sessions/1"), ("delete", "/api/sessions/1")):
        answer = getattr(client, method)(path, headers=AUTH)
        assert answer.status_code == 503 and answer.json()["detail"] == detail


def test_the_routes_sit_behind_the_guard(store):
    client = client_for(store)
    assert client.get("/api/sessions").status_code == 401
    assert client.get("/api/sessions/1").status_code == 401
    assert client.delete("/api/sessions/1").status_code == 401
    assert client.post("/api/sessions/1/review").status_code == 401
    preflight = client.options(
        "/api/sessions/1",
        headers={"Origin": "tauri://localhost", "Access-Control-Request-Method": "DELETE"},
    )
    assert preflight.status_code == 200
