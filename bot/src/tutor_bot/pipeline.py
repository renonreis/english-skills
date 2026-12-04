"""One conversation: the SmallWebRTC connection in, the Pipecat pipeline, audio out.

    mic -> Silero VAD + Smart Turn v3 -> Parakeet -> private Ollama chat -> markdown filter + Phonon -> speaker

Phonon runs on the same private Ollama; Kokoro replaces it with `TTS_ENGINE=kokoro`.

Barge in is Pipecat's default: speaking while the tutor talks stops it.
"""

import asyncio
import os
import time
from collections.abc import Callable, Coroutine
from typing import Any

from loguru import logger
from pipecat.audio.turn.smart_turn.base_smart_turn import SmartTurnParams
from pipecat.audio.turn.smart_turn.local_smart_turn_v3 import LocalSmartTurnAnalyzerV3
from pipecat.audio.vad.silero import SileroVADAnalyzer
from pipecat.audio.vad.vad_analyzer import VADParams
from pipecat.frames.frames import (
    BotStartedSpeakingFrame,
    BotStoppedSpeakingFrame,
    ErrorFrame,
    Frame,
    LLMRunFrame,
    LLMTextFrame,
    MetricsFrame,
    TranscriptionFrame,
    TTSAudioRawFrame,
    TTSSpeakFrame,
    UserStoppedSpeakingFrame,
    VADUserStartedSpeakingFrame,
    VADUserStoppedSpeakingFrame,
)
from pipecat.metrics.metrics import TurnMetricsData
from pipecat.observers.base_observer import BaseObserver, FramePushed
from pipecat.observers.user_bot_latency_observer import UserBotLatencyObserver
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.worker import PipelineParams, PipelineWorker
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.aggregators.llm_response_universal import (
    LLMContextAggregatorPair,
    LLMUserAggregatorParams,
)
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor
from pipecat.services.ollama.llm import OLLamaLLMService
from pipecat.services.whisper.stt import WhisperSTTServiceMLX
from pipecat.transports.base_transport import TransportParams
from pipecat.transports.smallwebrtc.connection import SmallWebRTCConnection
from pipecat.transports.smallwebrtc.transport import SmallWebRTCTransport
from pipecat.turns.user_stop import TurnAnalyzerUserTurnStopStrategy
from pipecat.turns.user_turn_strategies import UserTurnStrategies
from pipecat.workers.runner import WorkerRunner

from .config import SYSTEM_PROMPT, Config
from .speech import (
    WHISPER_P99_SECS,
    EarlyKokoroTTSService,
    ParakeetSTTService,
    PhononTTSService,
)

# Read aloud by the echo test: long enough to cover about 30 seconds of speech.
ECHO_TEST_TEXT = (
    "This is the echo test. Please stay quiet while I talk for about thirty seconds. "
    "I am checking whether the microphone hears my own voice through the speakers. "
    "If the echo cancellation works, the voice detector stays silent the whole time. "
    "Learning a language takes patience, curiosity, and a lot of small conversations. "
    "Every short chat builds the habit of thinking in English instead of translating. "
    "Mistakes are part of the process, and hearing the right version helps you remember it. "
    "Thank you for staying quiet. The echo test is almost finished now. That is all."
)

# How long after the tutor starts speaking a voice start counts as echo, not you.
ECHO_GRACE_SECS = 2.0


class EchoWatch(FrameProcessor):
    """Notices voice starts while the tutor speaks that never become words.

    Sits right after STT. A VAD start during bot speech with no transcript
    within ECHO_GRACE_SECS is reported to the window as `echo_suspected`.

    The echo test (spec 0001, AC-6) waits until the tutor is quiet, reads
    ECHO_TEST_TEXT aloud, counts every VAD start while it plays, and reports
    `echo_test_result`. A pause shorter than ECHO_GRACE_SECS between two
    sentences does not end the test.
    """

    def __init__(self, notify):
        super().__init__()
        self._notify = notify
        self._bot_speaking = False
        self._pending: float | None = None
        # idle -> waiting (tutor still talking) -> queued (text sent) -> running
        self._test = "idle"
        self._test_starts = 0
        self._finish: asyncio.Task | None = None

    async def start_echo_test(self) -> None:
        self._test_starts = 0
        if self._bot_speaking:
            self._test = "waiting"
        else:
            await self._speak_test_text()

    async def _speak_test_text(self) -> None:
        self._test = "queued"
        await self.push_frame(TTSSpeakFrame(ECHO_TEST_TEXT, append_to_context=False))

    async def _finish_later(self) -> None:
        await asyncio.sleep(ECHO_GRACE_SECS)
        self._test = "idle"
        logger.info(f"Echo test finished: {self._test_starts} voice starts")
        await self._notify({"type": "echo_test_result", "vad_starts": self._test_starts})

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)
        now = time.monotonic()
        if isinstance(frame, BotStartedSpeakingFrame):
            self._bot_speaking = True
            if self._finish is not None:
                self._finish.cancel()
                self._finish = None
            if self._test == "queued":
                self._test = "running"
                logger.info("Echo test started")
        elif isinstance(frame, BotStoppedSpeakingFrame):
            self._bot_speaking = False
            if self._test == "waiting":
                await self._speak_test_text()
            elif self._test == "running" and self._finish is None:
                self._finish = asyncio.create_task(self._finish_later())
        elif isinstance(frame, VADUserStartedSpeakingFrame):
            if self._test == "running":
                self._test_starts += 1
                logger.info("Echo test: voice start detected while the tutor spoke")
            elif self._bot_speaking:
                self._pending = now
        elif isinstance(frame, TranscriptionFrame) and frame.text.strip():
            self._pending = None
        if self._pending is not None and now - self._pending > ECHO_GRACE_SECS:
            self._pending = None
            logger.info("Echo suspected: voice start during tutor speech with no words")
            await self._notify({"type": "echo_suspected"})
        await self.push_frame(frame, direction)


class ModelErrorWatch(BaseObserver):
    """Calls on_error when the chat or the Phonon service reports an error.

    Both run on the private Ollama, so a failure may mean the server or a
    runner died: the callback restarts it and marks the models cold.
    """

    def __init__(self, services: dict, on_error: Callable[[], Coroutine[Any, Any, None]]):
        """services maps each watched service to its name in the log."""
        super().__init__()
        self._services = services
        self._on_error = on_error

    async def on_push_frame(self, data: FramePushed):
        if not data.first_push or not isinstance(data.frame, ErrorFrame):
            return
        name = self._services.get(data.source)
        if name is not None:
            logger.warning(f"{name} request failed: {data.frame.error}")
            asyncio.create_task(self._on_error())


def user_turn_strategies(config: Config) -> UserTurnStrategies:
    """Smart Turn v3 as the only stop strategy, with its wait set explicitly.

    The start strategies stay Pipecat's default (spec 0001, turn end revision).
    """
    analyzer = LocalSmartTurnAnalyzerV3(params=SmartTurnParams(stop_secs=config.smart_turn_stop_secs))
    return UserTurnStrategies(stop=[TurnAnalyzerUserTurnStopStrategy(turn_analyzer=analyzer)])


class TurnTimer(BaseObserver):
    """Logs when each stage of a turn finished, counted from the end of speech.

    The zero point is the last VAD stop before the turn ended, so the numbers
    add up to the latency budget in spec 0001 (minus the VAD stop silence).
    The line ends with what the recognizer heard since the previous line, so
    you can check that it keeps your mistakes, and see why a turn ended late.

    A turn is held when Smart Turn's last prediction after that VAD stop said
    the sentence was unfinished: it then ended on Smart Turn's silence wait,
    which pushes no prediction. Its line starts `Turn timing (held):`.

    A pause you resumed inside one turn (a VAD stop, then a VAD start before
    the turn ended) runs on the same clock as Smart Turn's wait; the line shows
    the longest one as `; longest pause X.XXs (N resumed)`. The user aggregator
    broadcasts each VAD event both ways, so only the downstream copy counts.
    """

    def __init__(self):
        super().__init__()
        self._turn: dict[str, float] | None = None
        self._complete: bool | None = None  # Smart Turn's last prediction
        self._heard: list[str] = []
        self._pause_start: float | None = None  # last VAD stop inside the turn
        self._pauses: list[float] = []  # resumed pauses since the previous line

    async def on_push_frame(self, data: FramePushed):
        if not data.first_push:
            return
        frame, now = data.frame, time.monotonic()
        spoken = frame if isinstance(frame, TranscriptionFrame) and frame.text.strip() else None
        if spoken is not None:
            # Every segment counts: a pause can split one turn into several.
            self._heard.append(spoken.text.strip())
        downstream = data.direction == FrameDirection.DOWNSTREAM
        if isinstance(frame, VADUserStartedSpeakingFrame):
            # Speech again before the turn ended: the silence was a pause.
            if downstream and self._pause_start is not None:
                self._pauses.append(now - self._pause_start)
                self._pause_start = None
            return
        if isinstance(frame, VADUserStoppedSpeakingFrame):
            if downstream:
                self._pause_start = now
            self._turn, self._complete = {"t0": now}, None
        elif self._turn is None:
            return
        elif isinstance(frame, MetricsFrame):
            for item in frame.data:
                if isinstance(item, TurnMetricsData):
                    self._complete = item.is_complete
        elif spoken is not None:
            self._turn.setdefault("stt_final" if spoken.finalized else "stt", now)
        elif isinstance(frame, UserStoppedSpeakingFrame):
            self._pause_start = None  # speech after the turn end is a new turn
            self._turn.setdefault("turn_end", now)
        elif isinstance(frame, LLMTextFrame):
            self._turn.setdefault("llm_first_text", now)
        elif isinstance(frame, TTSAudioRawFrame):
            self._turn.setdefault("tts_first_audio", now)
        elif isinstance(frame, BotStartedSpeakingFrame):
            turn, self._turn = self._turn, None
            turn["bot_speaking"] = now
            t0 = turn.pop("t0")
            stages = ", ".join(f"{k} +{v - t0:.2f}s" for k, v in sorted(turn.items(), key=lambda kv: kv[1]))
            heard, self._heard = " ".join(self._heard), []
            pauses, self._pauses, self._pause_start = self._pauses, [], None
            pause = f"; longest pause {max(pauses):.2f}s ({len(pauses)} resumed)" if pauses else ""
            label = "Turn timing (held):" if self._complete is False else "Turn timing:"
            logger.info(f'{label} {stages}{pause}; heard: "{heard}"')


async def run_session(
    connection: SmallWebRTCConnection,
    config: Config,
    ollama_url: str,
    on_model_error: Callable[[], Coroutine[Any, Any, None]],
) -> None:
    transport = SmallWebRTCTransport(
        webrtc_connection=connection,
        params=TransportParams(audio_in_enabled=True, audio_out_enabled=True),
    )

    if config.stt_engine == "parakeet":
        stt = ParakeetSTTService(repo=config.parakeet_repo)
    else:
        stt = WhisperSTTServiceMLX(
            settings=WhisperSTTServiceMLX.Settings(model=config.whisper_repo),
            ttfs_p99_latency=WHISPER_P99_SECS,
        )
    llm = OLLamaLLMService(
        base_url=ollama_url,
        settings=OLLamaLLMService.Settings(
            model=config.llm_model,
            system_instruction=SYSTEM_PROMPT,
            # Qwen 3.5 thinks for seconds before answering unless told not to
            # (measured 2026-12-02: 11 s with thinking, 0.44 s without).
            extra={"reasoning_effort": "none"},
        ),
    )
    # Both voices speak the first clause of each reply early (spec 0001, speaking early).
    if config.tts_engine == "phonon":
        assert config.tts_model is not None, "config.load() sets a Phonon model for the phonon engine"
        tts = PhononTTSService(base_url=ollama_url, model=config.tts_model, voice=config.tts_voice)
        watched = {llm: "Chat", tts: "Speech"}
    else:
        tts = EarlyKokoroTTSService(settings=EarlyKokoroTTSService.Settings(voice=config.tts_voice))
        watched = {llm: "Chat"}

    vad = SileroVADAnalyzer(
        params=VADParams(
            confidence=config.vad_confidence,
            start_secs=config.vad_start_secs,
            stop_secs=config.vad_stop_secs,
            min_volume=config.vad_min_volume,
        )
    )
    context = LLMContext()
    user_agg, assistant_agg = LLMContextAggregatorPair(
        context,
        user_params=LLMUserAggregatorParams(vad_analyzer=vad, user_turn_strategies=user_turn_strategies(config)),
    )

    worker: PipelineWorker | None = None

    async def notify(data: dict) -> None:
        if worker is not None:
            await worker.rtvi.send_server_message(data)

    echo = EchoWatch(notify)

    pipeline = Pipeline(
        [
            transport.input(),
            stt,
            echo,
            user_agg,
            llm,
            tts,
            transport.output(),
            assistant_agg,
        ]
    )

    latency = UserBotLatencyObserver()

    @latency.event_handler("on_latency_measured")
    async def on_latency(_observer, seconds: float):
        # Measured from the VAD stop; the silence before it (stop_secs) is added back.
        total = seconds + config.vad_stop_secs
        logger.info(f"Turn latency: {total:.2f}s from end of speech to first audio")

    worker = PipelineWorker(
        pipeline,
        params=PipelineParams(enable_metrics=True),
        observers=[latency, TurnTimer(), ModelErrorWatch(watched, on_model_error)],
    )

    @worker.rtvi.event_handler("on_client_ready")
    async def on_client_ready(_rtvi):
        # The probe summary reads the quiet Mac rule from this line (spec 0001).
        logger.info(f"Session started (load average {os.getloadavg()[0]:.1f})")
        context.add_message({"role": "user", "content": "Greet me in one short sentence and ask how my day is going."})
        await worker.queue_frames([LLMRunFrame()])

    @worker.rtvi.event_handler("on_client_message")
    async def on_client_message(_rtvi, message):
        if message.type == "echo_test":
            await echo.start_echo_test()

    @transport.event_handler("on_client_disconnected")
    async def on_client_disconnected(_transport, _client):
        logger.info("Client disconnected")
        await worker.cancel()

    runner = WorkerRunner(handle_sigint=False)
    await runner.add_workers(worker)
    await runner.run()
