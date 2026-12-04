"""Config is read once at start and fails early on a bad value (AGENTS.md rules, spec 0001)."""

import pytest

from tutor_bot import config

ENV_NAMES = (
    "BOT_TOKEN",
    "BOT_PORT",
    "BOT_PARENT_PID",
    "STT_ENGINE",
    "TTS_ENGINE",
    "TTS_MODEL",
    "TTS_VOICE",
    "SMART_TURN_STOP_SECS",
)


@pytest.fixture(autouse=True)
def clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Start every test from the defaults, with only the token the app always sets."""
    for name in ENV_NAMES:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("BOT_TOKEN", "t")


def test_defaults_match_spec_0001() -> None:
    loaded = config.load()
    assert loaded.stt_engine == "parakeet"
    assert loaded.tts_engine == "phonon"
    assert loaded.smart_turn_stop_secs == 2.5
    assert loaded.models == [config.DEFAULT_LLM_MODEL, loaded.tts_model]


def test_kokoro_needs_no_ollama_speech_model(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TTS_ENGINE", "kokoro")
    loaded = config.load()
    assert loaded.tts_model is None
    assert loaded.models == [config.DEFAULT_LLM_MODEL]


def test_missing_token_exits(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("BOT_TOKEN")
    with pytest.raises(SystemExit, match="BOT_TOKEN is required"):
        config.load()


@pytest.mark.parametrize(("name", "value"), [("STT_ENGINE", "nope"), ("TTS_ENGINE", "nope")])
def test_unknown_engine_exits_naming_the_choices(monkeypatch: pytest.MonkeyPatch, name: str, value: str) -> None:
    monkeypatch.setenv(name, value)
    with pytest.raises(SystemExit, match=f"{name} must be one of"):
        config.load()


@pytest.mark.parametrize("value", ["0", "0.4", "4.1", "9"])
def test_smart_turn_wait_out_of_range_exits(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setenv("SMART_TURN_STOP_SECS", value)
    with pytest.raises(SystemExit, match="between 0.5 and 4.0 seconds"):
        config.load()


@pytest.mark.parametrize("value", ["0.5", "1.5", "4.0"])
def test_smart_turn_wait_in_range_is_kept(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setenv("SMART_TURN_STOP_SECS", value)
    assert config.load().smart_turn_stop_secs == float(value)
