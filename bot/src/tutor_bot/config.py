"""Runtime configuration, read once from the environment.

The app sets BOT_PORT and BOT_TOKEN at spawn. Everything else has a default
that matches bot/models.md and spec 0001.
"""

import os
from dataclasses import dataclass, field
from pathlib import Path

# GGUF build: its llama.cpp runner can turn the prompt cache off (spec 0001, memory fix).
DEFAULT_LLM_MODEL = "qwen3.5:4b-q4_K_M"
PARAKEET_REPO = "mlx-community/parakeet-tdt-0.6b-v2"
WHISPER_REPO = "mlx-community/whisper-large-v3-turbo-q4"
STT_ENGINES = ("parakeet", "whisper")
# Phonon streams from the private Ollama (spec 0001, speech model spike);
# Kokoro is the fallback. Per engine defaults: (model tag, voice). Freya is in
# `phonon:latest` only (31M English plus Gradium's voice pack; `phonon:31m-en`
# has just `default`); scripts/setup checks its license is Apache after a pull.
TTS_ENGINES = ("phonon", "kokoro")
TTS_DEFAULTS: dict[str, tuple[str | None, str]] = {
    "phonon": ("phonon:latest", "Freya"),
    "kokoro": (None, "af_heart"),
}

# How long Smart Turn waits in silence after a sentence it judges unfinished
# (spec 0001). Pipecat's own default is 3 s; with a learner's real voice most
# held sentences were already finished, so the wait went to 2 s (Smart Turn
# wait revision), then to 2.5 s when a pause to find a word came within 0.1 s
# of it (Smart Turn wait raise). It stops there: a pause near 2.5 s calls for a
# better turn end check, not a longer wait. It is set here so an upgrade cannot
# change it unnoticed. Past 5 s the user aggregator ends the turn anyway (its
# user_turn_stop_timeout), so the range stops below that.
SMART_TURN_STOP_SECS = 2.5
SMART_TURN_STOP_RANGE = (0.5, 4.0)

# Spike only (spike/gemini-live-app): "gemini" moves the whole conversation to Gemini Live.
CHAT_ENGINES = ("local", "gemini")
DEFAULT_GEMINI_KEY_FILE = "~/.config/english-skills/gemini-spike.env"
DEFAULT_GEMINI_VOICE = "Kore"

SYSTEM_PROMPT = (
    "You are Sam, a friendly English conversation partner for a Brazilian adult "
    "who is practicing spoken English. Keep every reply short: one to three "
    "sentences, then a question that keeps the conversation going. Your words are "
    "spoken aloud, so never use lists, markdown, emojis, or symbols. When the learner "
    "makes a grammar or word choice mistake, do not point it out or explain it; "
    "instead, naturally repeat their idea back the correct way inside your reply "
    "(a recast), then continue the conversation."
)


def parse_key_file(text: str) -> str | None:
    """The GEMINI_API_KEY value from a KEY=VALUE file (`export` and quotes allowed), or None."""
    for line in text.splitlines():
        line = line.strip().removeprefix("export ").strip()
        name, sep, value = line.partition("=")
        if sep and name.strip() == "GEMINI_API_KEY":
            value = value.strip().strip("'\"")
            return value or None
    return None


def read_api_key(path: Path) -> str:
    """Read the key from the engineer's file; exit with a message (never the key) when it is unusable."""
    try:
        key = parse_key_file(path.read_text())
    except OSError as e:
        raise SystemExit(
            f'chat_engine = "gemini" needs the key file {path} ({e.strerror}). Create it with one line '
            "GEMINI_API_KEY=... and chmod 600, or set gemini_key_file in config.toml."
        ) from None
    if key is None:
        raise SystemExit(f"{path} has no GEMINI_API_KEY=... line.")
    return key


def _float(name: str, default: float) -> float:
    raw = os.getenv(name)
    return float(raw) if raw else default


@dataclass(frozen=True)
class Config:
    port: int
    token: str
    ollama_bin: str | None
    llm_model: str
    tts_engine: str
    tts_model: str | None  # an Ollama tag for Phonon; None for Kokoro
    tts_voice: str
    stt_engine: str
    parakeet_repo: str
    whisper_repo: str
    vad_confidence: float
    vad_start_secs: float
    vad_stop_secs: float
    vad_min_volume: float
    smart_turn_stop_secs: float
    parent_pid: int | None
    chat_engine: str = "local"
    gemini_voice: str = DEFAULT_GEMINI_VOICE
    # Never in a repr or a log line.
    gemini_api_key: str | None = field(default=None, repr=False)

    @property
    def models(self) -> list[str]:
        """The Ollama models this engine choice needs warm: chat, then Phonon."""
        return [self.llm_model] + ([self.tts_model] if self.tts_model else [])

    @property
    def stt_repo(self) -> str:
        """The Hugging Face repo of the selected speech to text model."""
        return self.parakeet_repo if self.stt_engine == "parakeet" else self.whisper_repo


def load() -> Config:
    token = os.getenv("BOT_TOKEN", "")
    if not token:
        raise SystemExit("BOT_TOKEN is required (the app sets it at spawn).")
    parent = os.getenv("BOT_PARENT_PID")
    stt_engine = os.getenv("STT_ENGINE", "parakeet")
    if stt_engine not in STT_ENGINES:
        raise SystemExit(f"STT_ENGINE must be one of {', '.join(STT_ENGINES)}, not {stt_engine!r}.")
    tts_engine = os.getenv("TTS_ENGINE", "phonon")
    if tts_engine not in TTS_ENGINES:
        raise SystemExit(f"TTS_ENGINE must be one of {', '.join(TTS_ENGINES)}, not {tts_engine!r}.")
    default_tts_model, default_tts_voice = TTS_DEFAULTS[tts_engine]
    chat_engine = os.getenv("CHAT_ENGINE") or "local"
    if chat_engine not in CHAT_ENGINES:
        raise SystemExit(f"chat_engine must be one of {', '.join(CHAT_ENGINES)}, not {chat_engine!r}.")
    gemini_api_key = None
    if chat_engine == "gemini":
        key_file = Path(os.getenv("GEMINI_KEY_FILE") or DEFAULT_GEMINI_KEY_FILE).expanduser()
        gemini_api_key = read_api_key(key_file)
    smart_turn_stop_secs = _float("SMART_TURN_STOP_SECS", SMART_TURN_STOP_SECS)
    low, high = SMART_TURN_STOP_RANGE
    if not low <= smart_turn_stop_secs <= high:
        raise SystemExit(f"SMART_TURN_STOP_SECS must be between {low} and {high} seconds, not {smart_turn_stop_secs}.")
    return Config(
        port=int(os.getenv("BOT_PORT", "7860")),
        token=token,
        # The app passes the path from config.toml; else ollama is looked up on PATH.
        ollama_bin=os.getenv("OLLAMA_BIN") or None,
        llm_model=os.getenv("LLM_MODEL", DEFAULT_LLM_MODEL),
        tts_engine=tts_engine,
        tts_model=(os.getenv("TTS_MODEL") or default_tts_model) if tts_engine == "phonon" else None,
        tts_voice=os.getenv("TTS_VOICE") or default_tts_voice,
        stt_engine=stt_engine,
        parakeet_repo=os.getenv("PARAKEET_REPO", PARAKEET_REPO),
        whisper_repo=os.getenv("WHISPER_REPO", WHISPER_REPO),
        vad_confidence=_float("VAD_CONFIDENCE", 0.7),
        vad_start_secs=_float("VAD_START_SECS", 0.2),
        vad_stop_secs=_float("VAD_STOP_SECS", 0.2),
        vad_min_volume=_float("VAD_MIN_VOLUME", 0.6),
        smart_turn_stop_secs=smart_turn_stop_secs,
        parent_pid=int(parent) if parent else None,
        chat_engine=chat_engine,
        gemini_voice=os.getenv("GEMINI_VOICE") or DEFAULT_GEMINI_VOICE,
        gemini_api_key=gemini_api_key,
    )
