"""Speech services owned by the bot (spec 0001, latency update).

- ParakeetSTTService: Parakeet TDT on the GPU through parakeet-mlx. Pipecat's
  own Parakeet service calls NVIDIA's hosted API, so this one is local.
- FirstClauseAggregator and EarlyFirstChunkMixin: the tutor starts speaking
  at the first clause break of each reply, or after 6 words, instead of the
  first full stop; markdown never reaches the voice.
- PhononTTSService: Phonon on the bot's private Ollama, streamed as it is
  generated (spec 0001, speech model spike). EarlyKokoroTTSService is the
  fallback (`TTS_ENGINE=kokoro`).
"""

import asyncio
from collections.abc import AsyncGenerator, AsyncIterator, Callable
from concurrent.futures import ThreadPoolExecutor
from functools import cache

import httpx
import mlx.core as mx
import numpy as np
from loguru import logger
from pipecat.frames.frames import (
    ErrorFrame,
    Frame,
    LLMFullResponseStartFrame,
    TranscriptionFrame,
)
from pipecat.services.kokoro.tts import KokoroTTSService
from pipecat.services.settings import STTSettings, TTSSettings
from pipecat.services.stt_service import SegmentedSTTService
from pipecat.services.tts_service import TTSService
from pipecat.transcriptions.language import Language
from pipecat.utils.text.base_text_aggregator import Aggregation, TextType
from pipecat.utils.text.simple_text_aggregator import (
    SimpleTextAggregator,
    _LookaheadState,
)
from pipecat.utils.text.transforms import strip_markdown
from pipecat.utils.time import time_now_iso8601

PARAKEET_SAMPLE_RATE = 16000

# Worst case time from end of speech to the final transcript. Measured on the
# M4 (2026-12-02): 0.17 s for 5 s of speech, 0.66 s for 30 s, 1.0 s for 45 s.
PARAKEET_P99_SECS = 1.5

# Whisper turbo needs about 1.1 s warm, whatever the clip length.
WHISPER_P99_SECS = 2.5

# MLX keeps freed GPU buffers for reuse; cap that cache so the recognizer does
# not hold memory it no longer needs (spec 0001, AC-7).
MLX_CACHE_LIMIT_BYTES = 256 * 1024 * 1024

# Speaking early rule (spec 0001): the first chunk may end at one of these,
# when a space follows, so "1,000" and "10:30" never split.
CLAUSE_BREAKS = ",;:"
FIRST_CHUNK_MIN_WORDS = 2
FIRST_CHUNK_MIN_CHARS = 12
# With no clause break, the first chunk ends after this many words: Kokoro
# synthesizes a whole chunk before it plays any of it, about 65 ms per word.
FIRST_CHUNK_MAX_WORDS = 6

# Phonon streams 16 bit mono PCM at 24 kHz, the pipeline's output rate.
PHONON_SAMPLE_RATE = 24000
# Connecting to the private server on loopback is instant; synthesis of a
# sentence takes well under a second, so 30 s only catches a hung runner.
PHONON_TIMEOUT = httpx.Timeout(30.0, connect=2.0)


# MLX streams belong to the thread that created them: a model loaded on one
# thread fails on another ("There is no Stream(cpu, 1) in current thread").
# Every Parakeet call (load, warm up, transcribe) runs on this one thread.
_PARAKEET_THREAD = ThreadPoolExecutor(max_workers=1, thread_name_prefix="parakeet")


def on_parakeet_thread(fn: Callable, *args):
    """Run fn on the Parakeet thread and wait for its result (blocking)."""
    return _PARAKEET_THREAD.submit(fn, *args).result()


def warm_parakeet(repo: str) -> None:
    """Load Parakeet and run it once on silence, on the Parakeet thread (blocking)."""

    def warm():
        transcribe_parakeet(load_parakeet(repo), np.zeros(PARAKEET_SAMPLE_RATE, dtype=np.float32))

    on_parakeet_thread(warm)


def cap_mlx_cache() -> None:
    """Cap MLX's buffer cache. Call once, before any MLX model loads."""
    mx.set_cache_limit(MLX_CACHE_LIMIT_BYTES)


@cache
def load_parakeet(repo: str):
    """Load Parakeet in bfloat16 from the local Hugging Face cache, once per process."""
    from parakeet_mlx import from_pretrained

    return from_pretrained(repo, dtype=mx.bfloat16)


def transcribe_parakeet(model, audio: np.ndarray) -> str:
    """Transcribe float32 mono samples at 16 kHz and return the text."""
    from parakeet_mlx.audio import get_logmel

    if len(audio) < model.preprocessor_config.hop_length:
        return ""
    # Float32 in, as parakeet-mlx's own load_audio gives it; the model casts to bf16.
    mel = get_logmel(mx.array(audio, dtype=mx.float32), model.preprocessor_config)
    return model.generate(mel)[0].text.strip()


class ParakeetSTTService(SegmentedSTTService):
    """Transcribes each speech segment with Parakeet TDT, locally on the GPU.

    Yields one finalized TranscriptionFrame per segment and no interim frames.
    An empty result yields nothing, so a cough or a noise never reaches the
    chat model.
    """

    def __init__(self, *, repo: str, **kwargs):
        super().__init__(
            settings=STTSettings(model=repo, language=Language.EN),
            ttfs_p99_latency=PARAKEET_P99_SECS,
            **kwargs,
        )
        # Already loaded by readiness; this only fetches it from the cache.
        self._model = on_parakeet_thread(load_parakeet, repo)

    @property
    def wants_wav_segments(self) -> bool:
        """Receive segments as raw 16-bit PCM, which the model reads directly."""
        return False

    @property
    def segment_sample_rate(self) -> int:
        """Receive segments at 16 kHz, the rate Parakeet reads."""
        return PARAKEET_SAMPLE_RATE

    def can_generate_metrics(self) -> bool:
        return True

    async def run_stt(self, audio: bytes) -> AsyncGenerator[Frame, None]:
        await self.start_processing_metrics()
        samples = np.frombuffer(audio, dtype=np.int16).astype(np.float32) / 32768.0
        loop = asyncio.get_running_loop()
        text = await loop.run_in_executor(_PARAKEET_THREAD, transcribe_parakeet, self._model, samples)
        await self.stop_processing_metrics()
        if not text:
            logger.info("Parakeet heard no words in this segment")
            return
        logger.debug(f"Transcription: [{text}]")
        yield TranscriptionFrame(text, self._user_id, time_now_iso8601(), Language.EN)


class FirstClauseAggregator(SimpleTextAggregator):
    """Sentence aggregation, except the first chunk of a reply may end at a clause break.

    The first chunk ends at the first `,` `;` or `:` followed by a space, once
    it holds at least FIRST_CHUNK_MIN_WORDS words and FIRST_CHUNK_MIN_CHARS
    characters; else at the first whitespace after FIRST_CHUNK_MAX_WORDS
    complete words; else at the sentence end, whichever comes first. Every
    later chunk is a full sentence. `start_reply()` arms the rule again.
    """

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._first_chunk = True

    def start_reply(self) -> None:
        self._first_chunk = True

    def _clause_ready(self) -> bool:
        # The current char is the space after a clause break.
        if len(self._text) < 2 or not self._text[-1].isspace() or self._text[-2] not in CLAUSE_BREAKS:
            return False
        chunk = self._text[:-1].strip()
        return len(chunk.split()) >= FIRST_CHUNK_MIN_WORDS and len(chunk) >= FIRST_CHUNK_MIN_CHARS

    def _word_cap_reached(self) -> bool:
        # The current char is the first whitespace after the cap's last word.
        if not self._text or not self._text[-1].isspace() or self._text[:-1].rstrip() != self._text[:-1]:
            return False
        return len(self._text.split()) >= FIRST_CHUNK_MAX_WORDS

    async def aggregate(self, text: str) -> AsyncIterator[Aggregation]:
        if self._aggregation_type == TextType.TOKEN or not self._first_chunk:
            async for aggregation in super().aggregate(text):
                self._first_chunk = False
                yield aggregation
            return
        for i, char in enumerate(text):
            if not self._first_chunk:
                # The first chunk is out; the rest of this text is plain sentences.
                async for aggregation in super().aggregate(text[i:]):
                    yield aggregation
                return
            self._text += char
            if self._clause_ready() or self._word_cap_reached():
                chunk, self._text = self._text[:-1].strip(), ""
                self._lookahead_state = _LookaheadState.IDLE
                self._first_chunk = False
                yield Aggregation(text=chunk, type=TextType.SENTENCE)
                continue
            result = await self._check_sentence_with_lookahead(char)
            if result:
                self._first_chunk = False
                yield result

    async def handle_interruption(self):
        await super().handle_interruption()
        self._first_chunk = True

    async def reset(self):
        await super().reset()
        self._first_chunk = True


class EarlyFirstChunkMixin:
    """Installs the first clause aggregator and the markdown filter on a TTS service.

    List it before the Pipecat TTS class, so its `_handle_llm_response_start`
    runs first. Pipecat 1.17 has no parameter for a custom aggregator, so this
    replaces the private `_text_aggregator` after `__init__`. Check this class
    on every Pipecat upgrade (the version is pinned in the lockfile).
    """

    def __init__(self, **kwargs):
        # The model sometimes writes markdown ("**word**"); the voice would read the symbols.
        # (Pipecat 1.14 replaced MarkdownTextFilter with this transform.)
        # The TTS class listed after this mixin takes the arguments; pyright only sees object here.
        super().__init__(text_transforms=[("*", strip_markdown)], **kwargs)  # pyright: ignore[reportCallIssue]
        self._first_clause = FirstClauseAggregator(
            aggregation_type=self._text_aggregator.aggregation_type,
            language=self._text_aggregator.language,
        )
        self._text_aggregator = self._first_clause

    async def _handle_llm_response_start(self, frame: LLMFullResponseStartFrame):
        self._first_clause.start_reply()
        await super()._handle_llm_response_start(frame)  # pyright: ignore[reportAttributeAccessIssue]


class EarlyKokoroTTSService(EarlyFirstChunkMixin, KokoroTTSService):
    """Kokoro, the fallback voice (`TTS_ENGINE=kokoro`), with the speaking early rule."""


class PhononTTSService(EarlyFirstChunkMixin, TTSService):
    """Phonon on the private Ollama, played while it is generated (spec 0001).

    Each aggregated chunk goes to Ollama's `/v1/audio/speech` as one streamed
    request. Pipecat's OpenAITTSService is not used: its voice check sits
    inside `run_tts` and accepts only OpenAI's voice names.
    """

    def __init__(self, *, base_url: str, model: str, voice: str, **kwargs):
        """base_url is the private Ollama's OpenAI compatible root (`.../v1`)."""
        super().__init__(
            push_start_frame=True,
            push_stop_frames=True,
            sample_rate=PHONON_SAMPLE_RATE,
            settings=TTSSettings(model=model, voice=voice, language=None),
            **kwargs,
        )
        self._url = f"{base_url}/audio/speech"
        self._client = httpx.AsyncClient(timeout=PHONON_TIMEOUT)

    def can_generate_metrics(self) -> bool:
        return True

    async def run_tts(self, text: str, context_id: str) -> AsyncGenerator[Frame, None]:
        body = {
            "model": self._settings.model,
            "input": text,
            "voice": self._settings.voice,
            "response_format": "pcm",
        }
        played = False
        try:
            await self.start_tts_usage_metrics(text)
            # A keep alive connection may be dead after the server restarted:
            # one retry, and only before any audio has played.
            for attempt in (1, 2):
                try:
                    async with self._client.stream("POST", self._url, json=body) as r:
                        if r.status_code != 200:
                            detail = (await r.aread()).decode(errors="replace")[:200]
                            error = f"Phonon answered {r.status_code}: {detail}"
                            logger.error(error)
                            yield ErrorFrame(error=error)
                            return
                        async for frame in self._stream_audio_frames_from_iterator(
                            r.aiter_bytes(), in_sample_rate=PHONON_SAMPLE_RATE, context_id=context_id
                        ):
                            played = True
                            await self.stop_ttfb_metrics()
                            yield frame
                    return
                except httpx.TransportError as e:
                    if attempt == 1 and not played:
                        logger.warning(f"Phonon request failed ({e!r}); retrying once")
                        continue
                    error = f"Phonon request failed: {e!r}"
                    logger.error(error)
                    yield ErrorFrame(error=error)
                    return
        finally:
            await self.stop_ttfb_metrics()

    async def cleanup(self):
        await super().cleanup()
        await self._client.aclose()
