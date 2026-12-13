"""One conversation on Gemini Live (spec 0004).

    mic -> SmallWebRTC -> user aggregator -> Gemini Live (hears, thinks, speaks) -> speaker

Gemini decides the turns with its own voice activity detection: nothing local
starts, ends, or interrupts a turn. Barge in is Gemini's `interrupted` signal.
The observers below log each reply, watch for echo, and end a talk Gemini can
no longer carry; their decisions live in pure helpers tested by pytest.
"""

import asyncio
import secrets
import time
from collections.abc import Awaitable, Callable, Coroutine
from dataclasses import dataclass
from typing import Any

import numpy as np
from google.genai.types import HttpOptions, LiveServerMessage, ThinkingConfig, VoiceActivityType
from loguru import logger
from pipecat.frames.frames import (
    BotStartedSpeakingFrame,
    BotStoppedSpeakingFrame,
    ErrorFrame,
    Frame,
    InputAudioRawFrame,
    InterruptionFrame,
    LLMRunFrame,
    MetricsFrame,
    TranscriptionFrame,
    TTSAudioRawFrame,
    TTSTextFrame,
    UserStartedSpeakingFrame,
    UserStoppedSpeakingFrame,
)
from pipecat.metrics.metrics import LLMUsageMetricsData
from pipecat.observers.base_observer import BaseObserver, FramePushed
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.worker import PipelineParams, PipelineWorker
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.aggregators.llm_response_universal import (
    LLMContextAggregatorPair,
    LLMUserAggregatorParams,
)
from pipecat.processors.frame_processor import FrameDirection
from pipecat.services.google.gemini_live.llm import ContextWindowCompressionParams, GeminiLiveLLMService
from pipecat.transports.base_transport import TransportParams
from pipecat.transports.smallwebrtc.connection import SmallWebRTCConnection
from pipecat.transports.smallwebrtc.transport import SmallWebRTCTransport
from pipecat.turns.user_turn_strategies import ExternalUserTurnStrategies
from pipecat.workers.runner import WorkerRunner

from .config import Config
from .history import History, SessionMeta, SessionRecorder, utc_iso
from .persona import PERSONA_ID, persona_prompt
from .review import Reviews, talk_message
from .scenarios import FREE_TALK, Scenario
from .turns import TurnFeed
from .voices import VoiceChoice

# MINIMAL is set explicitly: Pipecat would otherwise force LOW. One constant to
# move back to LOW if verify finds the recasts worse (spec 0004, neutral).
GEMINI_THINKING_LEVEL = "MINIMAL"
# Mic loudness (RMS of 16 bit samples) that counts as you speaking, for the latency zero point.
LOUD_RMS = 500.0
# After Sam is cut off, how long to wait for your words before calling it echo (tuned in verify).
ECHO_GRACE_SECS = 3.0
# Between sending engine_error and cancelling the talk, so the message leaves the transport.
ENGINE_ERROR_FLUSH_SECS = 0.5
# A mic chunk normally leaves at once. A lossy upload can hold it for seconds and still get it through, so
# only past this is the socket to Gemini taken for stuck.
AUDIO_SEND_TIMEOUT_SECS = 10.0
# What a new session is sent again after a stuck one: at most this much unanswered mic audio, in these pieces,
# from a little before the first sound louder than QUIET_RMS to a little after the last.
REPLAY_SECS = 60.0
REPLAY_CHUNK_SECS = 0.5
REPLAY_LEAD_SECS = 0.5
REPLAY_TAIL_SECS = 1.0
QUIET_RMS = 200.0

ENGINE_ERROR_CODES = ("gemini_quota", "gemini_key_invalid", "internet", "gemini_voice", "gemini_error")
_QUOTA_WORDS = ("resource_exhausted", "quota", "rate limit")
_KEY_WORDS = ("api key", "api_key_invalid", "permission_denied", "unauthenticated")
# Google closes with 1007 and these words when it no longer offers the voice (spec 0009).
_VOICE_WORDS = "no matching speaker voice"
# The socket closed with no server reason (genai raises APIError 1006 for it).
_ABNORMAL_CLOSE = 1006


def rms(pcm: bytes) -> float:
    """Root mean square of 16 bit mono samples."""
    samples = np.frombuffer(pcm, dtype=np.int16).astype(np.float32)
    return float(np.sqrt(np.mean(samples**2))) if samples.size else 0.0


def speech_span(pcm: bytes, sample_rate: int) -> bytes:
    """Mono 16 bit audio cut to just before its first sound and just after its last; empty when all quiet (pure).

    Keeps a replay short: the quiet around your words would only be more to upload.
    """
    window = sample_rate // 10 * 2
    loud = [start for start in range(0, len(pcm), window) if rms(pcm[start : start + window]) > QUIET_RMS]
    if not loud:
        return b""
    begin = max(0, loud[0] - int(REPLAY_LEAD_SECS * sample_rate) * 2)
    return pcm[begin : loud[-1] + window + int(REPLAY_TAIL_SECS * sample_rate) * 2]


def activity_frame(message: LiveServerMessage) -> Frame | None:
    """The speaking frame a Gemini `voice_activity` message stands for, if any.

    ACTIVITY_START is you starting to speak and ACTIVITY_END you stopping.
    Neither is an interruption: Gemini's own `interrupted` signal does that.
    """
    activity = message.voice_activity
    kind = activity.voice_activity_type if activity else None
    if kind == VoiceActivityType.ACTIVITY_START:
        return UserStartedSpeakingFrame()
    if kind == VoiceActivityType.ACTIVITY_END:
        return UserStoppedSpeakingFrame()
    return None


def is_gemini_3_or_later(version: tuple[int, int] | None) -> bool:
    """Whether a model version behaves like Gemini 3.x (no 2.5 context seeding workarounds)."""
    return version is not None and version[0] >= 3


class Gemini4LiveService(GeminiLiveLLMService):
    """Pipecat 1.17's Gemini Live service with five changes (specs 0004 and 0009).

    - `_is_gemini_3` holds for every major version from 3 up, so gemini-4-live
      skips the Gemini 2.5 workarounds (1.17 checks `== 3`).
    - `voice_activity` messages (which 1.17 ignores) become UserStartedSpeaking
      and UserStoppedSpeaking frames pushed downstream, so the window's
      listening state still works.
    - A reconnect that carries a session resumption handle logs
      `Gemini session resumed`.
    - A mic chunk that cannot be sent in AUDIO_SEND_TIMEOUT_SECS drops the
      socket, so Pipecat reconnects. Left alone, the send may never return: the
      talk goes mute and the cancel queued behind it times out. That reconnect
      opens a new session, which Pipecat seeds with the talk so far, and which
      is then sent the mic audio since Gemini last ended a turn of yours.
    - A voice Google rejects ends the talk at once. A reconnect cannot help, and
      it would fail with another error ("session not found") that hides why.

    Check all five on every Pipecat upgrade.
    """

    _send_stalled = False  # the reconnect under way was caused by a stalled send
    _replay_pending = False  # the next session has not yet been sent the unanswered audio

    def __init__(self, *args: Any, **kwargs: Any):
        """Pipecat's service, plus the mic audio Gemini has not yet ended a turn on."""
        super().__init__(*args, **kwargs)
        self._unanswered = bytearray()

    @property
    def _is_gemini_3(self) -> bool:  # pyright: ignore[reportIncompatibleMethodOverride]
        return is_gemini_3_or_later(self._gemini_version)

    async def _handle_server_message(self, message: LiveServerMessage):
        frame = activity_frame(message)
        if frame is not None:
            await self.push_frame(frame)
        if isinstance(frame, UserStoppedSpeakingFrame) and not self._replay_pending:
            self._unanswered.clear()  # Gemini has your turn
        await super()._handle_server_message(message)

    async def _send_user_audio(self, frame):
        self._unanswered.extend(frame.audio)
        del self._unanswered[: -int(REPLAY_SECS * frame.sample_rate) * 2]
        if not self._replay_pending:
            await self._send_within_limit(frame)
        elif self._ready_for_realtime_input:  # until then the chunk waits in the buffer
            await self._replay(frame.sample_rate)

    async def _replay(self, sample_rate: int) -> None:
        """Send the new session what the stuck one may never have heard, in the order it was said."""
        self._replay_pending = False
        audio = speech_span(bytes(self._unanswered), sample_rate)
        logger.info(f"Sending Gemini {len(audio) / 2 / sample_rate:.1f}s of unanswered audio again")
        step = int(REPLAY_CHUNK_SECS * sample_rate) * 2
        for start in range(0, len(audio), step):
            chunk = InputAudioRawFrame(audio=audio[start : start + step], sample_rate=sample_rate, num_channels=1)
            if not await self._send_within_limit(chunk):
                return

    async def _send_within_limit(self, frame: InputAudioRawFrame) -> bool:
        """Send one chunk; False when the socket is stuck and has been dropped."""
        try:
            async with asyncio.timeout(AUDIO_SEND_TIMEOUT_SECS):
                await super()._send_user_audio(frame)
        except TimeoutError:
            self._drop_stalled_socket()
            return False
        return True

    async def _handle_connection_error(self, error: Exception) -> bool:
        if classify_engine_error(error) != "gemini_voice":
            return await super()._handle_connection_error(error)
        await self.push_error(error_msg="Gemini refused the voice", exception=error, force_treat_as_permanent=True)
        return False  # no reconnect

    def _drop_stalled_socket(self) -> None:
        """Abort the socket to Gemini; the receive loop sees it lost and reconnects."""
        logger.warning(f"Gemini audio send stalled for {AUDIO_SEND_TIMEOUT_SECS:g}s, dropping the connection")
        # No more audio until the new session is ready: Pipecat treats a send on a dead socket as fatal.
        self._ready_for_realtime_input = False
        self._send_stalled = self._replay_pending = True
        # A plain close would wait on the same stuck buffer. google-genai has no public handle on the socket.
        socket = getattr(self._session, "_ws", None)
        if socket is not None:
            socket.transport.abort()

    async def _reconnect(self):
        if self._send_stalled:
            # Gemini can still hold the stuck session, and refuses to resume it ("already connected", 1008).
            self._send_stalled = False
            self._session_resumption_handle = None
        resuming = self._session_resumption_handle is not None
        await super()._reconnect()
        if resuming:
            logger.info("Gemini session resumed")


def gemini_service(
    config: Config, api_key: str, scenario: Scenario = FREE_TALK, *, voice: VoiceChoice
) -> Gemini4LiveService:
    """The Gemini Live service with the session settings spec 0004 fixes, the scene, and the chosen voice."""
    return Gemini4LiveService(
        api_key=api_key,
        settings=Gemini4LiveService.Settings(
            model=config.gemini_model,
            voice=voice.voice,
            language=voice.language,
            thinking=ThinkingConfig(thinking_level=GEMINI_THINKING_LEVEL),  # pyright: ignore[reportArgumentType]
            context_window_compression=ContextWindowCompressionParams(
                enabled=True, trigger_tokens=config.context_trigger_tokens
            ),
        ),
        system_instruction=persona_prompt(scenario.scene, voice.language),
        # The SDK default v1 answers HTTP 404 on the Live socket.
        http_options=HttpOptions(api_version="v1beta"),
    )


def user_aggregator_params() -> LLMUserAggregatorParams:
    """No local VAD and external turn strategies: Gemini's frames are the only turn signals.

    Pipecat 1.17 replaces empty strategy lists with its defaults (a VAD and a
    transcription start, Smart Turn stop), which would start turns and
    interrupt Sam on a transcript. The external strategies adopt the
    UserStarted and UserStoppedSpeaking frames Gemini's activity sends and
    emit nothing of their own.
    """
    return LLMUserAggregatorParams(vad_analyzer=None, user_turn_strategies=ExternalUserTurnStrategies())


# The turn log


@dataclass
class Turn:
    """One of your turns, from Gemini's ACTIVITY_START to the first reply audio."""

    started: float
    zero: float | None = None  # last loud mic chunk inside the turn
    activity_end: float | None = None
    first_audio: float | None = None


def turn_timings(turn: Turn | None) -> tuple[float | None, float | None]:
    """(latency, Gemini's end of turn wait), both counted from the turn's zero point."""
    if turn is None or turn.zero is None:
        return None, None
    latency = turn.first_audio - turn.zero if turn.first_audio is not None else None
    wait = turn.activity_end - turn.zero if turn.activity_end is not None else None
    return latency, wait


def turn_line(latency: float | None, wait: float | None, tokens: int | None, heard: str, said: str) -> str:
    """The `Gemini turn:` log line for one reply."""
    timing = f"latency {latency:.2f}s" if latency is not None else "latency n/a"
    if wait is not None:
        timing += f" (activity_end +{wait:.2f}s)"
    context = f"context {tokens} tokens" if tokens is not None else "context n/a"
    return f'Gemini turn: {timing}; {context}; heard: "{heard}"; said: "{said}"'


class GeminiTurnLog(BaseObserver):
    """Logs one `Gemini turn:` line per reply, one `Gemini barge in:` line per interruption.

    Zero point: the last mic chunk louder than LOUD_RMS between the turn's
    UserStartedSpeaking and UserStoppedSpeaking (so echo or noise while Sam
    talks outside your turn cannot move it). Latency runs from there to the
    first reply audio pushed downstream after UserStoppedSpeaking.
    """

    def __init__(self):
        super().__init__()
        self._speaking_turn: Turn | None = None  # you are speaking
        self._answered_turn: Turn | None = None  # Sam is answering it
        self._tokens: int | None = None
        self._heard: list[str] = []
        self._said: list[str] = []
        self._bot_speaking = False
        self._greeted = False

    async def on_push_frame(self, data: FramePushed):
        if not data.first_push:
            return
        frame, now = data.frame, time.monotonic()
        downstream = data.direction == FrameDirection.DOWNSTREAM
        if isinstance(frame, InputAudioRawFrame):
            if self._speaking_turn is not None and rms(frame.audio) > LOUD_RMS:
                self._speaking_turn.zero = now
        elif isinstance(frame, UserStartedSpeakingFrame) and downstream:
            self._speaking_turn = Turn(started=now)
        elif isinstance(frame, UserStoppedSpeakingFrame) and downstream:
            if self._speaking_turn is not None:
                self._speaking_turn.activity_end = now
                self._answered_turn, self._speaking_turn = self._speaking_turn, None
        elif isinstance(frame, TTSAudioRawFrame) and downstream:
            turn = self._answered_turn
            if turn is not None and turn.first_audio is None:
                turn.first_audio = now
        elif isinstance(frame, MetricsFrame):
            for item in frame.data:
                if isinstance(item, LLMUsageMetricsData):
                    self._tokens = item.value.prompt_tokens
        elif isinstance(frame, TranscriptionFrame) and frame.text.strip():
            self._heard.append(frame.text.strip())
        elif isinstance(frame, TTSTextFrame) and frame.text.strip():
            self._said.append(frame.text.strip())
        elif isinstance(frame, InterruptionFrame) and downstream and self._bot_speaking:
            turn = self._speaking_turn
            since = f" {now - turn.started:.2f}s after your voice started" if turn else ""
            logger.info(f"Gemini barge in: interrupted{since}")
        elif isinstance(frame, BotStartedSpeakingFrame) and downstream:
            self._bot_speaking = True
            if not self._greeted:
                self._greeted = True
                logger.info("Gemini greeting started")
        elif isinstance(frame, BotStoppedSpeakingFrame) and downstream:
            self._bot_speaking = False
            self._log_reply()

    def _log_reply(self) -> None:
        turn, self._answered_turn = self._answered_turn, None
        heard, said = " ".join(self._heard), " ".join(self._said)
        self._heard, self._said = [], []
        if turn is None and not heard:
            return  # the greeting, or a reply with no turn of yours before it
        latency, wait = turn_timings(turn)
        logger.info(turn_line(latency, wait, self._tokens, heard, said))


# Echo


def echo_suspected(
    cut_at: float | None, turn_ended_at: float | None, now: float, grace: float = ECHO_GRACE_SECS
) -> bool:
    """Whether Sam was cut off, your turn ended more than `grace` ago, and no words of yours came (pure).

    The grace starts at the end of your turn, not at the cut: Gemini sends your
    transcript near the end of your turn, so a long barge in must not fire early.
    A transcript with text clears both times, so both being set means no words came.
    """
    return cut_at is not None and turn_ended_at is not None and now - turn_ended_at > grace


class EchoWatch(BaseObserver):
    """Sends `echo_suspected` when Sam is cut off and none of your words follow (spec 0005).

    An InterruptionFrame while Sam speaks marks the cut. The first
    UserStoppedSpeakingFrame after it marks the end of your turn, and the
    ECHO_GRACE_SECS window starts there. A transcript with text clears both.
    Sam's own voice reaching the mic would interrupt Sam without any words of
    yours. With no turn end after a cut, no notice is sent.
    """

    def __init__(self, notify: Callable[[dict], Coroutine[Any, Any, None]]):
        super().__init__()
        self._notify = notify
        self._bot_speaking = False
        self._cut_at: float | None = None
        self._turn_ended_at: float | None = None
        self._sending: asyncio.Task | None = None

    async def on_push_frame(self, data: FramePushed):
        if not data.first_push:
            return
        frame, now = data.frame, time.monotonic()
        downstream = data.direction == FrameDirection.DOWNSTREAM
        if isinstance(frame, BotStartedSpeakingFrame) and downstream:
            self._bot_speaking = True
        elif isinstance(frame, BotStoppedSpeakingFrame) and downstream:
            self._bot_speaking = False
        elif isinstance(frame, InterruptionFrame) and downstream and self._bot_speaking:
            self._cut_at, self._turn_ended_at = now, None
        elif isinstance(frame, UserStoppedSpeakingFrame) and downstream:
            if self._cut_at is not None and self._turn_ended_at is None:
                self._turn_ended_at = now
        elif isinstance(frame, TranscriptionFrame) and frame.text.strip():
            self._cut_at = self._turn_ended_at = None
        if echo_suspected(self._cut_at, self._turn_ended_at, now):
            self._cut_at = self._turn_ended_at = None
            logger.info("Echo suspected: Sam was cut off and no words of yours followed")
            self._sending = asyncio.create_task(self._notify({"type": "echo_suspected"}))


# Engine errors


def classify_engine_error(exception: BaseException | None) -> str:
    """The `engine_error` code for the exception that ended a talk (pure).

    Reads the close code and the text: a quota or rate limit is `gemini_quota`,
    a refused key `gemini_key_invalid`, a voice Google does not offer
    `gemini_voice`, a lost connection `internet`, anything else `gemini_error`.
    """
    if exception is None:
        return "gemini_error"
    text = f"{getattr(exception, 'status', '') or ''} {exception}".lower()
    if any(word in text for word in _QUOTA_WORDS):
        return "gemini_quota"
    if any(word in text for word in _KEY_WORDS):
        return "gemini_key_invalid"
    if _VOICE_WORDS in text:
        return "gemini_voice"
    if getattr(exception, "code", None) == _ABNORMAL_CLOSE:
        return "internet"
    if isinstance(exception, (OSError, TimeoutError, asyncio.TimeoutError)):
        return "internet"
    if type(exception).__name__ in ("ConnectionClosed", "ConnectionClosedError") and not getattr(
        exception, "rcvd", None
    ):
        return "internet"
    return "gemini_error"


class EngineErrorWatch(BaseObserver):
    """Ends a talk Gemini can no longer carry, telling the window why.

    On a fatal ErrorFrame from the Gemini service (Pipecat pushes one after 3
    failed reconnects in a row, or on a send error) it classifies the
    exception, stores a quota end for /health, sends `engine_error`, waits
    ENGINE_ERROR_FLUSH_SECS so the message leaves the transport, then cancels
    the talk (Pipecat's default error policy would keep it running).
    """

    def __init__(
        self,
        service: GeminiLiveLLMService,
        notify: Callable[[dict], Awaitable[None]],
        on_quota: Callable[[], None],
        cancel: Callable[[], Awaitable[None]],
    ):
        super().__init__()
        self._service = service
        self._notify = notify
        self._on_quota = on_quota
        self._cancel = cancel
        self._ending: asyncio.Task | None = None
        self.code: str | None = None  # the engine_error code sent, once the talk is ending

    async def on_push_frame(self, data: FramePushed):
        frame = data.frame
        if not data.first_push or not isinstance(frame, ErrorFrame) or self._ending is not None:
            return
        if data.source is not self._service or not gave_up(bool(frame.fatal), self._service.is_usable):
            return
        code = self.code = classify_engine_error(frame.exception)
        logger.warning(f"Gemini ended the talk ({code}): {frame.exception or frame.error}")
        self._ending = asyncio.create_task(self._end(code))

    async def _end(self, code: str) -> None:
        if code == "gemini_quota":
            self._on_quota()
        try:
            await self._notify({"type": "engine_error", "code": code})
            await asyncio.sleep(ENGINE_ERROR_FLUSH_SECS)
        finally:
            await self._cancel()


def gave_up(fatal: bool, service_usable: bool) -> bool:
    """Whether an error ends the talk: fatal, or the service marked itself unusable (pure)."""
    return fatal or not service_usable


# The session


async def run_session(
    connection: SmallWebRTCConnection,
    config: Config,
    api_key: str,
    on_quota: Callable[[], None],
    history: History | None = None,
    reviews: Reviews | None = None,
    scenario: Scenario = FREE_TALK,
    *,
    voice: VoiceChoice,
    on_ready: Callable[[], None] | None = None,
    on_gone: Callable[[], None] | None = None,
) -> None:
    """One talk on Gemini Live, behind the same WebRTC transport as before.

    Sam plays `scenario`'s part for the whole talk and opens it (spec 0010).
    It is saved when `history` is given, and reviewed when it ends when `reviews` is (spec 0011).
    `on_ready` is called once the window is in the talk: from then on there is something to save.
    `on_gone` is called once the talk is over for the window: what is left is closing Gemini and saving.
    """
    transport = SmallWebRTCTransport(
        webrtc_connection=connection,
        params=TransportParams(audio_in_enabled=True, audio_out_enabled=True),
    )
    llm = gemini_service(config, api_key, scenario, voice=voice)
    context = LLMContext()
    user_agg, assistant_agg = LLMContextAggregatorPair(context, user_params=user_aggregator_params())
    pipeline = Pipeline([transport.input(), user_agg, llm, transport.output(), assistant_agg])

    worker: PipelineWorker | None = None

    async def notify(data: dict) -> None:
        if worker is not None:
            await worker.rtvi.send_server_message(data)

    async def cancel() -> None:
        if on_gone is not None:
            on_gone()
        if worker is not None:
            await worker.cancel()

    engine_watch = EngineErrorWatch(llm, notify, on_quota, cancel)
    recorder = SessionRecorder(history) if history is not None else None
    feed = TurnFeed(notify)
    talk_id = secrets.token_hex(8)
    observers: list[BaseObserver] = [GeminiTurnLog(), EchoWatch(notify), engine_watch, feed]
    worker = PipelineWorker(
        pipeline,
        params=PipelineParams(enable_metrics=True, enable_usage_metrics=True),
        observers=[*observers, recorder] if recorder is not None else observers,
    )

    @worker.rtvi.event_handler("on_client_ready")
    async def on_client_ready(_rtvi):
        if on_ready is not None:
            on_ready()
        logger.info(
            f"Session started on {config.gemini_model} (voice {voice.voice}, {voice.language}, scenario {scenario.id})"
        )
        if reviews is not None:
            reviews.open(talk_id)
            await notify(talk_message(talk_id))
        if recorder is not None:
            await recorder.start(session_meta(config, time.time(), scenario, voice=voice))
        context.add_message({"role": "user", "content": scenario.opening})
        await worker.queue_frames([LLMRunFrame()])

    @transport.event_handler("on_client_disconnected")
    async def on_client_disconnected(_transport, _client):
        logger.info("Client disconnected")
        await cancel()

    runner = WorkerRunner(handle_sigint=False)
    await runner.add_workers(worker)
    try:
        await runner.run()
    finally:
        if recorder is not None:
            await recorder.finish(engine_watch.code or "stopped")
        if reviews is not None:  # after the recorder, so the saved turns the review links to are all there
            reviews.finish(talk_id, api_key, feed.turns(), recorder.session_id if recorder is not None else None)


def session_meta(config: Config, now: float, scenario: Scenario = FREE_TALK, *, voice: VoiceChoice) -> SessionMeta:
    """What a saved session records about this talk (spec 0006), with its scenario (spec 0010) (pure)."""
    return SessionMeta(
        started_at=utc_iso(now),
        scenario_id=scenario.id,
        scenario_name=scenario.name,
        model=config.gemini_model,
        voice=voice.voice,
        prompt=PERSONA_ID,
    )
