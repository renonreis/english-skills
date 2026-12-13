"""Sam's voice and accent: Google's preset voices and your saved pick (spec 0009).

A talk uses the voice saved in `voice.json`, else `gemini_voice` from
`config.toml`. The bot is the only writer of that file, and the list comes from
Google, asked with the key in a header. A bad file or a failed call never stops
a talk: expected failures are values. The rules are pure functions; the file
and the call stay in `VoiceSettings` and `VoiceCatalog`.
"""

import asyncio
import json
import os
import re
import tempfile
from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path

import httpx
from loguru import logger

from .config import is_voice_id
from .readiness import classify_check

# The accents offered: the English locales that both the Live API documents and the voice list has.
ACCENTS = ("en-US", "en-GB", "en-AU", "en-IN")
DEFAULT_ACCENT = "en-US"
NAME_LIMIT = 80
VOICES_URL = "https://generativelanguage.googleapis.com/v1beta/voices"
LIST_TIMEOUT_SECS = 10.0
PAGE_SIZE = 1000
PAGE_LIMIT = 5
_DIGITS = re.compile(r"(\d+)")


@dataclass(frozen=True)
class VoiceChoice:
    """The voice a talk uses: Google's id, its accent's locale, and the name Google shows."""

    voice: str
    language: str
    name: str


@dataclass(frozen=True)
class Voice:
    """One preset voice as the window lists it."""

    id: str
    name: str
    language: str
    accent: str
    gender: str
    pitch: str
    description: str


def language_for(voice_id: str) -> str:
    """The locale a voice id names by its prefix, such as en-gb-, else American (pure)."""
    lowered = voice_id.lower()
    return next((accent for accent in ACCENTS if lowered.startswith(f"{accent.lower()}-")), DEFAULT_ACCENT)


def default_choice(voice_id: str) -> VoiceChoice:
    """The choice when nothing is saved: the voice from `config.toml` (pure).

    A studio voice's id is its name in lower case; a library id is shown as it is.
    """
    name = voice_id if "-" in voice_id else voice_id[:1].upper() + voice_id[1:]
    return VoiceChoice(voice=voice_id, language=language_for(voice_id), name=name[:NAME_LIMIT])


def parse_choice(text: str) -> VoiceChoice | None:
    """The choice a `voice.json` holds, or None when any field breaks its rule (pure)."""
    try:
        data = json.loads(text)
    except (ValueError, RecursionError):
        return None
    if not isinstance(data, dict):
        return None
    voice, language, name = data.get("voice"), data.get("language"), data.get("name")
    if not isinstance(voice, str) or not is_voice_id(voice):
        return None
    if not isinstance(language, str) or language not in ACCENTS:
        return None
    if not isinstance(name, str) or not 1 <= len(name) <= NAME_LIMIT:
        return None
    return VoiceChoice(voice=voice, language=language, name=name)


def resolve_choice(saved: VoiceChoice | None, config_voice: str) -> VoiceChoice:
    """Your saved pick, else `gemini_voice` from `config.toml` (pure)."""
    return saved if saved is not None else default_choice(config_voice)


def save_choice(path: Path, choice: VoiceChoice) -> str | None:
    """Write the choice to a temporary file and rename it over `path`; the error text, or None when saved."""
    temporary: str | None = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", dir=path.parent, prefix=f".{path.name}.", suffix=".tmp", delete=False
        ) as file:
            temporary = file.name
            json.dump(asdict(choice), file)
        os.replace(temporary, path)
    except OSError as e:
        if temporary is not None:
            Path(temporary).unlink(missing_ok=True)
        return e.strerror or str(e)
    return None


@dataclass
class VoiceSettings:
    """Reads and writes your pick; it remembers only which problem it already warned about."""

    path: Path
    config_voice: str
    _warned: str | None = field(default=None, repr=False)

    def current(self) -> VoiceChoice:
        """The choice for the next talk; a bad file logs one warning and gives the default."""
        saved, problem = self._read()
        if problem is not None and problem != self._warned:
            logger.warning(f"Using the default voice: {self.path.name} {problem}")
        self._warned = problem
        return resolve_choice(saved, self.config_voice)

    def _read(self) -> tuple[VoiceChoice | None, str | None]:
        try:
            text = self.path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return None, None
        except (OSError, UnicodeError) as e:
            return None, f"cannot be read ({type(e).__name__})"
        choice = parse_choice(text)
        return choice, None if choice else "is not a valid voice choice"

    def save(self, choice: VoiceChoice) -> bool:
        """Keep the choice for the talks to come; False, and a log line, when the file cannot be written."""
        error = save_choice(self.path, choice)
        if error is not None:
            logger.error(f"Could not save {self.path.name}: {error}")
        return error is None


# The list


def natural_key(name: str) -> list[tuple[int, str]]:
    """Sorts names without case, with "Tutor 2" before "Tutor 10" (pure)."""
    return [(int(part), "") if part.isdecimal() else (-1, part) for part in _DIGITS.split(name.casefold())]


def parse_voices(payload: object) -> list[Voice]:
    """Google's voice list as the window shows it (pure).

    Studio voices (an id with no hyphen) come first, then voices Google marks
    for conversation, then the rest, each group by name. An entry with no id, a
    bad id, or another language is skipped.
    """
    entries = payload.get("voices") if isinstance(payload, dict) else None
    if not isinstance(entries, list):
        return []
    ranked: dict[str, tuple[int, list[tuple[int, str]], Voice]] = {}
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        voice_id, language = entry.get("id"), entry.get("language_code")
        if not isinstance(voice_id, str) or not is_voice_id(voice_id) or language not in ACCENTS:
            continue
        text = {
            key: value if isinstance(value := entry.get(key), str) else ""
            for key in ("display_name", "accent", "gender", "pitch", "description", "context")
        }
        voice = Voice(
            id=voice_id,
            name=(text["display_name"] or voice_id)[:NAME_LIMIT],
            language=str(language),
            accent=text["accent"],
            gender=text["gender"],
            pitch=text["pitch"],
            description=text["description"],
        )
        group = 0 if "-" not in voice_id else 1 if "Conversational" in text["context"] else 2
        ranked[voice_id] = (group, natural_key(voice.name), voice)
    return [voice for _group, _name, voice in sorted(ranked.values(), key=lambda item: item[:2])]


def find_voice(voices: list[Voice], voice_id: str) -> Voice | None:
    """The listed voice with this id, compared without case as Google does (pure)."""
    wanted = voice_id.casefold()
    return next((voice for voice in voices if voice.id.casefold() == wanted), None)


def list_failure(status_code: int | None, body: str) -> str:
    """The `/health` code for a voice list call that did not give a list (pure)."""
    if status_code in (200, 404):
        return "gemini_down"
    return classify_check(status_code, body)[0][0]


async def voices_page(key: str, language: str, page_token: str | None) -> tuple[int | None, str]:
    """GET one page of Google's preset voices, the key in a header: (status, body), or (None, why)."""
    params = {"type": "prebuilt", "language_code": language, "page_size": str(PAGE_SIZE)}
    if page_token:
        params["page_token"] = page_token
    try:
        async with httpx.AsyncClient(timeout=LIST_TIMEOUT_SECS) as client:
            r = await client.get(VOICES_URL, params=params, headers={"x-goog-api-key": key})
    except httpx.HTTPError as e:
        return None, type(e).__name__
    return r.status_code, r.text


Fetch = Callable[[str, str, str | None], Awaitable[tuple[int | None, str]]]


async def fetch_voices(key: str, fetch: Fetch = voices_page) -> list[Voice] | str:
    """Every preset voice of the four accents, or the `/health` code saying why there is no list."""
    entries: list = []
    for language in ACCENTS:
        token: str | None = None
        for _page in range(PAGE_LIMIT):
            status_code, body = await fetch(key, language, token)
            payload = None
            if status_code == 200:
                try:
                    payload = json.loads(body)
                except ValueError:
                    pass
            if not isinstance(payload, dict) or not isinstance(payload.get("voices", []), list):
                logger.warning(f"Gemini voice list for {language} answered {status_code}: {body[:200]}")
                return list_failure(status_code, body)
            entries.extend(payload.get("voices", []))
            token = payload.get("next_page_token") or None
            if token is None:
                break
    voices = parse_voices({"voices": entries})
    if not voices:
        logger.warning(f"Gemini voice list held no usable voice in {len(entries)} entries")
        return "gemini_down"
    return voices


@dataclass
class VoiceCatalog:
    """Google's list, kept until the bot quits; only a good answer is kept, and one call runs at a time."""

    fetch: Fetch = voices_page
    voices: list[Voice] | None = None
    _lock: asyncio.Lock = field(default_factory=asyncio.Lock, repr=False)

    async def load(self, key: str) -> list[Voice] | str:
        """The kept list, else a new call; the `/health` code when that call fails."""
        async with self._lock:
            if self.voices is not None:
                return self.voices
            found = await fetch_voices(key, self.fetch)
            if not isinstance(found, str):
                self.voices = found
            return found
