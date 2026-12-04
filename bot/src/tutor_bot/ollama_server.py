"""The bot's private Ollama server (spec 0001, memory fix).

The bot runs its own `ollama serve` on a free loopback port instead of using
the one you start by hand, because the setting that stops the chat model's
memory from growing (`LLAMA_ARG_CACHE_RAM=0`) only works as an environment
variable on the server process. The server is a child in the bot's own
process group, so the app's group kill on quit also reaches it and its model
runner.
"""

import asyncio
import contextlib
import os
import shutil
import signal
import socket
import time
from collections import deque

import httpx
from loguru import logger

# Environment of the private server (spec 0001, Value sourcing: private Ollama).
SERVER_ENV = {
    # llama.cpp's RAM prompt cache keeps about 60 MB per turn, up to 8 GB.
    "LLAMA_ARG_CACHE_RAM": "0",
    # Qwen 3.5 is hybrid, so the runner saves a 50 MB copy of its recurrent state
    # (a context checkpoint) every turn, up to 32 by default (1.6 GB). A turn only
    # restores the newest one; 0 or 1 makes every turn process the whole prompt
    # again (measured 4.5 to 8.9 s). 4 keeps it flat and leaves room for barge in.
    "LLAMA_ARG_CTX_CHECKPOINTS": "4",
    # The chat model and Phonon stay loaded together (spec 0001, speech model spike).
    "OLLAMA_MAX_LOADED_MODELS": "2",
    # Offline: no calls to ollama.com.
    "OLLAMA_NO_CLOUD": "1",
    # The model never unloads mid conversation; the server dies with the app anyway.
    "OLLAMA_KEEP_ALIVE": "-1",
    # Never delete model files your own Ollama may be writing.
    "OLLAMA_NOPRUNE": "1",
}

POLL_SECS = 0.2
START_DEADLINE_SECS = 20.0
MAX_RESTARTS = 3
RESTART_WINDOW_SECS = 60.0
PORT_ATTEMPTS = 3
STOP_GRACE_SECS = 3.0

# The runner prints this when the RAM prompt cache is off.
CACHE_OFF_LINE = "prompt cache is disabled"
# And this when it took the context checkpoint cap.
CHECKPOINTS_LINE = f"context checkpoints enabled, max = {SERVER_ENV['LLAMA_ARG_CTX_CHECKPOINTS']},"
ADDRESS_IN_USE = "address already in use"


def find_binary(configured: str | None) -> str | None:
    """The ollama binary: OLLAMA_BIN when set (the app passes it), else ollama on PATH."""
    path = configured or shutil.which("ollama")
    return path if path and os.access(path, os.X_OK) else None


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class PrivateOllama:
    """Starts, watches, restarts, and stops the bot's own `ollama serve`."""

    def __init__(self, binary: str | None):
        self.binary = binary
        self.port: int | None = None
        self.cache_off_seen = False
        self.checkpoints_capped_seen = False
        # Set when the server missed its deadline or the restart limit; health
        # reports `ollama_server` until the app restarts the bot.
        self.failed = False
        self._process: asyncio.subprocess.Process | None = None
        self._pump: asyncio.Task | None = None
        self._address_in_use = False
        self._restarts: deque[float] = deque()
        self._lock = asyncio.Lock()

    @property
    def root(self) -> str:
        """Native API root, for /api/tags and /api/generate."""
        return f"http://127.0.0.1:{self.port}"

    @property
    def base_url(self) -> str:
        """OpenAI compatible endpoint, for the chat service."""
        return f"{self.root}/v1"

    def running(self) -> bool:
        return self._process is not None and self._process.returncode is None

    async def start(self) -> bool:
        """Start the server and wait until it answers. True when it is up."""
        async with self._lock:
            if self.running():
                return True
            if self.failed or self.binary is None:
                return False
            if self.port is not None:
                # A restart keeps the port, so the chat client's URL never changes.
                return await self._spawn_and_wait(self.binary)
            for _ in range(PORT_ATTEMPTS):
                self.port = free_port()
                if await self._spawn_and_wait(self.binary):
                    return True
                if not self._address_in_use:
                    break
                logger.warning(f"Port {self.port} was taken; trying another one for Ollama")
            self.failed = True
            return False

    async def ensure_running(self) -> None:
        """Restart a server that exited, within the restart limit."""
        if self.running() or self.failed or self._lock.locked():
            return
        now = time.monotonic()
        while self._restarts and now - self._restarts[0] > RESTART_WINDOW_SECS:
            self._restarts.popleft()
        if len(self._restarts) >= MAX_RESTARTS:
            logger.error(f"Ollama restarted {MAX_RESTARTS} times in {RESTART_WINDOW_SECS:.0f} s; giving up")
            self.failed = True
            return
        self._restarts.append(now)
        logger.warning("The private Ollama server is gone; starting it again")
        await self.start()

    async def _spawn_and_wait(self, binary: str) -> bool:
        self._address_in_use = False
        env = {**os.environ, **SERVER_ENV, "OLLAMA_HOST": f"127.0.0.1:{self.port}"}
        # No start_new_session: the server must stay in the bot's process group.
        self._process = await asyncio.create_subprocess_exec(
            binary,
            "serve",
            env=env,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        logger.info(f"Started private Ollama (pid {self._process.pid}) on 127.0.0.1:{self.port}")
        self._pump = asyncio.create_task(self._pump_output(self._process))
        deadline = time.monotonic() + START_DEADLINE_SECS
        async with httpx.AsyncClient(timeout=1.0) as client:
            while time.monotonic() < deadline:
                if not self.running():
                    logger.error("The private Ollama server exited during start")
                    return False
                try:
                    (await client.get(f"{self.root}/api/version")).raise_for_status()
                    return True
                except httpx.HTTPError:
                    await asyncio.sleep(POLL_SECS)
        logger.error(f"The private Ollama server did not answer within {START_DEADLINE_SECS:.0f} s")
        await self._terminate()
        self.failed = True
        return False

    async def _pump_output(self, process: asyncio.subprocess.Process) -> None:
        assert process.stdout is not None
        async for raw in process.stdout:
            line = raw.decode(errors="replace").rstrip()
            if CACHE_OFF_LINE in line:
                self.cache_off_seen = True
            if CHECKPOINTS_LINE in line:
                self.checkpoints_capped_seen = True
            if ADDRESS_IN_USE in line:
                self._address_in_use = True
            logger.debug(f"ollama | {line}")

    async def check_cache_off(self) -> None:
        """After the first warm up: the runner must have said its RAM cache is off."""
        await asyncio.sleep(1.0)  # its log lines may trail the warm up answer
        if self.cache_off_seen:
            logger.info("Ollama runner prompt cache is off")
        else:
            logger.error(
                f"The Ollama runner never printed '{CACHE_OFF_LINE}': LLAMA_ARG_CACHE_RAM may no "
                "longer reach it, so memory can grow every turn (spec 0001, AC-7)"
            )
        if self.checkpoints_capped_seen:
            logger.info("Ollama runner context checkpoints are capped")
        else:
            logger.error(
                f"The Ollama runner never printed '{CHECKPOINTS_LINE}': LLAMA_ARG_CTX_CHECKPOINTS "
                "may no longer reach it, so memory can grow every turn (spec 0001, AC-7)"
            )

    async def _terminate(self) -> None:
        process = self._process
        if process is None or process.returncode is not None:
            return
        # On SIGTERM the server stops its model runner itself.
        process.terminate()
        try:
            await asyncio.wait_for(process.wait(), STOP_GRACE_SECS)
        except TimeoutError:
            # SIGKILL skips that cleanup, so the runner goes first.
            for pid in await _children(process.pid):
                with contextlib.suppress(ProcessLookupError):
                    os.kill(pid, signal.SIGKILL)
            process.kill()
            await process.wait()

    async def stop(self) -> None:
        """SIGTERM, then SIGKILL after the grace period."""
        await self._terminate()
        if self._pump is not None:
            self._pump.cancel()
        logger.info("Stopped private Ollama")


async def _children(pid: int) -> list[int]:
    """Direct child processes of pid (the model runner of a server)."""
    proc = await asyncio.create_subprocess_exec(
        "pgrep", "-P", str(pid), stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL
    )
    out, _ = await proc.communicate()
    return [int(x) for x in out.split()]
