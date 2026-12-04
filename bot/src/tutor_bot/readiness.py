"""What the bot needs before it can talk, and the state /health reports.

Speech models load once per process in a worker thread, after the HTTP server
is already listening, so /health can answer "loading" meanwhile. The bot's
private Ollama server is probed again on every /health call and restarted if
it is gone, so the window recovers by itself (spec 0001, AC-3).
"""

import asyncio
from dataclasses import dataclass, field

import httpx
from loguru import logger

from .config import Config
from .ollama_server import PrivateOllama

OLLAMA_INSTALL_FIX = "brew install ollama && scripts/setup"
OLLAMA_LOG_FIX = "see ~/Library/Logs/english-skills/bot.log"
TTS_SPEECH_FIX = 'brew upgrade ollama, or set tts_engine = "kokoro" in config.toml'
SPEECH_WARM_TEXT = "Hi."


class SttModelMissing(RuntimeError):
    """The selected speech to text model is not in the Hugging Face cache."""


class SpeechRefused(RuntimeError):
    """The private Ollama refused the speech warm up with a 4xx: terminal."""


@dataclass
class Readiness:
    models_loaded: bool = False
    load_error: str | None = None
    stt_missing: bool = False
    loader: asyncio.Task | None = None
    # Ollama models loaded and answering since the server last (re)started.
    warmed: set[str] = field(default_factory=set)
    # Set when the speech warm up got a 4xx; health reports `tts_speech` until the app restarts.
    speech_refused: str | None = None
    cache_checked: bool = False
    _warm_lock: asyncio.Lock = field(default_factory=asyncio.Lock)


def stt_model_cached(config: Config) -> bool:
    """Whether the selected speech to text model is in the local Hugging Face cache."""
    from huggingface_hub import snapshot_download
    from huggingface_hub.errors import LocalEntryNotFoundError

    try:
        snapshot_download(config.stt_repo, local_files_only=True)
    except LocalEntryNotFoundError:
        return False
    return True


def load_speech_models(config: Config) -> None:
    """Load the selected STT model, Kokoro when selected, Silero, and Smart Turn (blocking).

    Only the selected recognizer loads; the other one never enters memory.
    Raises SttModelMissing when the STT model is not downloaded, and a plain
    RuntimeError for anything else; HF_HUB_OFFLINE keeps this off the network.
    """
    import numpy as np
    from pipecat.audio.turn.smart_turn.local_smart_turn_v3 import (
        LocalSmartTurnAnalyzerV3,
    )
    from pipecat.audio.vad.silero import SileroVADAnalyzer

    from . import speech

    if not stt_model_cached(config):
        raise SttModelMissing(f"Speech model {config.stt_repo} is not downloaded.")
    silence = np.zeros(16000, dtype=np.float32)
    if config.stt_engine == "parakeet":
        # Loads the weights into the process cache and compiles the first run.
        speech.warm_parakeet(config.parakeet_repo)
    else:
        import mlx_whisper

        # The first call loads the weights; mlx_whisper keeps them for later sessions.
        mlx_whisper.transcribe(silence, path_or_hf_repo=config.whisper_repo)

    if config.tts_engine == "kokoro":
        from pipecat.services.kokoro.tts import KOKORO_CACHE_DIR

        model = KOKORO_CACHE_DIR / "kokoro-v1.0.onnx"
        voices = KOKORO_CACHE_DIR / "voices-v1.0.bin"
        if not model.is_file() or not voices.is_file():
            raise RuntimeError(f"Kokoro files are missing in {KOKORO_CACHE_DIR}. Run TTS_ENGINE=kokoro scripts/setup.")

    SileroVADAnalyzer()
    LocalSmartTurnAnalyzerV3()
    logger.info("Speech models loaded")


def _tag(name: str) -> str:
    """An Ollama model name as /api/tags lists it (`latest` when no tag is given)."""
    return name if ":" in name else f"{name}:latest"


async def probe_ollama(config: Config, ollama: PrivateOllama, state: Readiness) -> tuple[list[str], str | None] | None:
    """What is missing on the Ollama side and its fix; None while the server (re)starts."""
    if ollama.binary is None:
        return ["ollama"], OLLAMA_INSTALL_FIX
    if ollama.failed:
        return ["ollama_server"], OLLAMA_LOG_FIX
    if not ollama.running():
        # A new server has no model loaded: warm them again before "ready".
        state.warmed.clear()
        if ollama.port is None:
            return None  # first start still running
        asyncio.create_task(ollama.ensure_running())
        return None
    try:
        async with httpx.AsyncClient(timeout=2.0) as client:
            r = await client.get(f"{ollama.root}/api/tags")
            r.raise_for_status()
            names = {m.get("name") for m in r.json().get("models", [])}
    except httpx.HTTPError:
        return None  # up but not answering yet
    missing, fixes = [], []
    if _tag(config.llm_model) not in names:
        missing.append("model")
        fixes.append(f"ollama pull {config.llm_model}")
    if config.tts_model and _tag(config.tts_model) not in names:
        missing.append("tts_model")
        fixes.append(f"ollama pull {config.tts_model}")
    if state.speech_refused:
        missing.append("tts_speech")
        fixes.append(TTS_SPEECH_FIX)
    return missing, " && ".join(dict.fromkeys(fixes)) or None


async def _warm_chat(client: httpx.AsyncClient, config: Config, ollama: PrivateOllama) -> None:
    r = await client.post(
        f"{ollama.root}/api/generate",
        # No keep_alive: the server's own (-1) keeps the model loaded.
        json={"model": config.llm_model, "prompt": "Hi", "stream": False, "options": {"num_predict": 1}},
    )
    r.raise_for_status()


async def _warm_speech(client: httpx.AsyncClient, config: Config, ollama: PrivateOllama) -> None:
    """One short speech request with the configured voice; a 4xx is terminal."""
    r = await client.post(
        f"{ollama.base_url}/audio/speech",
        json={
            "model": config.tts_model,
            "input": SPEECH_WARM_TEXT,
            "voice": config.tts_voice,
            "response_format": "pcm",
        },
    )
    if 400 <= r.status_code < 500:
        raise SpeechRefused(f"Phonon warm up refused ({r.status_code}): {r.text[:200]}")
    r.raise_for_status()
    if not r.content:
        raise httpx.HTTPError("Phonon warm up returned no audio")


async def warm_models(config: Config, ollama: PrivateOllama, state: Readiness) -> None:
    """Load the chat model, then Phonon, and keep them there, so the first reply is not slow."""
    async with state._warm_lock, httpx.AsyncClient(timeout=120.0) as client:
        if config.llm_model not in state.warmed:
            await _warm_chat(client, config, ollama)
            state.warmed.add(config.llm_model)
            logger.info(f"Chat model {config.llm_model} warmed")
            if not state.cache_checked:
                # Only the chat model's llama.cpp runner prints the cache line.
                state.cache_checked = True
                asyncio.create_task(ollama.check_cache_off())
        if config.tts_model and config.tts_model not in state.warmed:
            try:
                await _warm_speech(client, config, ollama)
            except SpeechRefused as e:
                logger.error(f"{e}. Fix: {TTS_SPEECH_FIX}")
                state.speech_refused = str(e)
                return
            state.warmed.add(config.tts_model)
            logger.info(f"Speech model {config.tts_model} warmed (voice {config.tts_voice})")


def start_loading(config: Config, state: Readiness) -> None:
    """Load the speech models in a worker thread, behind the HTTP server."""

    async def load():
        state.stt_missing = False
        try:
            await asyncio.to_thread(load_speech_models, config)
            state.models_loaded = True
        except SttModelMissing as e:
            logger.error(str(e))
            state.stt_missing = True
        except Exception as e:
            logger.error(str(e))
            state.load_error = str(e)

    state.loader = asyncio.create_task(load())


async def health(config: Config, ollama: PrivateOllama, state: Readiness) -> dict:
    if state.stt_missing:
        # Recover by itself once scripts/setup has downloaded the model.
        if await asyncio.to_thread(stt_model_cached, config):
            start_loading(config, state)
            return {"status": "loading", "missing": [], "fix": None}
        return {"status": "missing", "missing": ["stt_model"], "fix": "scripts/setup"}
    if state.load_error:
        return {"status": "failed", "missing": ["speech"], "fix": state.load_error}
    if not state.models_loaded:
        return {"status": "loading", "missing": [], "fix": None}
    probe = await probe_ollama(config, ollama, state)
    if probe is None:
        return {"status": "loading", "missing": [], "fix": None}
    missing, fix = probe
    if missing:
        state.warmed.clear()
        return {"status": "missing", "missing": missing, "fix": fix}
    if not set(config.models) <= state.warmed:
        # Warming takes seconds; run it in the background and keep answering polls.
        if not state._warm_lock.locked():
            asyncio.create_task(_warm_quietly(config, ollama, state))
        return {"status": "loading", "missing": [], "fix": None}
    return {"status": "ready", "missing": [], "fix": None}


async def _warm_quietly(config: Config, ollama: PrivateOllama, state: Readiness) -> None:
    try:
        await warm_models(config, ollama, state)
    except httpx.HTTPError as e:
        logger.warning(f"Warm up failed, will retry on the next health check: {e}")
