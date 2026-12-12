"""The Gemini engine's pure rules and its service settings (spec 0004)."""

import asyncio
import json
import socket
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from google.genai.errors import APIError
from google.genai.types import LiveServerMessage, VoiceActivity, VoiceActivityType
from pipecat.frames.frames import (
    BotStartedSpeakingFrame,
    InputAudioRawFrame,
    InterruptionFrame,
    TranscriptionFrame,
    UserStartedSpeakingFrame,
    UserStoppedSpeakingFrame,
)
from pipecat.observers.base_observer import FramePushed
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.aggregators.llm_response_universal import LLMContextAggregatorPair
from pipecat.processors.frame_processor import FrameDirection
from pipecat.tests.utils import run_test
from websockets.asyncio.client import connect
from websockets.asyncio.server import serve

from tutor_bot import gemini
from tutor_bot.config import Config
from tutor_bot.persona import PERSONA_V5
from tutor_bot.voices import VoiceChoice, default_choice

SAMPLES = json.loads((Path(__file__).parent / "data" / "engine_errors.json").read_text())["samples"]


def activity(kind: VoiceActivityType | None) -> LiveServerMessage:
    return LiveServerMessage(voice_activity=VoiceActivity(voice_activity_type=kind) if kind else None)


def test_activity_frame():
    assert isinstance(gemini.activity_frame(activity(VoiceActivityType.ACTIVITY_START)), UserStartedSpeakingFrame)
    assert isinstance(gemini.activity_frame(activity(VoiceActivityType.ACTIVITY_END)), UserStoppedSpeakingFrame)
    assert gemini.activity_frame(activity(VoiceActivityType.TYPE_UNSPECIFIED)) is None
    assert gemini.activity_frame(activity(None)) is None


@pytest.mark.parametrize(
    ("version", "expected"),
    [((4, 0), True), ((3, 8), True), ((3, 0), True), ((10, 1), True), ((2, 5), False), (None, False)],
)
def test_is_gemini_3_or_later(version, expected):
    assert gemini.is_gemini_3_or_later(version) is expected


def test_service_settings():
    config = Config(port=1, token="t", context_trigger_tokens=9000)
    service = gemini.gemini_service(config, "k", voice=default_choice("Puck"))
    settings = service._settings
    assert settings.model == "gemini-4-live"
    assert settings.voice == "Puck"
    assert settings.language == "en-US"
    assert settings.system_instruction == PERSONA_V5
    assert settings.vad is None  # server VAD with Google's defaults
    thinking = service._resolved_thinking_config()
    assert thinking is not None and thinking.thinking_level == "MINIMAL"
    compression = settings.context_window_compression
    assert compression.enabled and compression.trigger_tokens == 9000  # pyright: ignore[reportAttributeAccessIssue]
    assert service._is_gemini_3


def test_service_speaks_with_the_chosen_voice_and_accent():
    choice = VoiceChoice("en-gb-tutor-1", "en-GB", "Tutor 1")
    settings = gemini.gemini_service(Config(port=1, token="t"), "k", voice=choice)._settings
    assert (settings.voice, settings.language) == ("en-gb-tutor-1", "en-GB")
    instruction = settings.system_instruction
    assert isinstance(instruction, str)
    assert "a British person who lives in London" in instruction and "Chicago" not in instruction


def test_rms():
    assert gemini.rms(b"") == 0.0
    assert gemini.rms(np.full(160, 1000, dtype=np.int16).tobytes()) == pytest.approx(1000.0)


def test_turn_timings():
    assert gemini.turn_timings(None) == (None, None)
    assert gemini.turn_timings(gemini.Turn(started=0.0)) == (None, None)  # no loud chunk
    turn = gemini.Turn(started=0.0, zero=1.0, activity_end=2.08, first_audio=2.12)
    latency, wait = gemini.turn_timings(turn)
    assert latency == pytest.approx(1.12) and wait == pytest.approx(1.08)
    assert gemini.turn_timings(gemini.Turn(started=0.0, zero=1.0, activity_end=1.5)) == (None, pytest.approx(0.5))


def test_turn_line():
    assert gemini.turn_line(1.12, 1.08, 5210, "I go home", "You went home?") == (
        "Gemini turn: latency 1.12s (activity_end +1.08s); context 5210 tokens; "
        'heard: "I go home"; said: "You went home?"'
    )
    assert gemini.turn_line(None, None, None, "", "Hi") == (
        'Gemini turn: latency n/a; context n/a; heard: ""; said: "Hi"'
    )


def test_echo_suspected():
    assert not gemini.echo_suspected(None, None, 100.0)
    assert not gemini.echo_suspected(10.0, None, 100.0)  # no turn end after the cut: no notice
    assert not gemini.echo_suspected(None, 10.5, 100.0)
    assert not gemini.echo_suspected(10.0, 10.5, 13.5)
    assert gemini.echo_suspected(10.0, 10.5, 13.51)
    assert gemini.echo_suspected(10.0, 10.5, 11.1, grace=0.5)


def test_echo_suspected_incident_of_2026_12_09():
    """Sam cut at 10:02:44.35, the old notice at 10:02:47.36, your words only later (spec 0005 AC-8)."""
    cut, turn_end, old_notice, words = 44.35, 46.0, 47.36, 48.0
    assert old_notice - cut > gemini.ECHO_GRACE_SECS  # the old rule fired here
    assert words - cut > gemini.ECHO_GRACE_SECS  # your transcript came more than 3 s after the cut
    assert words - turn_end <= gemini.ECHO_GRACE_SECS  # but within 3 s of your turn's end
    assert not gemini.echo_suspected(cut, turn_end, old_notice)
    assert not gemini.echo_suspected(cut, turn_end, words)


def run_echo_watch(monkeypatch, steps):
    """Feed `(time, frame)` steps to an EchoWatch and return how many echo notices it sent."""
    sent: list[dict] = []

    async def notify(message: dict) -> None:
        sent.append(message)

    clock = {"now": 0.0}
    monkeypatch.setattr(gemini.time, "monotonic", lambda: clock["now"])

    async def drive() -> None:
        watch = gemini.EchoWatch(notify)
        for at, frame in steps:
            clock["now"] = at
            no_processor: Any = None  # the watch reads only the frame, its direction, and first_push
            await watch.on_push_frame(
                FramePushed(
                    source=no_processor,
                    destination=no_processor,
                    frame=frame,
                    direction=FrameDirection.DOWNSTREAM,
                    timestamp=0,
                )
            )
        await asyncio.sleep(0)  # let the notice task run

    asyncio.run(drive())
    return len(sent)


def words(text: str = "I was telling you about my weekend") -> TranscriptionFrame:
    return TranscriptionFrame(text=text, user_id="", timestamp="")


def test_echo_watch_stays_quiet_on_a_long_barge_in(monkeypatch):
    steps = [
        (0.0, BotStartedSpeakingFrame()),
        (44.35, InterruptionFrame()),
        (46.0, UserStoppedSpeakingFrame()),
        (47.36, UserStartedSpeakingFrame()),  # where the old rule fired
        (48.0, words()),
        (70.0, UserStartedSpeakingFrame()),
    ]
    assert run_echo_watch(monkeypatch, steps) == 0


def test_echo_watch_fires_when_no_words_follow_the_end_of_your_turn(monkeypatch):
    steps = [
        (0.0, BotStartedSpeakingFrame()),
        (10.0, InterruptionFrame()),
        (10.5, UserStoppedSpeakingFrame()),
        (13.6, UserStartedSpeakingFrame()),
    ]
    assert run_echo_watch(monkeypatch, steps) == 1


def test_echo_watch_sends_nothing_without_a_turn_end(monkeypatch):
    steps = [(0.0, BotStartedSpeakingFrame()), (10.0, InterruptionFrame()), (100.0, UserStartedSpeakingFrame())]
    assert run_echo_watch(monkeypatch, steps) == 0


@pytest.mark.parametrize("sample", SAMPLES, ids=[f"{s['code']}-{s['expected']}" for s in SAMPLES])
def test_classify_engine_error_samples(sample):
    error = APIError(sample["code"], {"error": {"message": sample["reason"]}})
    assert gemini.classify_engine_error(error) == sample["expected"]


@pytest.mark.parametrize(
    ("exception", "expected"),
    [
        (None, "gemini_error"),
        (OSError("Network is unreachable"), "internet"),
        (socket.gaierror(8, "nodename nor servname provided"), "internet"),
        (TimeoutError(), "internet"),
        (RuntimeError("something odd"), "gemini_error"),
    ],
)
def test_classify_engine_error_plain_exceptions(exception, expected):
    assert gemini.classify_engine_error(exception) == expected


def test_gave_up():
    assert gemini.gave_up(fatal=True, service_usable=True)
    assert gemini.gave_up(fatal=False, service_usable=False)
    assert not gemini.gave_up(fatal=False, service_usable=True)


def test_aggregator_adopts_gemini_turns_and_starts_none_of_its_own():
    """One turn through the user aggregator: exactly one Started and one Stopped come out.

    A transcript alone must not open a turn or interrupt Sam: Gemini decides turns.
    """
    user_agg, _ = LLMContextAggregatorPair(LLMContext(), user_params=gemini.user_aggregator_params())
    frames_to_send = [
        UserStartedSpeakingFrame(),
        TranscriptionFrame(text="I go to the beach", user_id="", timestamp=""),
        UserStoppedSpeakingFrame(),
    ]
    down, _up = asyncio.run(run_test(user_agg, frames_to_send=frames_to_send, expected_down_frames=None))
    assert sum(isinstance(f, UserStartedSpeakingFrame) for f in down) == 1
    assert sum(isinstance(f, UserStoppedSpeakingFrame) for f in down) == 1
    assert not any(isinstance(f, InterruptionFrame) for f in down)


def test_a_transcript_alone_opens_no_turn():
    user_agg, _ = LLMContextAggregatorPair(LLMContext(), user_params=gemini.user_aggregator_params())
    frames_to_send = [TranscriptionFrame(text="hello there", user_id="", timestamp="")]
    down, up = asyncio.run(run_test(user_agg, frames_to_send=frames_to_send, expected_down_frames=None))
    turn_frames = (UserStartedSpeakingFrame, UserStoppedSpeakingFrame, InterruptionFrame)
    assert not any(isinstance(f, turn_frames) for f in [*down, *up])


def tone(seconds: float, level: int) -> bytes:
    """A constant signal at 16 kHz mono, so its RMS is its level."""
    return np.full(int(16000 * seconds), level, dtype=np.int16).tobytes()


def mic(pcm: bytes) -> InputAudioRawFrame:
    return InputAudioRawFrame(audio=pcm, sample_rate=16000, num_channels=1)


def test_a_replay_leaves_out_the_quiet_around_the_speech():
    quiet, speech = tone(2, 20), tone(1, 3000)
    cut = tone(0.5, 20) + speech + tone(1, 20)
    assert gemini.speech_span(quiet + speech + quiet, 16000) == cut
    assert gemini.speech_span(speech, 16000) == speech
    assert gemini.speech_span(quiet, 16000) == b""


def test_a_stuck_audio_send_drops_the_socket_and_the_next_session_hears_it_all(monkeypatch):
    monkeypatch.setattr(gemini, "AUDIO_SEND_TIMEOUT_SECS", 0.2)
    resumed_with = []

    async def reconnect(self):
        resumed_with.append(self._session_resumption_handle)

    monkeypatch.setattr(gemini.GeminiLiveLLMService, "_reconnect", reconnect)
    service = gemini.gemini_service(Config(port=1, token="t"), "k", voice=default_choice("Kore"))
    stuck_on, during, after = tone(0.5, 3000), tone(0.5, 4000), tone(0.5, 5000)

    async def drive():
        release = asyncio.Event()

        async def never_reads(server_socket):
            server_socket.transport.pause_reading()
            await release.wait()
            server_socket.transport.abort()

        async with serve(never_reads, "127.0.0.1", 0, compression=None) as server:
            port = next(iter(server.sockets)).getsockname()[1]
            client = await connect(f"ws://127.0.0.1:{port}", compression=None)
            sends, heard = [], bytearray()

            class StalledSession:
                _ws = client

                async def send_realtime_input(self, **_kwargs):
                    sends.append(1)
                    # Far more than the kernel buffers hold, so drain() cannot finish.
                    await client.send(bytes(32 * 1024 * 1024))

            class NewSession:
                async def send_realtime_input(self, audio):
                    heard.extend(audio.data)

            service._session = StalledSession()  # pyright: ignore[reportAttributeAccessIssue]
            service._ready_for_realtime_input = True
            try:
                await asyncio.wait_for(service._send_user_audio(mic(stuck_on)), 2)
                await asyncio.wait_for(client.wait_closed(), 2)
                await service._send_user_audio(mic(during))  # nothing more goes to the dead socket
                # The stuck session cannot be resumed; a later, ordinary drop still resumes.
                service._session_resumption_handle = "stuck"
                await service._reconnect()
                service._session_resumption_handle = "healthy"
                await service._reconnect()
                service._session = NewSession()  # pyright: ignore[reportAttributeAccessIssue]
                service._ready_for_realtime_input = True
                await service._send_user_audio(mic(after))
            finally:  # or a failure would leave both ends open and the test would hang
                release.set()
                client.transport.abort()
            return len(sends), bytes(heard)

    sends, heard = asyncio.run(drive())
    assert sends == 1
    assert heard == stuck_on + during + after
    assert resumed_with == [None, "healthy"]


def test_audio_gemini_has_ended_your_turn_on_is_not_kept(monkeypatch):
    service = gemini.gemini_service(Config(port=1, token="t"), "k", voice=default_choice("Kore"))

    async def ignore(*_args, **_kwargs):
        pass

    monkeypatch.setattr(gemini.GeminiLiveLLMService, "_handle_server_message", ignore)
    monkeypatch.setattr(service, "push_frame", ignore)
    ended = LiveServerMessage(voice_activity=VoiceActivity(voice_activity_type=VoiceActivityType.ACTIVITY_END))

    async def drive():
        await service._send_user_audio(mic(tone(0.5, 3000)))  # no session yet: only kept
        await service._handle_server_message(ended)

    asyncio.run(drive())
    assert not service._unanswered


@pytest.mark.parametrize(
    ("reason", "retries"),
    [("No matching speaker voice found for name: nosuchvoice and language: en-US", False), ("Internal error.", True)],
)
def test_a_rejected_voice_ends_the_talk_without_a_reconnect(reason, retries, monkeypatch):
    service = gemini.gemini_service(Config(port=1, token="t"), "k", voice=default_choice("Kore"))
    pushed: list[dict[str, Any]] = []

    async def push_error(**kwargs):
        pushed.append(kwargs)

    monkeypatch.setattr(service, "push_error", push_error)
    error = APIError(1007, {"error": {"message": reason}})
    assert asyncio.run(service._handle_connection_error(error)) is retries
    assert [p.get("force_treat_as_permanent") for p in pushed] == ([] if retries else [True])
