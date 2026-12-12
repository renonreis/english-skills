"""Runtime configuration, read once from the environment (spec 0004).

The app sets BOT_PORT, BOT_TOKEN, BOT_PARENT_PID, GEMINI_MODEL, GEMINI_VOICE,
and GEMINI_REVIEW_MODEL at spawn. Everything else has a default. The Gemini API key is
never part of this: the bot reads it from the Keychain (`keychain.py`).
HISTORY_PATH places the session history file (spec 0006), and your voice pick
lives beside it (spec 0009).
"""

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_PORT = 7860
DEFAULT_GEMINI_MODEL = "gemini-4-live"
DEFAULT_GEMINI_VOICE = "Kore"
# The text model that writes each talk's review (spec 0011).
DEFAULT_REVIEW_MODEL = "gemini-4-hydrogen"
# Context compression starts once the talk passes this many tokens, so a long
# talk stays inside the free tier's per minute token limit (spec 0004, AC-7).
DEFAULT_CONTEXT_TRIGGER_TOKENS = 8000
CONTEXT_TRIGGER_RANGE = (4000, 32000)
# Letters and digits in groups joined by single hyphens: kore, en-gb-tutor-1.
_VOICE_PATTERN = re.compile(r"[A-Za-z0-9]+(-[A-Za-z0-9]+)*")
VOICE_ID_LIMIT = 64
VOICE_FILE = "voice.json"
HISTORY_OFF = "off"
HISTORY_SUFFIX = ".sqlite3"


def default_history_path() -> Path:
    """Where the session history lives unless HISTORY_PATH says otherwise (spec 0006)."""
    return Path.home() / "Library/Application Support/english-skills/history.sqlite3"


def voice_path_beside(history_path: Path | None) -> Path:
    """Where your voice pick lives: beside the history file, or its default folder when history is off (pure)."""
    return (history_path or default_history_path()).with_name(VOICE_FILE)


@dataclass(frozen=True)
class Config:
    """Everything the bot reads from its environment, checked at start."""

    port: int
    token: str
    gemini_model: str = DEFAULT_GEMINI_MODEL
    gemini_voice: str = DEFAULT_GEMINI_VOICE
    context_trigger_tokens: int = DEFAULT_CONTEXT_TRIGGER_TOKENS
    parent_pid: int | None = None
    # None means history is off (HISTORY_PATH=off).
    history_path: Path | None = None
    review_model: str = DEFAULT_REVIEW_MODEL
    voice_path: Path = field(default_factory=lambda: voice_path_beside(None))

    def __repr__(self) -> str:
        # The spawn token is a secret too: never print it.
        return (
            f"Config(port={self.port}, gemini_model={self.gemini_model!r}, gemini_voice={self.gemini_voice!r}, "
            f"context_trigger_tokens={self.context_trigger_tokens}, parent_pid={self.parent_pid}, "
            f"history_path={self.history_path}, review_model={self.review_model!r}, voice_path={self.voice_path})"
        )


def parse_model(raw: str | None, var: str = "GEMINI_MODEL", default: str = DEFAULT_GEMINI_MODEL) -> str:
    """A Gemini model id from `var`; exits unless it starts with `gemini-`."""
    model = (raw or default).strip()
    if not model.startswith("gemini-"):
        raise SystemExit(f"{var} must start with gemini-, not {model!r}. Fix {var.lower()} in config.toml.")
    return model


def is_voice_id(voice: str) -> bool:
    """Whether a text has the shape of a Gemini voice id, studio or library (pure)."""
    return len(voice) <= VOICE_ID_LIMIT and _VOICE_PATTERN.fullmatch(voice) is not None


def parse_voice(raw: str | None) -> str:
    """The Gemini voice id; exits unless it has the shape of one."""
    voice = (raw if raw is not None else DEFAULT_GEMINI_VOICE).strip()
    if not is_voice_id(voice):
        raise SystemExit(
            "GEMINI_VOICE must be a voice id like Kore or en-gb-tutor-1: letters and digits, "
            f"joined by single hyphens, at most {VOICE_ID_LIMIT} characters, not {voice!r}."
        )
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


def parse_port(raw: str | None) -> int:
    """The bot's TCP port; exits unless it is a whole number from 1 to 65535."""
    if not raw:
        return DEFAULT_PORT
    try:
        value = int(raw)
    except ValueError:
        raise SystemExit(f"BOT_PORT must be a whole number from 1 to 65535, not {raw!r}.") from None
    if not 1 <= value <= 65535:
        raise SystemExit(f"BOT_PORT must be from 1 to 65535, not {value}.")
    return value


def parse_parent_pid(raw: str | None) -> int | None:
    """The spawning app's process id; none when unset, exits unless it is a whole number of 1 or more."""
    if not raw:
        return None
    try:
        value = int(raw)
    except ValueError:
        raise SystemExit(f"BOT_PARENT_PID must be a whole number of 1 or more, not {raw!r}.") from None
    if value < 1:
        raise SystemExit(f"BOT_PARENT_PID must be 1 or more, not {value}.")
    return value


def parse_history_path(raw: str | None) -> Path | None:
    """The history file: the default when unset, None for `off`, else an absolute .sqlite3 path; exits otherwise."""
    if not raw:
        return default_history_path()
    if raw.strip() == HISTORY_OFF:
        return None
    path = Path(raw.strip())
    if not path.is_absolute() or path.suffix != HISTORY_SUFFIX:
        raise SystemExit(
            f"HISTORY_PATH must be {HISTORY_OFF} or an absolute path ending in {HISTORY_SUFFIX}, not {raw!r}."
        )
    return path


def load() -> Config:
    """Build the one frozen Config from the environment; a bad value exits with its valid range."""
    token = os.getenv("BOT_TOKEN", "")
    if not token:
        raise SystemExit("BOT_TOKEN is required (the app sets it at spawn).")
    history_path = parse_history_path(os.getenv("HISTORY_PATH"))
    return Config(
        port=parse_port(os.getenv("BOT_PORT")),
        token=token,
        gemini_model=parse_model(os.getenv("GEMINI_MODEL")),
        gemini_voice=parse_voice(os.getenv("GEMINI_VOICE")),
        context_trigger_tokens=parse_trigger_tokens(os.getenv("GEMINI_CONTEXT_TRIGGER_TOKENS")),
        parent_pid=parse_parent_pid(os.getenv("BOT_PARENT_PID")),
        history_path=history_path,
        review_model=parse_model(os.getenv("GEMINI_REVIEW_MODEL"), "GEMINI_REVIEW_MODEL", DEFAULT_REVIEW_MODEL),
        voice_path=voice_path_beside(history_path),
    )
