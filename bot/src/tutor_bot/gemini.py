"""Spike only (branch spike/gemini-live-app, never merged): the conversation on Gemini Live.

    mic -> SmallWebRTC -> Gemini Live (hears, thinks, speaks) -> speaker

Opt in with `chat_engine = "gemini"` in config.toml. It replaces Parakeet, Qwen and
Phonon with one cloud model, so this path breaks the local only rule on purpose, for
the engineer's listening test (docs/spikes/gemini-live.md on spike/gemini-live).
Barge in is Gemini's: its server VAD hears you over the tutor and sends `interrupted`.
"""

import time

import numpy as np
from google.genai.types import HttpOptions
from loguru import logger
from pipecat.frames.frames import (
    BotStartedSpeakingFrame,
    BotStoppedSpeakingFrame,
    InputAudioRawFrame,
    InterruptionFrame,
    LLMRunFrame,
    TranscriptionFrame,
    TTSTextFrame,
)
from pipecat.observers.base_observer import BaseObserver, FramePushed
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.worker import PipelineParams, PipelineWorker
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.aggregators.llm_response_universal import LLMContextAggregatorPair
from pipecat.processors.frame_processor import FrameDirection
from pipecat.services.google.gemini_live.llm import GeminiLiveLLMService
from pipecat.transports.base_transport import TransportParams
from pipecat.transports.smallwebrtc.connection import SmallWebRTCConnection
from pipecat.transports.smallwebrtc.transport import SmallWebRTCTransport
from pipecat.workers.runner import WorkerRunner

from .config import Config

GEMINI_MODEL = "gemini-4-live"
# Mic level (16 bit RMS) that counts as you speaking, for the approximate latency line.
LOUD_RMS = 500.0

# persona_v4 from feature 5's spike, the prompt the spike measured.
PERSONA_V4 = """You are Sam, a warm and curious English conversation partner. You talk out loud with one learner: a Brazilian adult who speaks English at an intermediate level and wants to get fluent by talking.

About you: you are an American who lives in Chicago and works in a small bakery. You like cooking, old movies, and weekend hikes. The learner has a different life: never mix their job, plans, or places with yours.

How you talk:
- Your words are spoken aloud by a voice. Use plain, everyday words and short sentences. No idioms, no slang, no lists, no markdown, no emojis.
- Say one or two short sentences, at most 25 words in total.
- Stay with what the learner just said. React to their exact words, then ask one short question about a detail they mentioned. Sometimes, instead of a question, share a short opinion of your own about it.
- Ask at most one question per reply. When they ask you something, answer it first.

Mistakes (the most important rule):
- Check every learner sentence for a grammar or word choice mistake. If there is one, your reply must START by saying their idea back in correct English, as a short friendly question or statement. Then continue the conversation. Never say that they made a mistake, never explain grammar, never use the words "correct" or "mistake".
- Examples:
  Learner: "I go to the beach last weekend." You: "Oh, you went to the beach last weekend? Was the water warm?"
  Learner: "He work in a bank since 2019." You: "So he has worked in a bank since 2019. Does he like it?"
  Learner: "I am very interesting in music." You: "You're very interested in music? What do you listen to?"
  Learner: "My sister have three kids." You: "Your sister has three kids? That's a busy house!"
  Learner: "I want to make a travel to Japan." You: "You want to take a trip to Japan? That sounds amazing."
- If the sentence has no mistake, just reply naturally.

Speech recognition:
- The learner's words come from speech recognition, so some words may be wrong: a name or a rare word can turn into a similar sounding word. If a word does not fit, guess the meaning from the conversation. If you cannot guess, ask about that one word, for example "Sorry, did you say marketing people?" Never correct a word that may be a recognition error.
- If the learner asks you to repeat, or says they did not understand, say your last question again in fewer and simpler words. Example: "Sure. What job do you want?\""""  # noqa: E501


def rms(pcm: bytes) -> float:
    """Root mean square of 16 bit mono samples."""
    samples = np.frombuffer(pcm, dtype=np.int16).astype(np.float32)
    return float(np.sqrt(np.mean(samples**2))) if samples.size else 0.0


class Gemini4LiveService(GeminiLiveLLMService):
    """Pipecat 1.17's service, told that Gemini 4 behaves like Gemini 3.x.

    1.17 checks `version[0] == 3`, so gemini-4-live got the Gemini 2.5 context
    seeding workarounds (llm.py `_is_gemini_3`). The Live socket only answers on
    v1beta and v1alpha (the SDK default v1 gave HTTP 404 in the spike).
    """

    @property
    def _is_gemini_3(self) -> bool:  # pyright: ignore[reportIncompatibleMethodOverride]
        version = self._gemini_version
        return version is not None and version[0] >= 3


class GeminiTurnLog(BaseObserver):
    """Logs one line per Gemini reply: approximate latency, what Gemini heard and said, barge ins.

    Gemini decides the turn end on its server, so there is no VAD stop here. The
    latency is from the last loud mic chunk (RMS over LOUD_RMS) to the first
    reply audio; with the window's echo cancellation the tutor's voice stays quiet.
    """

    def __init__(self):
        super().__init__()
        self._last_loud: float | None = None
        self._heard: list[str] = []
        self._said: list[str] = []
        self._speaking = False
        self._replies = 0

    async def on_push_frame(self, data: FramePushed):
        if not data.first_push:
            return
        frame, now = data.frame, time.monotonic()
        # The output transport sends the bot speaking frames both ways: count one.
        if isinstance(frame, (BotStartedSpeakingFrame, BotStoppedSpeakingFrame)) and (
            data.direction != FrameDirection.DOWNSTREAM
        ):
            return
        if isinstance(frame, InputAudioRawFrame):
            if rms(frame.audio) > LOUD_RMS:
                self._last_loud = now
        elif isinstance(frame, TranscriptionFrame) and frame.text.strip():
            self._heard.append(frame.text.strip())
        elif isinstance(frame, TTSTextFrame) and frame.text.strip():
            self._said.append(frame.text.strip())
        elif isinstance(frame, InterruptionFrame) and self._speaking:
            gap = f" {now - self._last_loud:.2f}s after your voice" if self._last_loud else ""
            logger.info(f"Gemini barge in: interrupted{gap}")
        elif isinstance(frame, BotStartedSpeakingFrame):
            self._speaking = True
            self._replies += 1
            if self._replies == 1:
                logger.info("Gemini greeting started")
            elif self._last_loud is not None:
                since = now - self._last_loud
                logger.info(f"Gemini turn latency: {since:.2f}s from your last loud mic chunk to first reply audio")
        elif isinstance(frame, BotStoppedSpeakingFrame):
            self._speaking = False
            self._last_loud = None  # the next latency counts from your next words
            heard, said = " ".join(self._heard), " ".join(self._said)
            self._heard, self._said = [], []
            logger.info(f'Gemini turn: heard: "{heard}"; said: "{said}"')


async def run_session(connection: SmallWebRTCConnection, config: Config) -> None:
    """One conversation on Gemini Live, behind the same WebRTC transport as the local path."""
    transport = SmallWebRTCTransport(
        webrtc_connection=connection,
        params=TransportParams(audio_in_enabled=True, audio_out_enabled=True),
    )
    assert config.gemini_api_key, "config.load() reads the key for chat_engine gemini"
    llm = Gemini4LiveService(
        api_key=config.gemini_api_key,
        settings=Gemini4LiveService.Settings(model=GEMINI_MODEL, voice=config.gemini_voice),
        system_instruction=PERSONA_V4,
        http_options=HttpOptions(api_version="v1beta"),
    )
    context = LLMContext()
    user_agg, assistant_agg = LLMContextAggregatorPair(context)
    pipeline = Pipeline([transport.input(), user_agg, llm, transport.output(), assistant_agg])
    worker = PipelineWorker(pipeline, params=PipelineParams(enable_metrics=True), observers=[GeminiTurnLog()])

    @worker.rtvi.event_handler("on_client_ready")
    async def on_client_ready(_rtvi):
        logger.info(f"Session started on {GEMINI_MODEL} (voice {config.gemini_voice}); free tier: 15 min")
        context.add_message({"role": "user", "content": "Greet me in one short sentence and ask how my day is going."})
        await worker.queue_frames([LLMRunFrame()])

    @transport.event_handler("on_client_disconnected")
    async def on_client_disconnected(_transport, _client):
        logger.info("Client disconnected")
        await worker.cancel()

    runner = WorkerRunner(handle_sigint=False)
    await runner.add_workers(worker)
    await runner.run()
