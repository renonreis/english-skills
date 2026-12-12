"""What the bot needs before it can talk, and the state /health reports (spec 0004).

Each check reads the API key from the Keychain once and asks Google once
whether the model exists for that key (a GET that costs no tokens). The
result is cached for CHECK_TTL_SECS, pass or fail, so the window's 500 ms poll
causes at most one `security` run and one call every 5 s; every state but a
bad model or a broken Keychain recovers by itself on a later check. When the
window stores a new key it asks for a fresh check (spec 0008).
"""

import asyncio
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

import httpx
from loguru import logger

from . import keychain
from .config import Config

KEY_FIX = "scripts/setup --key"
CHECK_TTL_SECS = 5.0
CHECK_TIMEOUT_SECS = 5.0
QUOTA_HOLD_SECS = 60.0
MODEL_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}"

LOADING = {"status": "loading", "missing": [], "fix": None}
READY = {"status": "ready", "missing": [], "fix": None}


def health_body(missing: list[str], fix: str | None, status: str = "missing") -> dict:
    """A /health answer: ready when nothing is missing."""
    return READY if not missing else {"status": status, "missing": missing, "fix": fix}


def classify_check(status_code: int | None, body: str) -> tuple[list[str], str | None]:
    """What the model check's answer means for /health: (missing, fix) (pure).

    `status_code` is None when Google could not be reached or did not answer in time.
    """
    if status_code is None:
        return ["internet"], None
    if status_code == 200:
        return [], None
    if (
        (status_code == 400 and "API_KEY_INVALID" in body)
        or status_code == 401
        or (status_code == 403 and "PERMISSION_DENIED" in body)
    ):
        return ["gemini_key_invalid"], KEY_FIX
    if status_code == 404:
        return ["gemini_model"], None
    if status_code == 429:
        return ["gemini_quota"], None
    return ["gemini_down"], None


def quota_held(quota_until: float | None, now: float) -> bool:
    """Whether a free tier limit is still being waited out (pure)."""
    return quota_until is not None and now < quota_until


@dataclass
class Readiness:
    """The cached check, the quota hold, and the key while it is known."""

    result: dict | None = None
    checked_at: float = 0.0
    key: str | None = field(default=None, repr=False)
    quota_until: float | None = None
    remember_key: Callable[[str], None] = field(default=lambda _key: None, repr=False)
    # Counts the new keys, so a check that started before one is not cached.
    generation: int = 0
    _lock: asyncio.Lock = field(default_factory=asyncio.Lock, repr=False)

    def hold_quota(self, now: float | None = None) -> None:
        """A talk ended on a free tier limit: report it for QUOTA_HOLD_SECS."""
        self.quota_until = (time.monotonic() if now is None else now) + QUOTA_HOLD_SECS

    def forget(self) -> None:
        """A new key was stored: the next /health checks again instead of answering from the cache."""
        self.result = None
        self.key = None
        self.generation += 1


async def model_check(model: str, key: str) -> tuple[int | None, str]:
    """GET the model with the key in a header: (status code, body), or (None, why) when unreachable."""
    try:
        async with httpx.AsyncClient(timeout=CHECK_TIMEOUT_SECS) as client:
            r = await client.get(MODEL_URL.format(model=model), headers={"x-goog-api-key": key})
    except httpx.HTTPError as e:
        return None, type(e).__name__
    return r.status_code, r.text


async def check(
    config: Config,
    state: Readiness,
    now: float,
    read_key: Callable[[], Awaitable[keychain.KeyResult]] = keychain.read_key,
    call_google: Callable[[str, str], Awaitable[tuple[int | None, str]]] = model_check,
) -> dict:
    """One full check: read the key, ask Google, store and return the /health body."""
    found = await read_key()
    if isinstance(found, keychain.KeyMissing):
        state.key = None
        return health_body(["gemini_key"], KEY_FIX)
    if isinstance(found, keychain.KeychainError):
        logger.error(f"The Keychain could not be read: {found.text}")
        state.key = None
        return health_body(["keychain"], found.text, status="failed")
    state.remember_key(found.key)
    status_code, body = await call_google(config.gemini_model, found.key)
    missing, fix = classify_check(status_code, body)
    if missing == ["gemini_down"]:
        logger.warning(f"Gemini model check answered {status_code}: {body[:200]}")
    elif missing == ["internet"]:
        logger.info(f"Gemini is not reachable: {body}")
    if missing == ["gemini_quota"]:
        state.hold_quota(now)
    state.key = found.key if not missing else None
    return health_body(missing, fix)


async def health(config: Config, state: Readiness, now: float | None = None, **check_kwargs) -> dict:
    """The /health body: the quota hold first, else the cached check, else a new one.

    Only one check runs at a time; a poll that arrives meanwhile gets the
    previous result, or `loading` before the first.
    """
    now = time.monotonic() if now is None else now
    if quota_held(state.quota_until, now):
        return health_body(["gemini_quota"], None)
    if state.result is not None and now - state.checked_at < CHECK_TTL_SECS:
        return state.result
    if state._lock.locked():
        return state.result or LOADING
    async with state._lock:
        generation = state.generation
        result = await check(config, state, now, **check_kwargs)
        if generation != state.generation:
            # The key changed while this check ran: its answer is about the old one.
            state.key = None
            return LOADING
        state.result, state.checked_at = result, now
    if quota_held(state.quota_until, now):
        return health_body(["gemini_quota"], None)
    return result
