"""The /health rules: classify_check, the 5 s cache, and the quota hold (spec 0004, AC-3 to AC-6)."""

import asyncio

import pytest

from tutor_bot import keychain, readiness
from tutor_bot.config import Config

CONFIG = Config(port=1, token="t")
KEY_FIX = "scripts/setup --key"
KEY = "AIza" + "k" * 35


@pytest.mark.parametrize(
    ("status", "body", "expected"),
    [
        (None, "ConnectError", (["internet"], None)),
        (200, "{}", ([], None)),
        (400, '{"error": {"details": [{"reason": "API_KEY_INVALID"}]}}', (["gemini_key_invalid"], KEY_FIX)),
        (401, "", (["gemini_key_invalid"], KEY_FIX)),
        (403, '{"error": {"status": "PERMISSION_DENIED"}}', (["gemini_key_invalid"], KEY_FIX)),
        (404, "", (["gemini_model"], None)),
        (429, "", (["gemini_quota"], None)),
        (500, "", (["gemini_down"], None)),
        (503, "", (["gemini_down"], None)),
        (400, '{"error": {"status": "INVALID_ARGUMENT"}}', (["gemini_down"], None)),
        (403, '{"error": {"status": "SOMETHING_ELSE"}}', (["gemini_down"], None)),
        (418, "", (["gemini_down"], None)),
    ],
)
def test_classify_check(status, body, expected):
    assert readiness.classify_check(status, body) == expected


def run(coro):
    return asyncio.run(coro)


class Fakes:
    """A Keychain and a Google that count their calls."""

    def __init__(self, key: keychain.KeyResult, google: tuple[int | None, str] = (200, "{}")):
        self.key, self.google = key, google
        self.key_reads = self.google_calls = 0

    async def read_key(self):
        self.key_reads += 1
        return self.key

    async def call_google(self, _model, _key):
        self.google_calls += 1
        return self.google


def health(state, fakes, now):
    return run(readiness.health(CONFIG, state, now, read_key=fakes.read_key, call_google=fakes.call_google))


def test_ready_and_cached_for_five_seconds():
    state, fakes = readiness.Readiness(), Fakes(keychain.KeyFound(KEY))
    assert health(state, fakes, 100.0)["status"] == "ready"
    assert state.key == KEY
    for t in (100.5, 102.0, 104.9):
        assert health(state, fakes, t)["status"] == "ready"
    assert (fakes.key_reads, fakes.google_calls) == (1, 1)
    health(state, fakes, 105.0)
    assert (fakes.key_reads, fakes.google_calls) == (2, 2)


def test_missing_key_recovers_by_itself():
    state, fakes = readiness.Readiness(), Fakes(keychain.KeyMissing())
    body = health(state, fakes, 0.0)
    assert body == {"status": "missing", "missing": ["gemini_key"], "fix": "scripts/setup --key"}
    assert fakes.google_calls == 0
    fakes.key = keychain.KeyFound(KEY)
    assert health(state, fakes, 4.0)["missing"] == ["gemini_key"]  # still cached
    assert health(state, fakes, 5.0)["status"] == "ready"  # well inside AC-3's 10 s


def test_keychain_failure_is_failed_with_its_text():
    state, fakes = readiness.Readiness(), Fakes(keychain.KeychainError("User interaction is not allowed."))
    assert health(state, fakes, 0.0) == {
        "status": "failed",
        "missing": ["keychain"],
        "fix": "User interaction is not allowed.",
    }
    assert state.key is None


def test_bad_key_clears_the_stored_key():
    state, fakes = readiness.Readiness(), Fakes(keychain.KeyFound(KEY))
    health(state, fakes, 0.0)
    fakes.google = (401, "")
    assert health(state, fakes, 10.0)["missing"] == ["gemini_key_invalid"]
    assert state.key is None


def test_model_check_429_holds_quota_for_60_seconds():
    state, fakes = readiness.Readiness(), Fakes(keychain.KeyFound(KEY), (429, ""))
    assert health(state, fakes, 0.0)["missing"] == ["gemini_quota"]
    fakes.google = (200, "{}")
    assert health(state, fakes, 30.0)["missing"] == ["gemini_quota"]
    assert health(state, fakes, 59.9)["missing"] == ["gemini_quota"]
    assert health(state, fakes, 60.0)["status"] == "ready"


def test_talk_ended_on_quota_holds_even_a_cached_ready():
    state, fakes = readiness.Readiness(), Fakes(keychain.KeyFound(KEY))
    assert health(state, fakes, 0.0)["status"] == "ready"
    state.hold_quota(now=1.0)
    assert health(state, fakes, 2.0) == {"status": "missing", "missing": ["gemini_quota"], "fix": None}
    assert health(state, fakes, 60.9)["missing"] == ["gemini_quota"]
    assert health(state, fakes, 61.0)["status"] == "ready"


def test_poll_during_a_check_gets_loading_first():
    async def scenario():
        state = readiness.Readiness()
        gate = asyncio.Event()

        async def slow_key():
            await gate.wait()
            return keychain.KeyFound(KEY)

        async def google(_m, _k):
            return 200, "{}"

        first = asyncio.create_task(readiness.health(CONFIG, state, 0.0, read_key=slow_key, call_google=google))
        await asyncio.sleep(0)
        during = await readiness.health(CONFIG, state, 0.1, read_key=slow_key, call_google=google)
        gate.set()
        return during, await first

    during, first = run(scenario())
    assert during == readiness.LOADING
    assert first["status"] == "ready"


@pytest.mark.parametrize(
    ("history", "expected"),
    [(None, "off"), ("failure", "failed")],
)
def test_health_reports_history(monkeypatch, history, expected):
    """/health carries `history` beside the readiness fields (spec 0006, AC-7, AC-8)."""
    from fastapi.testclient import TestClient

    from tutor_bot import server
    from tutor_bot.history import HistoryFailure
    from tutor_bot.scenarios import scenario_choices

    async def ready(_config, _state):
        return readiness.READY

    monkeypatch.setattr(readiness, "health", ready)
    app = server.create_app(Config(port=7999, token="tok"), None, HistoryFailure("x") if history else None)
    with TestClient(app, base_url="http://127.0.0.1:7999") as client:
        body = client.get("/health", headers={"authorization": "Bearer tok"}).json()
    assert body == {**readiness.READY, "history": expected, "scenarios": scenario_choices()}


def test_forget_checks_again_at_once():
    """A key saved from the window is checked on the next poll, not after the 5 s cache (spec 0008)."""
    state, fakes = readiness.Readiness(), Fakes(keychain.KeyFound(KEY), (401, ""))
    assert health(state, fakes, 0.0)["missing"] == ["gemini_key_invalid"]
    fakes.google = (200, "{}")
    assert health(state, fakes, 1.0)["missing"] == ["gemini_key_invalid"]  # cached
    state.forget()
    assert health(state, fakes, 1.0)["status"] == "ready"
    assert fakes.google_calls == 2


def test_a_check_running_when_the_key_changes_is_not_cached():
    """The old key's verdict must not answer for the new one (spec 0008)."""
    state, fakes = readiness.Readiness(), Fakes(keychain.KeyFound(KEY))

    async def saved_mid_check(_model, _key):
        state.forget()
        return 401, ""

    body = run(readiness.health(CONFIG, state, 0.0, read_key=fakes.read_key, call_google=saved_mid_check))
    assert body == readiness.LOADING
    assert state.result is None and state.key is None
    assert health(state, fakes, 0.5)["status"] == "ready"


def test_recheck_needs_the_token_and_forgets_the_cache(monkeypatch):
    """POST /api/recheck drops the cached answer, behind the spawn token (spec 0008)."""
    from fastapi.testclient import TestClient

    from tutor_bot import server

    forgotten = []
    monkeypatch.setattr(readiness.Readiness, "forget", lambda self: forgotten.append(True))
    app = server.create_app(Config(port=7999, token="tok"))
    with TestClient(app, base_url="http://127.0.0.1:7999") as client:
        assert client.post("/api/recheck").status_code == 401
        assert not forgotten
        r = client.post("/api/recheck", headers={"authorization": "Bearer tok"})
    assert (r.status_code, r.json(), forgotten) == (200, {"status": "ok"}, [True])
