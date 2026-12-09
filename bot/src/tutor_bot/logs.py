"""Keeps the Gemini API key out of the log (spec 0004, AC-2).

`mask_secrets` is the pure rule; `KeyMask` is the loguru filter that applies
it to each record, with the key's value once the readiness check has read it.
"""

import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from loguru import Record

# Google API keys: `AIza` and 35 more characters.
GOOGLE_KEY_PATTERN = re.compile(r"AIza[0-9A-Za-z_-]{35}")
MASK = "[key]"


def mask_secrets(text: str, key: str | None) -> str:
    """The text with the known key and any Google key pattern replaced by `[key]` (pure)."""
    if key:
        text = text.replace(key, MASK)
    return GOOGLE_KEY_PATTERN.sub(MASK, text)


class KeyMask:
    """A loguru filter that masks the key in every record's message and exception text."""

    def __init__(self) -> None:
        self._key: str | None = None

    def __repr__(self) -> str:
        return "KeyMask()"

    def remember(self, key: str) -> None:
        """Mask this key's value from now on."""
        self._key = key

    def __call__(self, record: "Record") -> bool:
        record["message"] = mask_secrets(record["message"], self._key)
        exception = record.get("exception")
        if exception is not None and exception.value is not None:
            masked = mask_secrets(str(exception.value), self._key)
            if masked != str(exception.value):
                # The traceback text is built from the exception's args: replace them.
                exception.value.args = (masked,)
        return True
