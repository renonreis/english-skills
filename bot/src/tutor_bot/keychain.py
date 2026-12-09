"""Reads the Gemini API key from the macOS login Keychain (spec 0004, AC-2).

The key lives in one generic password item (service `english-skills`, account
`gemini_api_key`) that `scripts/setup` stores. The bot runs
`/usr/bin/security` with no secret in its arguments or environment, and reads
the key from its stdout. Expected failures are values: a missing item is
`KeyMissing`, any other `security` failure is `KeychainError` with its text.
"""

import asyncio
from dataclasses import dataclass, field

SECURITY = "/usr/bin/security"
SERVICE = "english-skills"
ACCOUNT = "gemini_api_key"
# `security` exits with 44 when no item matches (errSecItemNotFound).
EXIT_NOT_FOUND = 44


@dataclass(frozen=True)
class KeyFound:
    """The key, kept out of every repr."""

    key: str = field(repr=False)


@dataclass(frozen=True)
class KeyMissing:
    """No Keychain item yet: setup has not stored a key."""


@dataclass(frozen=True)
class KeychainError:
    """`security` failed for another reason; the text names it."""

    text: str


KeyResult = KeyFound | KeyMissing | KeychainError


def interpret(returncode: int, stdout: bytes, stderr: bytes) -> KeyResult:
    """Turn one `security find-generic-password -w` run into a result (pure)."""
    if returncode == 0:
        key = stdout.decode(errors="replace").strip()
        return KeyFound(key) if key else KeyMissing()
    if returncode == EXIT_NOT_FOUND:
        return KeyMissing()
    text = stderr.decode(errors="replace").strip() or f"security exited with {returncode}"
    return KeychainError(text)


async def read_key() -> KeyResult:
    """Run `security` once and return the key, or why there is none."""
    try:
        proc = await asyncio.create_subprocess_exec(
            SECURITY,
            "find-generic-password",
            "-s",
            SERVICE,
            "-a",
            ACCOUNT,
            "-w",
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await proc.communicate()
    except OSError as e:
        return KeychainError(f"could not run {SECURITY}: {e.strerror or e}")
    return interpret(proc.returncode if proc.returncode is not None else -1, stdout, stderr)
