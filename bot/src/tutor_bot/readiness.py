"""What the bot needs before it can talk, and the state /health reports.

Speech models load once per process in a worker thread, after the HTTP server
is already listening, so /health can answer "loading" meanwhile. Ollama is
probed again on every /health call, so fixing it while the app is open
recovers by itself (spec 0001, AC-3).
"""

import asyncio
from dataclasses import dataclass, field

import httpx
from loguru import logger

from .config import Config

KEEP_ALIVE = "30m"


@dataclass
class Readiness:
    models_loaded: bool = False
    load_error: str | None = None
    warmed_model: str | None = None
    _warm_lock: asyncio.Lock = field(default_factory=asyncio.Lock)


def load_speech_models(config: Config) -> None:
    """Load Whisper, Kokoro, Silero, and Smart Turn into this process (blocking).

    Raises with a plain message when a model is missing on disk; setup
    downloads them and HF_HUB_OFFLINE keeps this from reaching the network.
    """
    import numpy as np

    import mlx_whisper
    from pipecat.audio.turn.smart_turn.local_smart_turn_v3 import LocalSmartTurnAnalyzerV3
    from pipecat.audio.vad.silero import SileroVADAnalyzer
    from pipecat.services.kokoro.tts import KOKORO_CACHE_DIR

    try:
        # The first call loads the weights; mlx_whisper keeps them for later sessions.
        mlx_whisper.transcribe(np.zeros(16000, dtype=np.float32), path_or_hf_repo=config.whisper_repo)
    except Exception as e:
        raise RuntimeError(f"Whisper model {config.whisper_repo} is not available ({e}). Run scripts/setup.") from e

    model = KOKORO_CACHE_DIR / "kokoro-v1.0.onnx"
    voices = KOKORO_CACHE_DIR / "voices-v1.0.bin"
    if not model.is_file() or not voices.is_file():
        raise RuntimeError(f"Kokoro files are missing in {KOKORO_CACHE_DIR}. Run scripts/setup.")

    SileroVADAnalyzer()
    LocalSmartTurnAnalyzerV3()
    logger.info("Speech models loaded")


async def probe_ollama(config: Config) -> tuple[list[str], str | None]:
    """Return (missing, fix): what is missing on the Ollama side and the command that fixes it."""
    try:
        async with httpx.AsyncClient(timeout=2.0) as client:
            r = await client.get(f"{config.ollama_root}/api/tags")
            r.raise_for_status()
            names = {m.get("name") for m in r.json().get("models", [])}
    except httpx.HTTPError:
        return ["ollama"], "ollama serve"
    wanted = config.llm_model if ":" in config.llm_model else f"{config.llm_model}:latest"
    if wanted not in names:
        return ["model"], f"ollama pull {config.llm_model}"
    return [], None


async def warm_model(config: Config, state: Readiness) -> None:
    """Load the chat model into memory and keep it there, so the first reply is not slow."""
    async with state._warm_lock:
        if state.warmed_model == config.llm_model:
            return
        async with httpx.AsyncClient(timeout=120.0) as client:
            r = await client.post(
                f"{config.ollama_root}/api/generate",
                json={"model": config.llm_model, "prompt": "Hi", "stream": False,
                      "keep_alive": KEEP_ALIVE, "options": {"num_predict": 1}},
            )
            r.raise_for_status()
        state.warmed_model = config.llm_model
        logger.info(f"Chat model {config.llm_model} warmed")


async def health(config: Config, state: Readiness) -> dict:
    if state.load_error:
        return {"status": "failed", "missing": ["speech"], "fix": state.load_error}
    if not state.models_loaded:
        return {"status": "loading", "missing": [], "fix": None}
    missing, fix = await probe_ollama(config)
    if missing:
        state.warmed_model = None
        return {"status": "missing", "missing": missing, "fix": fix}
    if state.warmed_model != config.llm_model:
        # Warming takes seconds; run it in the background and keep answering polls.
        if not state._warm_lock.locked():
            asyncio.create_task(_warm_quietly(config, state))
        return {"status": "loading", "missing": [], "fix": None}
    return {"status": "ready", "missing": [], "fix": None}


async def _warm_quietly(config: Config, state: Readiness) -> None:
    try:
        await warm_model(config, state)
    except httpx.HTTPError as e:
        logger.warning(f"Warm up failed, will retry on the next health check: {e}")
