"""Runtime configuration, read once from the environment.

The app sets BOT_PORT and BOT_TOKEN at spawn. Everything else has a default
that matches bot/models.md and spec 0001.
"""

import os
from dataclasses import dataclass

DEFAULT_LLM_MODEL = "qwen3.5:4b"
DEFAULT_TTS_VOICE = "af_heart"
PARAKEET_REPO = "mlx-community/parakeet-tdt-0.6b-v2"
WHISPER_REPO = "mlx-community/whisper-large-v3-turbo-q4"
STT_ENGINES = ("parakeet", "whisper")

SYSTEM_PROMPT = (
    "You are Sam, a friendly English conversation partner for a Brazilian adult "
    "who is practicing spoken English. Keep every reply short: one to three "
    "sentences, then a question that keeps the conversation going. Your words are "
    "spoken aloud, so never use lists, markdown, emojis, or symbols. When the learner "
    "makes a grammar or word choice mistake, do not point it out or explain it; "
    "instead, naturally repeat their idea back the correct way inside your reply "
    "(a recast), then continue the conversation."
)


def _float(name: str, default: float) -> float:
    raw = os.getenv(name)
    return float(raw) if raw else default


@dataclass(frozen=True)
class Config:
    port: int
    token: str
    ollama_base_url: str
    llm_model: str
    tts_voice: str
    stt_engine: str
    parakeet_repo: str
    whisper_repo: str
    vad_confidence: float
    vad_start_secs: float
    vad_stop_secs: float
    vad_min_volume: float
    parent_pid: int | None

    @property
    def ollama_root(self) -> str:
        """Ollama's native API root, without the OpenAI `/v1` suffix."""
        return self.ollama_base_url.removesuffix("/").removesuffix("/v1")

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
    return Config(
        port=int(os.getenv("BOT_PORT", "7860")),
        token=token,
        ollama_base_url=os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434/v1"),
        llm_model=os.getenv("LLM_MODEL", DEFAULT_LLM_MODEL),
        tts_voice=os.getenv("TTS_VOICE", DEFAULT_TTS_VOICE),
        stt_engine=stt_engine,
        parakeet_repo=os.getenv("PARAKEET_REPO", PARAKEET_REPO),
        whisper_repo=os.getenv("WHISPER_REPO", WHISPER_REPO),
        vad_confidence=_float("VAD_CONFIDENCE", 0.7),
        vad_start_secs=_float("VAD_START_SECS", 0.2),
        vad_stop_secs=_float("VAD_STOP_SECS", 0.2),
        vad_min_volume=_float("VAD_MIN_VOLUME", 0.6),
        parent_pid=int(parent) if parent else None,
    )
