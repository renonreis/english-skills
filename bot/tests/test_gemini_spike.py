"""Spike only: the chat_engine setting and the Gemini key file (spike/gemini-live-app)."""

import pytest

from tutor_bot import config


@pytest.mark.parametrize(
    ("text", "key"),
    [
        ("GEMINI_API_KEY=abc123\n", "abc123"),
        ("export GEMINI_API_KEY='abc123'\n", "abc123"),
        ('# note\nOTHER=1\nGEMINI_API_KEY="abc123"\n', "abc123"),
        ("GEMINI_API_KEY=\n", None),
        ("OTHER=1\n", None),
    ],
)
def test_parse_key_file(text, key):
    assert config.parse_key_file(text) == key


def test_unknown_chat_engine_exits(monkeypatch):
    monkeypatch.setenv("BOT_TOKEN", "t")
    monkeypatch.setenv("CHAT_ENGINE", "cloud")
    with pytest.raises(SystemExit, match="chat_engine must be one of local, gemini"):
        config.load()


def test_local_is_the_default(monkeypatch):
    monkeypatch.setenv("BOT_TOKEN", "t")
    monkeypatch.delenv("CHAT_ENGINE", raising=False)
    loaded = config.load()
    assert loaded.chat_engine == "local"
    assert loaded.gemini_api_key is None


def test_gemini_without_key_file_names_the_file(monkeypatch, tmp_path):
    missing = tmp_path / "none.env"
    monkeypatch.setenv("BOT_TOKEN", "t")
    monkeypatch.setenv("CHAT_ENGINE", "gemini")
    monkeypatch.setenv("GEMINI_KEY_FILE", str(missing))
    with pytest.raises(SystemExit, match="needs the key file"):
        config.load()


def test_gemini_key_never_in_repr(monkeypatch, tmp_path):
    key_file = tmp_path / "k.env"
    key_file.write_text("GEMINI_API_KEY=secret-value-xyz\n")
    monkeypatch.setenv("BOT_TOKEN", "t")
    monkeypatch.setenv("CHAT_ENGINE", "gemini")
    monkeypatch.setenv("GEMINI_KEY_FILE", str(key_file))
    loaded = config.load()
    assert loaded.gemini_api_key == "secret-value-xyz"
    assert "secret-value-xyz" not in repr(loaded)
