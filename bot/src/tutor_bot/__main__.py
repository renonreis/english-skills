"""Entry point: `python -m tutor_bot`, spawned by the app.

Starts the HTTP server and exits on its own when the app that spawned it is
gone (spec 0001, AC-2). Logs go to stdout, which the app writes to bot.log,
with the Gemini API key masked and no variable values in tracebacks (spec 0004, AC-2).
"""

import asyncio
import os
import sys

import uvicorn
from loguru import logger

from . import config as config_module
from .logs import KeyMask
from .server import create_app


async def watch_parent(parent_pid: int, server: uvicorn.Server) -> None:
    """Stop the server when the app that spawned the bot is gone."""
    while True:
        await asyncio.sleep(1)
        if os.getppid() != parent_pid:
            logger.warning("The app is gone; shutting down")
            server.should_exit = True
            await asyncio.sleep(3)
            os._exit(0)


async def serve(key_mask: KeyMask) -> None:
    """Load the config and run the HTTP server on 127.0.0.1."""
    config = config_module.load()
    server = uvicorn.Server(
        uvicorn.Config(create_app(config, key_mask), host="127.0.0.1", port=config.port, log_level="info")
    )
    if config.parent_pid:
        asyncio.create_task(watch_parent(config.parent_pid, server))
    logger.info(f"Engine: {config.gemini_model}, voice {config.gemini_voice}")
    logger.info(f"Bot listening on 127.0.0.1:{config.port}")
    await server.serve()


def main() -> None:
    """Set up the masked log and run the bot."""
    key_mask = KeyMask()
    logger.remove()
    logger.add(
        sys.stdout,
        level=os.getenv("LOG_LEVEL", "INFO"),
        diagnose=False,
        backtrace=False,
        filter=key_mask,
    )
    asyncio.run(serve(key_mask))


if __name__ == "__main__":
    main()
