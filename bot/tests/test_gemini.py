"""The Gemini engine's pure rules and its service settings (spec 0004)."""

import asyncio
import json
import socket
from pathlib import Path

import numpy as np
import pytest
from google.genai.errors import APIError
from google.genai.types import LiveServerMessage, VoiceActivity, VoiceActivityType
from pipecat.frames.frames import (
    InterruptionFrame,
    TranscriptionFrame,
    UserStartedSpeakingFrame,
    UserStoppedSpeakingFrame,
)
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.aggregators.llm_response_universal import LLMContextAggregatorPair
from pipecat.tests.utils import run_test

from tutor_bot import gemini
from tutor_bot.config import Config
from tutor_bot.persona import PERSONA_V5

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
    service = gemini.gemini_service(Config(port=1, token="t", gemini_voice="Puck", context_trigger_tokens=9000), "k")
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
    assert not gemini.echo_suspected(None, 100.0)
    assert not gemini.echo_suspected(10.0, 13.0)
    assert gemini.echo_suspected(10.0, 13.01)
    assert gemini.echo_suspected(10.0, 11.0, grace=0.5)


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
