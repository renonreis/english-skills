"""The turn rule and the turn feed (spec 0007): plain frames in, turns and `turn` messages out."""

import asyncio
from typing import Any, cast
from unittest.mock import MagicMock

from pipecat.frames.frames import (
    BotStartedSpeakingFrame,
    BotStoppedSpeakingFrame,
    InterruptionFrame,
    TranscriptionFrame,
    TTSTextFrame,
    UserStartedSpeakingFrame,
    UserStoppedSpeakingFrame,
)
from pipecat.observers.base_observer import FramePushed
from pipecat.processors.frame_processor import FrameDirection
from pipecat.transports.base_output import BaseOutputTransport

from tutor_bot.turns import Turn, TurnFeed, TurnTracker, turn_message


def you(text: str) -> TranscriptionFrame:
    return TranscriptionFrame(text=text, user_id="", timestamp="")


def sam(text: str) -> TTSTextFrame:
    return TTSTextFrame(text=text, text_type="sentence")


def play(frames: list) -> list[tuple[Turn, ...]]:
    """What each frame reports, in order."""
    tracker = TurnTracker()
    return [tracker.on_frame(frame, FrameDirection.DOWNSTREAM) for frame in frames]


def final_state(frames: list) -> dict[int, Turn]:
    """The last report of every turn after the frames: what the window would hold."""
    state: dict[int, Turn] = {}
    for reported in play(frames):
        for turn in reported:
            state[turn.seq] = turn
    return state


def test_a_plain_talk_reports_turns_in_order_and_each_grows():
    reports = play(
        [
            BotStartedSpeakingFrame(),
            sam("Hi!"),
            sam("How are you?"),
            BotStoppedSpeakingFrame(),
            UserStartedSpeakingFrame(),
            you("I make a cake"),
            you("yesterday."),
            UserStoppedSpeakingFrame(),
            BotStartedSpeakingFrame(),
        ]
    )
    flat = [t for reported in reports for t in reported]
    assert [(t.seq, t.speaker, t.text, t.open) for t in flat] == [
        (1, "tutor", "", True),
        (1, "tutor", "Hi!", True),
        (1, "tutor", "Hi! How are you?", True),
        (1, "tutor", "Hi! How are you?", False),
        (2, "learner", "", True),
        (2, "learner", "I make a cake", True),
        (2, "learner", "I make a cake yesterday.", True),
        (2, "learner", "I make a cake yesterday.", False),
        (3, "tutor", "", True),
    ]


def test_your_turn_waits_empty_and_open_from_the_moment_you_speak():  # AC-2
    (opened,) = play([UserStartedSpeakingFrame()])[0]
    assert opened == Turn(seq=1, speaker="learner", text="", interrupted=False, open=True)


def test_a_turn_with_no_words_is_reported_closed_and_empty_when_sam_starts():  # AC-2
    state = final_state([UserStartedSpeakingFrame(), UserStoppedSpeakingFrame(), BotStartedSpeakingFrame()])
    assert state[1] == Turn(1, "learner", "", False, False)
    assert state[2].speaker == "tutor"


def test_a_close_and_an_open_that_happen_together_report_both():
    tracker = TurnTracker()
    tracker.user_started()
    reported = tracker.tutor_started()
    assert [(t.seq, t.speaker, t.open) for t in reported] == [(1, "learner", False), (2, "tutor", True)]


def test_late_words_stay_in_your_turn():  # AC-3
    state = final_state(
        [
            BotStartedSpeakingFrame(),
            sam("Hello."),
            BotStoppedSpeakingFrame(),
            UserStartedSpeakingFrame(),
            you("I went"),
            UserStoppedSpeakingFrame(),
            BotStartedSpeakingFrame(),
            you("to the park."),  # lands after Sam started to answer
            sam("The park sounds nice."),
            BotStoppedSpeakingFrame(),
        ]
    )
    assert [(t.seq, t.speaker, t.text) for t in state.values()] == [
        (1, "tutor", "Hello."),
        (2, "learner", "I went to the park."),
        (3, "tutor", "The park sounds nice."),
    ]


def test_late_words_never_open_a_turn_when_you_spoke_before():  # AC-3
    tracker = TurnTracker()
    tracker.user_started()
    tracker.learner_words("One")
    tracker.user_stopped()
    tracker.tutor_started()
    (late,) = tracker.learner_words("two")
    assert (late.seq, late.speaker, late.text, late.open) == (1, "learner", "One two", False)


def test_words_with_no_turn_signal_get_a_turn_of_their_own():
    (turn,) = TurnTracker().learner_words("  hello  ")
    assert (turn.seq, turn.speaker, turn.text, turn.open) == (1, "learner", "hello", True)


def test_a_cut_reply_keeps_what_was_sent_and_is_marked():  # AC-4
    state = final_state(
        [
            UserStartedSpeakingFrame(),
            you("Tell me a story."),
            UserStoppedSpeakingFrame(),
            BotStartedSpeakingFrame(),
            sam("Once upon a time,"),
            UserStartedSpeakingFrame(),
            InterruptionFrame(),
            BotStoppedSpeakingFrame(),
            you("Sorry, wait."),
            UserStoppedSpeakingFrame(),
        ]
    )
    assert [(t.speaker, t.text, t.interrupted) for t in state.values()] == [
        ("learner", "Tell me a story.", False),
        ("tutor", "Once upon a time,", True),
        ("learner", "Sorry, wait.", False),
    ]
    assert state[2].open is False


def test_a_reply_that_ran_to_its_end_is_not_marked():  # AC-4
    state = final_state([BotStartedSpeakingFrame(), sam("Hi."), BotStoppedSpeakingFrame()])
    assert state[1].interrupted is False


def test_an_interruption_with_no_reply_open_changes_nothing():
    assert play([InterruptionFrame()]) == [()]


def test_the_learner_is_never_marked_interrupted():
    state = final_state([UserStartedSpeakingFrame(), you("Hi"), InterruptionFrame()])
    assert state[1].interrupted is False


def test_sams_turn_opens_at_its_first_text_when_no_start_frame_came():
    (turn,) = play([sam("Hello.")])[0][-1:]
    assert (turn.speaker, turn.text, turn.open) == ("tutor", "Hello.", True)


def test_the_end_of_a_talk_closes_whatever_is_open():
    tracker = TurnTracker()
    tracker.user_started()
    tracker.tutor_started()
    tracker.tutor_text("Hi, so")
    tracker.user_started()
    ended = tracker.end()
    assert [(t.seq, t.open) for t in ended] == [(2, False), (3, False)]
    assert tracker.end() == ()


def test_an_odd_order_of_events_never_raises():
    tracker = TurnTracker()
    tracker.tutor_stopped()
    tracker.user_stopped()
    tracker.interrupted()
    tracker.end()
    tracker.learner_words("")
    tracker.tutor_text("   ")
    tracker.tutor_started()
    tracker.tutor_started()
    tracker.user_started()
    tracker.user_started()
    assert tracker.end()


def test_direction_matters_for_the_signals_but_not_for_the_text():
    tracker = TurnTracker()
    assert tracker.on_frame(UserStartedSpeakingFrame(), FrameDirection.UPSTREAM) == ()
    assert tracker.on_frame(you("hi"), FrameDirection.UPSTREAM)[0].text == "hi"


# The feed


def pushed(frame, first_push: bool = True, source: Any = None) -> FramePushed:
    """A push as the observers see it; Sam's words come from the audio output unless a source is given."""
    no_processor: Any = None
    sender: Any = source
    if sender is None and isinstance(frame, TTSTextFrame):
        sender = MagicMock(spec=BaseOutputTransport)
    return FramePushed(
        source=cast(Any, sender),
        destination=no_processor,
        frame=frame,
        direction=FrameDirection.DOWNSTREAM,
        timestamp=0,
        first_push=first_push,
    )


def feed_messages(frames: list, fail: bool = False) -> list[dict]:
    sent: list[dict] = []

    async def notify(data: dict) -> None:
        if fail:
            raise ConnectionError("secret words must not be logged")
        sent.append(data)

    async def go():
        feed = TurnFeed(notify)
        for frame in frames:
            await feed.on_push_frame(frame)

    asyncio.run(go())
    return sent


def test_the_message_carries_the_whole_text_and_every_field():
    assert turn_message(Turn(2, "tutor", "Hi there", True, False)) == {
        "type": "turn",
        "seq": 2,
        "speaker": "tutor",
        "text": "Hi there",
        "interrupted": True,
        "open": False,
    }


def test_the_feed_sends_a_message_per_changed_turn_in_order():  # AC-1
    sent = feed_messages(
        [
            pushed(UserStartedSpeakingFrame()),
            pushed(you("Hello")),
            pushed(you("there.")),
            pushed(UserStoppedSpeakingFrame()),
            pushed(BotStartedSpeakingFrame()),
            pushed(sam("Hi!")),
            pushed(BotStoppedSpeakingFrame()),
        ]
    )
    assert [(m["seq"], m["speaker"], m["text"], m["open"]) for m in sent] == [
        (1, "learner", "", True),
        (1, "learner", "Hello", True),
        (1, "learner", "Hello there.", True),
        (1, "learner", "Hello there.", False),
        (2, "tutor", "", True),
        (2, "tutor", "Hi!", True),
        (2, "tutor", "Hi!", False),
    ]
    assert {m["type"] for m in sent} == {"turn"}


def test_the_feed_ignores_frames_that_are_not_a_first_push():
    assert feed_messages([pushed(UserStartedSpeakingFrame(), first_push=False)]) == []


def test_sams_words_count_when_they_play_not_when_gemini_sends_them():  # AC-4
    gemini: Any = object()
    sent = feed_messages(
        [
            pushed(BotStartedSpeakingFrame()),
            pushed(sam("I baked"), source=gemini),
            pushed(sam("I baked"), first_push=False, source=MagicMock(spec=BaseOutputTransport)),
            pushed(sam("a cake."), source=gemini),  # still queued at the cut: never played
            pushed(InterruptionFrame()),
            pushed(BotStoppedSpeakingFrame()),
        ]
    )
    assert (sent[-1]["text"], sent[-1]["interrupted"]) == ("I baked", True)


def test_the_feed_needs_no_history():  # AC-8
    assert feed_messages([pushed(you("No history file here."))])[0]["text"] == "No history file here."


def test_a_failed_send_is_logged_without_the_text_and_the_talk_goes_on(capsys):  # AC-11
    from loguru import logger

    lines: list[str] = []
    sink = logger.add(lines.append, level="DEBUG")
    try:
        sent = feed_messages([pushed(you("my private words"))], fail=True)
    finally:
        logger.remove(sink)
    assert sent == []
    logged = "".join(lines)
    assert "Could not send turn 1" in logged and "ConnectionError" in logged
    assert "private" not in logged and "secret" not in logged
