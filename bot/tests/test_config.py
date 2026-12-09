"""config.load() range checks and the Config repr (spec 0004)."""

import pytest

from tutor_bot import config


@pytest.fixture
def env(monkeypatch):
    """A clean environment with only the spawn token set."""
    for name in ("GEMINI_MODEL", "GEMINI_VOICE", "GEMINI_CONTEXT_TRIGGER_TOKENS", "BOT_PORT", "BOT_PARENT_PID"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("BOT_TOKEN", "t0ken")
    return monkeypatch


def test_defaults(env):
    c = config.load()
    assert (c.gemini_model, c.gemini_voice, c.context_trigger_tokens) == ("gemini-4-live", "Kore", 8000)


def test_token_required(env):
    env.delenv("BOT_TOKEN")
    with pytest.raises(SystemExit, match="BOT_TOKEN"):
        config.load()


def test_values_from_env(env):
    env.setenv("GEMINI_MODEL", "gemini-3.8-live")
    env.setenv("GEMINI_VOICE", "Puck")
    env.setenv("GEMINI_CONTEXT_TRIGGER_TOKENS", "16000")
    c = config.load()
    assert (c.gemini_model, c.gemini_voice, c.context_trigger_tokens) == ("gemini-3.8-live", "Puck", 16000)


@pytest.mark.parametrize("model", ["gpt-4o", "models/gemini-4-live", " live"])
def test_model_must_start_with_gemini(env, model):
    env.setenv("GEMINI_MODEL", model)
    with pytest.raises(SystemExit, match="gemini-"):
        config.load()


@pytest.mark.parametrize("voice", ["", "Kore 2", "Ko-re", "kore!"])
def test_voice_letters_only(env, voice):
    env.setenv("GEMINI_VOICE", voice)
    with pytest.raises(SystemExit, match="letters only"):
        config.load()


@pytest.mark.parametrize("raw", ["3999", "32001", "0", "-8000"])
def test_trigger_out_of_range(env, raw):
    env.setenv("GEMINI_CONTEXT_TRIGGER_TOKENS", raw)
    with pytest.raises(SystemExit, match="from 4000 to 32000"):
        config.load()


@pytest.mark.parametrize("raw", ["4000", "32000"])
def test_trigger_edges(env, raw):
    env.setenv("GEMINI_CONTEXT_TRIGGER_TOKENS", raw)
    assert config.load().context_trigger_tokens == int(raw)


def test_trigger_not_a_number(env):
    env.setenv("GEMINI_CONTEXT_TRIGGER_TOKENS", "8k")
    with pytest.raises(SystemExit, match="whole number"):
        config.load()


def test_repr_holds_no_secret(env):
    c = config.load()
    assert "t0ken" not in repr(c)
    assert not hasattr(c, "api_key")
