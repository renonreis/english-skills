"""The voice pick: the choice and list rules, the saved file, and the three routes (spec 0009)."""

import asyncio
import json
from dataclasses import asdict

import pytest
from fastapi.testclient import TestClient
from loguru import logger

from tutor_bot import readiness, voices
from tutor_bot.config import Config
from tutor_bot.persona import PERSONA_V5, in_accent, persona_prompt
from tutor_bot.server import create_app
from tutor_bot.voices import VoiceCatalog, VoiceChoice, VoiceSettings

BRITISH = VoiceChoice("en-gb-tutor-1", "en-GB", "Tutor 1")


def entry(voice_id: str, language: str = "en-US", name: str | None = None, context: str = "Enterprise Agent") -> dict:
    """One entry as Google's list sends it."""
    return {
        "id": voice_id,
        "type": "prebuilt",
        "display_name": name or voice_id,
        "language_code": language,
        "accent": "General American",
        "gender": "female",
        "pitch": "low",
        "context": context,
        "description": "A voice.",
    }


class Google:
    """A stubbed voice list: one page per call, by locale, then by page token."""

    def __init__(self, pages: dict[str, list[dict]] | None = None, status: int | None = 200, body: str = ""):
        self.pages = pages if pages is not None else {"en-US": [entry("kore", name="Kore")]}
        self.status = status
        self.body = body
        self.calls: list[tuple[str, str, str | None]] = []

    async def __call__(self, key: str, language: str, page_token: str | None) -> tuple[int | None, str]:
        self.calls.append((key, language, page_token))
        if self.status != 200:
            return self.status, self.body
        listed = self.pages.get(language, [])
        return 200, self.body or json.dumps({"voices": listed})


# The choice


@pytest.mark.parametrize(
    ("voice", "language"),
    [
        ("Kore", "en-US"),
        ("en-us-tutor-1", "en-US"),
        ("en-gb-tutor-1", "en-GB"),
        ("EN-AU-advisor-3", "en-AU"),
        ("en-in-tutor-1", "en-IN"),
        ("en-ca-tutor-1", "en-US"),
        ("engb", "en-US"),
    ],
)
def test_language_for(voice, language):
    assert voices.language_for(voice) == language


def test_choice_order():
    assert voices.resolve_choice(BRITISH, "Kore") == BRITISH
    assert voices.resolve_choice(None, "Kore") == VoiceChoice("Kore", "en-US", "Kore")
    assert voices.resolve_choice(None, "puck") == VoiceChoice("puck", "en-US", "Puck")
    assert voices.resolve_choice(None, "en-gb-tutor-1") == VoiceChoice("en-gb-tutor-1", "en-GB", "en-gb-tutor-1")


def test_parse_choice_reads_a_saved_pick():
    assert voices.parse_choice(json.dumps(asdict(BRITISH))) == BRITISH


@pytest.mark.parametrize(
    "text",
    [
        "{",
        "[]",
        "null",
        "{}",
        '{"voice": "kore", "language": "en-US"}',
        '{"voice": "ko re", "language": "en-US", "name": "Kore"}',
        '{"voice": "kore", "language": "en-ZZ", "name": "Kore"}',
        '{"voice": "kore", "language": ["en-US"], "name": "Kore"}',
        '{"voice": "kore", "language": "en-US", "name": ""}',
        '{"voice": "kore", "language": "en-US", "name": "' + "n" * 81 + '"}',
        '{"voice": 1, "language": "en-US", "name": "Kore"}',
    ],
)
def test_parse_choice_rejects(text):
    assert voices.parse_choice(text) is None


# The file


@pytest.fixture
def warnings():
    lines: list[str] = []
    sink = logger.add(lambda message: lines.append(str(message)), level="WARNING")
    yield lines
    logger.remove(sink)


def test_save_and_read_back(tmp_path):
    settings = VoiceSettings(tmp_path / "new" / "voice.json", "Kore")
    assert settings.current() == VoiceChoice("Kore", "en-US", "Kore")
    assert settings.save(BRITISH)
    assert settings.current() == BRITISH
    assert [p.name for p in (tmp_path / "new").iterdir()] == ["voice.json"]  # no temporary file left


def test_a_save_that_cannot_be_written_keeps_the_old_file(tmp_path):
    blocked = tmp_path / "voice.json"
    blocked.mkdir()
    assert not VoiceSettings(blocked, "Kore").save(BRITISH)
    assert [p.name for p in tmp_path.iterdir()] == ["voice.json"]


def test_a_missing_file_is_silent_and_a_bad_one_warns_once(tmp_path, warnings):
    path = tmp_path / "voice.json"
    settings = VoiceSettings(path, "Kore")
    settings.current()
    assert warnings == []
    path.write_text("{")
    assert settings.current().voice == "Kore"
    assert settings.current().voice == "Kore"
    assert len(warnings) == 1 and "voice.json is not a valid voice choice" in warnings[0]


def test_an_unreadable_file_gives_the_default(tmp_path, warnings):
    path = tmp_path / "voice.json"
    path.write_bytes(b"\xff\xfe\x00")
    assert VoiceSettings(path, "Kore").current().voice == "Kore"
    assert len(warnings) == 1 and "cannot be read" in warnings[0]


# The prompt


def test_american_prompt_is_the_persona_byte_for_byte():
    assert persona_prompt(None, "en-US") == PERSONA_V5
    assert "an American who lives in Chicago" in PERSONA_V5


@pytest.mark.parametrize(
    ("language", "words"),
    [
        ("en-GB", "a British person who lives in London"),
        ("en-AU", "an Australian who lives in Sydney"),
        ("en-IN", "an Indian who lives in Bengaluru"),
    ],
)
def test_persona_follows_the_accent(language, words):
    assert persona_prompt(None, language) == PERSONA_V5.replace("an American who lives in Chicago", words)
    composed = "Scene: a cafe. You are an American who lives in Chicago. Order something."
    assert in_accent(composed, language) == f"Scene: a cafe. You are {words}. Order something."


# The list


def test_parse_voices_orders_studio_then_conversation_then_the_rest():
    listed = [
        entry("en-gb-tutor-10", "en-GB", "Tutor 10"),
        entry("en-gb-chat-1", "en-GB", "Zed", context="Conversational / Edu"),
        entry("zephyr", name="Zephyr"),
        entry("en-gb-tutor-2", "en-GB", "Tutor 2"),
        entry("kore", name="Kore", context="Conversational / Edu"),
        entry("en-au-chat-1", "en-AU", "Abe", context="Conversational / Edu"),
    ]
    found = voices.parse_voices({"voices": listed})
    assert [v.name for v in found] == ["Kore", "Zephyr", "Abe", "Zed", "Tutor 2", "Tutor 10"]
    assert found[0] == voices.Voice("kore", "Kore", "en-US", "General American", "female", "low", "A voice.")


def test_parse_voices_skips_what_it_cannot_offer():
    listed = [
        entry("kore"),
        entry("bad id"),
        entry("en-ca-tutor-1", "en-CA"),
        {"language_code": "en-US"},
        "not an entry",
        {"id": "puck", "language_code": "en-US", "gender": None},
    ]
    found = voices.parse_voices({"voices": listed})
    assert [v.id for v in found] == ["kore", "puck"]
    assert (found[1].name, found[1].gender, found[1].description) == ("puck", "", "")


@pytest.mark.parametrize("payload", [None, [], {}, {"voices": "no"}])
def test_parse_voices_of_nothing(payload):
    assert voices.parse_voices(payload) == []


def test_find_voice_ignores_case():
    found = voices.parse_voices({"voices": [entry("kore", name="Kore")]})
    assert voices.find_voice(found, "Kore") == found[0]
    assert voices.find_voice(found, "puck") is None


def test_fetch_asks_every_accent_and_follows_pages():
    calls: list[tuple[str, str | None]] = []

    async def fetch(key, language, token):
        calls.append((language, token))
        first = language == "en-US" and token is None
        body = {"voices": [entry("puck" if token else "kore")] if language == "en-US" else []}
        return 200, json.dumps({**body, "next_page_token": "more"} if first else body)

    found = asyncio.run(voices.fetch_voices("k", fetch))
    assert not isinstance(found, str) and [v.id for v in found] == ["kore", "puck"]
    assert calls == [("en-US", None), ("en-US", "more"), ("en-GB", None), ("en-AU", None), ("en-IN", None)]


def test_fetch_stops_after_five_pages_of_one_accent():
    calls: list[str] = []

    async def fetch(key, language, token):
        calls.append(language)
        return 200, json.dumps({"voices": [entry("kore")], "next_page_token": "again"})

    asyncio.run(voices.fetch_voices("k", fetch))
    assert calls.count("en-US") == voices.PAGE_LIMIT


@pytest.mark.parametrize(
    ("status", "body", "code"),
    [
        (None, "ConnectError", "internet"),
        (400, "API_KEY_INVALID", "gemini_key_invalid"),
        (401, "", "gemini_key_invalid"),
        (404, "", "gemini_down"),
        (429, "", "gemini_quota"),
        (500, "", "gemini_down"),
        (200, "not json", "gemini_down"),
        (200, "[]", "gemini_down"),
        (200, '{"voices": []}', "gemini_down"),
    ],
)
def test_fetch_failures_are_health_codes(status, body, code):
    google = Google(status=status, body=body)
    assert asyncio.run(voices.fetch_voices("k", google)) == code


def test_only_a_good_list_is_kept_and_one_call_runs_at_a_time():
    google = Google(status=None)
    catalog = VoiceCatalog(fetch=google)

    async def go():
        assert await catalog.load("k") == "internet"
        google.status = 200
        both = await asyncio.gather(catalog.load("k"), catalog.load("k"))
        assert both[0] == both[1] and not isinstance(both[0], str)

    asyncio.run(go())
    assert len(google.calls) == 1 + len(voices.ACCENTS)


# The routes


@pytest.fixture
def google():
    pages = {
        "en-US": [entry("kore", name="Kore")],
        "en-GB": [entry("en-gb-tutor-1", "en-GB", "Tutor 1")],
    }
    return Google(pages)


@pytest.fixture
def client(tmp_path, google, monkeypatch):
    async def ready(config, state, now=None):
        state.key = "k"
        return readiness.READY

    monkeypatch.setattr(readiness, "health", ready)
    config = Config(port=1, token="t", voice_path=tmp_path / "voice.json")
    app = create_app(config, catalog=VoiceCatalog(fetch=google))
    headers = {"authorization": "Bearer t"}
    return TestClient(app, base_url="http://127.0.0.1:1", headers=headers)


def test_the_routes_need_the_token(client):
    for method, path in (("GET", "/api/voice"), ("GET", "/api/voices"), ("PUT", "/api/voice")):
        assert client.request(method, path, headers={"authorization": "Bearer no"}).status_code == 401


def test_list_then_pick_saves_the_listed_name_and_language(client, google, tmp_path):
    assert client.get("/api/voice").json() == {"voice": "Kore", "language": "en-US", "name": "Kore"}
    listed = client.get("/api/voices").json()
    assert listed["missing"] is None
    assert [v["id"] for v in listed["voices"]] == ["kore", "en-gb-tutor-1"]
    assert set(listed["voices"][0]) == {"id", "name", "language", "accent", "gender", "pitch", "description"}

    saved = client.put("/api/voice", json={"voice": "EN-GB-Tutor-1", "language": "en-AU", "name": "Mine"})
    assert saved.json() == asdict(BRITISH)
    assert json.loads((tmp_path / "voice.json").read_text()) == asdict(BRITISH)
    assert client.get("/api/voice").json() == asdict(BRITISH)
    assert len(google.calls) == len(voices.ACCENTS)  # the list is kept


def test_a_voice_that_is_not_listed_or_a_bad_body_saves_nothing(client, tmp_path):
    assert client.put("/api/voice", json={"voice": "nosuchvoice"}).status_code == 404
    assert client.put("/api/voice", json={}).status_code == 422
    assert not (tmp_path / "voice.json").exists()


def test_no_list_says_why(client, google, tmp_path):
    google.status = None
    assert client.get("/api/voices").json() == {"voices": [], "missing": "internet"}
    answer = client.put("/api/voice", json={"voice": "kore"})
    assert (answer.status_code, answer.json()["detail"]) == (503, {"missing": "internet"})
    assert not (tmp_path / "voice.json").exists()


def test_not_ready_gives_the_health_code_without_asking_google(client, google, monkeypatch):
    async def missing(config, state, now=None):
        state.key = None
        return readiness.health_body(["gemini_key_invalid"], readiness.KEY_FIX)

    monkeypatch.setattr(readiness, "health", missing)
    assert client.get("/api/voices").json() == {"voices": [], "missing": "gemini_key_invalid"}
    assert google.calls == []


def test_a_file_that_cannot_be_written_is_a_500(client, tmp_path):
    (tmp_path / "voice.json").mkdir()
    assert client.put("/api/voice", json={"voice": "kore"}).status_code == 500


def test_the_window_may_preflight_a_put(client):
    answer = client.options(
        "/api/voice",
        headers={"origin": "tauri://localhost", "access-control-request-method": "PUT"},
    )
    assert answer.status_code == 200 and "PUT" in answer.headers["access-control-allow-methods"]
