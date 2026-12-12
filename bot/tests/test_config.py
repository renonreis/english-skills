"""config.load() range checks and the Config repr (spec 0004)."""

import pytest

from tutor_bot import config


@pytest.fixture
def env(monkeypatch):
    """A clean environment with only the spawn token set."""
    for name in (
        "GEMINI_MODEL",
        "GEMINI_VOICE",
        "GEMINI_CONTEXT_TRIGGER_TOKENS",
        "BOT_PORT",
        "BOT_PARENT_PID",
        "HISTORY_PATH",
    ):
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


@pytest.mark.parametrize("voice", ["", "Kore 2", "-kore", "kore-", "en--gb", "kore!", "a" * 65])
def test_voice_id_shape(env, voice):
    env.setenv("GEMINI_VOICE", voice)
    with pytest.raises(SystemExit, match="voice id"):
        config.load()


@pytest.mark.parametrize("voice", ["Kore", "kore", "en-gb-tutor-1", "a" * 64])
def test_voice_ids_accepted(env, voice):
    env.setenv("GEMINI_VOICE", voice)
    assert config.load().gemini_voice == voice


def test_voice_file_sits_beside_the_history(env, tmp_path):
    env.setenv("HISTORY_PATH", str(tmp_path / "h.sqlite3"))
    assert config.load().voice_path == tmp_path / "voice.json"
    env.setenv("HISTORY_PATH", "off")
    assert config.load().voice_path == config.default_history_path().with_name("voice.json")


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


def test_port_and_parent_pid_defaults(env):
    c = config.load()
    assert (c.port, c.parent_pid) == (7860, None)


@pytest.mark.parametrize("raw", ["1", "65535", "7861"])
def test_port_valid(env, raw):
    env.setenv("BOT_PORT", raw)
    assert config.load().port == int(raw)


@pytest.mark.parametrize("raw", ["0", "65536", "-1"])
def test_port_out_of_range(env, raw):
    env.setenv("BOT_PORT", raw)
    with pytest.raises(SystemExit, match="BOT_PORT must be from 1 to 65535"):
        config.load()


@pytest.mark.parametrize("raw", ["abc", "78.6"])
def test_port_not_a_number(env, raw):
    env.setenv("BOT_PORT", raw)
    with pytest.raises(SystemExit, match="BOT_PORT must be a whole number"):
        config.load()


def test_parent_pid_valid(env):
    env.setenv("BOT_PARENT_PID", "4242")
    assert config.load().parent_pid == 4242


@pytest.mark.parametrize("raw", ["0", "-5"])
def test_parent_pid_below_one(env, raw):
    env.setenv("BOT_PARENT_PID", raw)
    with pytest.raises(SystemExit, match="BOT_PARENT_PID must be 1 or more"):
        config.load()


def test_parent_pid_not_a_number(env):
    env.setenv("BOT_PARENT_PID", "self")
    with pytest.raises(SystemExit, match="BOT_PARENT_PID must be a whole number"):
        config.load()


def test_repr_holds_no_secret(env):
    c = config.load()
    assert "t0ken" not in repr(c)
    assert not hasattr(c, "api_key")


def test_history_path(env, tmp_path):
    assert config.load().history_path == config.default_history_path()
    env.setenv("HISTORY_PATH", "off")
    assert config.load().history_path is None
    env.setenv("HISTORY_PATH", str(tmp_path / "h.sqlite3"))
    assert config.load().history_path == tmp_path / "h.sqlite3"


@pytest.mark.parametrize("raw", ["history.sqlite3", "/tmp/history.db", "~/history.sqlite3", "OFF"])
def test_history_path_must_be_off_or_an_absolute_sqlite3_path(env, raw):
    env.setenv("HISTORY_PATH", raw)
    with pytest.raises(SystemExit, match="HISTORY_PATH must be off or an absolute path ending in .sqlite3"):
        config.load()
