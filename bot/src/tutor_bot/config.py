"""Runtime configuration, read once from the environment (spec 0004).

The app sets BOT_PORT, BOT_TOKEN, BOT_PARENT_PID, GEMINI_MODEL, and
GEMINI_VOICE at spawn. Everything else has a default. The Gemini API key is
never part of this: the bot reads it from the Keychain (`keychain.py`).
"""

import os
import re
from dataclasses import dataclass

DEFAULT_GEMINI_MODEL = "gemini-4-live"
DEFAULT_GEMINI_VOICE = "Kore"
# Context compression starts once the talk passes this many tokens, so a long
# talk stays inside the free tier's per minute token limit (spec 0004, AC-7).
DEFAULT_CONTEXT_TRIGGER_TOKENS = 8000
CONTEXT_TRIGGER_RANGE = (4000, 32000)
_VOICE_PATTERN = re.compile(r"[A-Za-z]+")


@dataclass(frozen=True)
class Config:
    """Everything the bot reads from its environment, checked at start."""

    port: int
    token: str
    gemini_model: str = DEFAULT_GEMINI_MODEL
    gemini_voice: str = DEFAULT_GEMINI_VOICE
    context_trigger_tokens: int = DEFAULT_CONTEXT_TRIGGER_TOKENS
    parent_pid: int | None = None

    def __repr__(self) -> str:
        # The spawn token is a secret too: never print it.
        return (
            f"Config(port={self.port}, gemini_model={self.gemini_model!r}, gemini_voice={self.gemini_voice!r}, "
            f"context_trigger_tokens={self.context_trigger_tokens}, parent_pid={self.parent_pid})"
        )


def parse_model(raw: str | None) -> str:
    """The Gemini model id; exits unless it starts with `gemini-`."""
    model = (raw or DEFAULT_GEMINI_MODEL).strip()
    if not model.startswith("gemini-"):
        raise SystemExit(f"GEMINI_MODEL must start with gemini-, not {model!r}. Fix gemini_model in config.toml.")
    return model


def parse_voice(raw: str | None) -> str:
    """The Gemini voice name; exits unless it is letters only."""
    voice = (raw if raw is not None else DEFAULT_GEMINI_VOICE).strip()
    if not _VOICE_PATTERN.fullmatch(voice):
        raise SystemExit(f"GEMINI_VOICE must be a voice name in letters only, like Kore, not {voice!r}.")
    return voice


def parse_trigger_tokens(raw: str | None) -> int:
    """The context compression trigger; exits outside 4,000 to 32,000."""
    low, high = CONTEXT_TRIGGER_RANGE
    if not raw:
        return DEFAULT_CONTEXT_TRIGGER_TOKENS
    try:
        value = int(raw)
    except ValueError:
        raise SystemExit(
            f"GEMINI_CONTEXT_TRIGGER_TOKENS must be a whole number from {low} to {high}, not {raw!r}."
        ) from None
    if not low <= value <= high:
        raise SystemExit(f"GEMINI_CONTEXT_TRIGGER_TOKENS must be from {low} to {high}, not {value}.")
    return value


def load() -> Config:
    """Build the one frozen Config from the environment; a bad value exits with its valid range."""
    token = os.getenv("BOT_TOKEN", "")
    if not token:
        raise SystemExit("BOT_TOKEN is required (the app sets it at spawn).")
    parent = os.getenv("BOT_PARENT_PID")
    return Config(
        port=int(os.getenv("BOT_PORT", "7860")),
        token=token,
        gemini_model=parse_model(os.getenv("GEMINI_MODEL")),
        gemini_voice=parse_voice(os.getenv("GEMINI_VOICE")),
        context_trigger_tokens=parse_trigger_tokens(os.getenv("GEMINI_CONTEXT_TRIGGER_TOKENS")),
        parent_pid=int(parent) if parent else None,
    )
