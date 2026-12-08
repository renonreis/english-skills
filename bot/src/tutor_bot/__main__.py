"""Entry point: `python -m tutor_bot`, spawned by the app.

Starts the HTTP server first (models load behind it) and exits on its own
when the app that spawned it is gone (spec 0001, AC-2).
"""

import os

# Before any Hugging Face import: a missing model must fail, never download mid session.
os.environ.setdefault("HF_HUB_OFFLINE", "1")

import asyncio  # noqa: E402
import sys  # noqa: E402

import uvicorn  # noqa: E402
from loguru import logger  # noqa: E402

from . import config as config_module  # noqa: E402
from .server import create_app  # noqa: E402


async def watch_parent(parent_pid: int, server: uvicorn.Server) -> None:
    while True:
        await asyncio.sleep(1)
        if os.getppid() != parent_pid:
            logger.warning("The app is gone; shutting down")
            server.should_exit = True
            # Shutdown stops the private Ollama (up to 3 s); this is the fallback.
            await asyncio.sleep(6)
            os._exit(0)


async def serve() -> None:
    config = config_module.load()
    # Before any MLX model loads, for whichever recognizer runs (spec 0001, AC-7).
    from .speech import cap_mlx_cache

    cap_mlx_cache()
    server = uvicorn.Server(uvicorn.Config(create_app(config), host="127.0.0.1", port=config.port, log_level="info"))
    if config.parent_pid:
        asyncio.create_task(watch_parent(config.parent_pid, server))
    if config.chat_engine == "gemini":
        logger.info("Chat engine: gemini (spike). Gemini Live hears and speaks; nothing local loads")
    logger.info(
        f"Models: speech to text {config.stt_engine}, chat {config.llm_model}, "
        f"voice {' '.join(filter(None, [config.tts_engine, config.tts_model]))} ({config.tts_voice})"
    )
    logger.info(f"Bot listening on 127.0.0.1:{config.port}")
    await server.serve()


def main() -> None:
    logger.remove()
    logger.add(sys.stdout, level=os.getenv("LOG_LEVEL", "INFO"))
    asyncio.run(serve())


if __name__ == "__main__":
    main()
