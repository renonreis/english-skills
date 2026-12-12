"""The turns of a talk: one rule for which turn a word belongs to (spec 0007).

`TurnTracker` is pure: it reads the frames Gemini's session pushes and reports
the turns that changed. `SessionRecorder` (the history) and `TurnFeed` (the
window) each hold their own tracker on the same frames, in the same order, so
the stored turns and the shown turns follow the same rule and neither needs
the other to be on. `TurnFeed` sends each changed turn to the window as a
`turn` server message that carries the turn's whole text, so the window only
replaces and draws. Turn text never goes to the log.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from loguru import logger
from pipecat.frames.frames import (
    BotStartedSpeakingFrame,
    BotStoppedSpeakingFrame,
    Frame,
    InterruptionFrame,
    TranscriptionFrame,
    TTSTextFrame,
    UserStartedSpeakingFrame,
    UserStoppedSpeakingFrame,
)
from pipecat.observers.base_observer import BaseObserver, FramePushed
from pipecat.processors.frame_processor import FrameDirection
from pipecat.transports.base_output import BaseOutputTransport

LEARNER = "learner"
TUTOR = "tutor"


@dataclass(frozen=True)
class Turn:
    """One turn as the tracker reports it: its order, who spoke, its whole text so far, and its state."""

    seq: int
    speaker: str
    text: str
    interrupted: bool
    open: bool


@dataclass
class _Rec:
    seq: int
    speaker: str
    texts: list[str] = field(default_factory=list)
    interrupted: bool = False
    open: bool = True

    def snapshot(self) -> Turn:
        return Turn(self.seq, self.speaker, joined(self.texts), self.interrupted, self.open)


def joined(texts: list[str]) -> str:
    """The words of a turn as one line (pure)."""
    return " ".join(texts)


def learner_target[T](speaking: T | None, last: T | None) -> T | None:
    """Which turn of yours a transcript belongs to: the one you are in, else your last one (pure).

    Gemini can send your words after Sam has started to answer; they still
    belong to the turn you just finished, not to the next one (spec 0006, AC-2).
    """
    return speaking if speaking is not None else last


class TurnTracker:
    """Turns frames into turns, in the order the turns started (spec 0007, State transitions).

    Every event returns the turns it changed (a close and an open that happen
    together report both). It never raises on an odd order of events.
    """

    def __init__(self) -> None:
        self._seq = 0
        self._speaking: _Rec | None = None  # your turn, while you speak
        self._last: _Rec | None = None  # your last turn, once you stopped
        self._learner_open: _Rec | None = None  # your turn while it can still be waiting for words
        self._tutor: _Rec | None = None  # Sam's turn, while Sam speaks

    def _new(self, speaker: str) -> _Rec:
        self._seq += 1
        return _Rec(self._seq, speaker)

    def _close_learner(self, changed: list[_Rec]) -> None:
        rec, self._learner_open = self._learner_open, None
        if rec is not None and rec.open:
            rec.open = False
            changed.append(rec)

    def _open_tutor(self, changed: list[_Rec]) -> _Rec:
        if self._tutor is None:
            self._close_learner(changed)
            self._tutor = self._new(TUTOR)
            changed.append(self._tutor)
        return self._tutor

    @staticmethod
    def _report(changed: list[_Rec]) -> tuple[Turn, ...]:
        latest = {rec.seq: rec for rec in changed}
        return tuple(latest[seq].snapshot() for seq in sorted(latest))

    def user_started(self) -> tuple[Turn, ...]:
        """You started speaking: a new turn of yours opens, empty, and shows as waiting for words."""
        changed: list[_Rec] = []
        self._close_learner(changed)
        rec = self._speaking = self._learner_open = self._new(LEARNER)
        changed.append(rec)
        return self._report(changed)

    def user_stopped(self) -> tuple[Turn, ...]:
        """You stopped speaking: the turn is your last one now; it stays open for words that come late."""
        if self._speaking is not None:
            self._last, self._speaking = self._speaking, None
        return ()

    def learner_words(self, text: str) -> tuple[Turn, ...]:
        """Words of yours: they join the turn you are in, else your last one, else a turn of their own."""
        words = text.strip()
        if not words:
            return ()
        target = learner_target(self._speaking, self._last)
        changed: list[_Rec] = []
        if target is None:  # words with no turn signal before them
            self._close_learner(changed)
            target = self._last = self._learner_open = self._new(LEARNER)
        target.texts.append(words)
        changed.append(target)
        return self._report(changed)

    def tutor_started(self) -> tuple[Turn, ...]:
        """Sam started speaking: your open turn closes and Sam's opens (nothing if Sam's is already open)."""
        changed: list[_Rec] = []
        self._open_tutor(changed)
        return self._report(changed)

    def tutor_text(self, text: str) -> tuple[Turn, ...]:
        """Words Sam said: they join Sam's turn, which opens at its first text when none was open."""
        words = text.strip()
        if not words:
            return ()
        changed: list[_Rec] = []
        rec = self._open_tutor(changed)
        rec.texts.append(words)
        changed.append(rec)
        return self._report(changed)

    def interrupted(self) -> tuple[Turn, ...]:
        """You cut Sam off: the open reply is marked, and keeps only what had played before the cut."""
        rec = self._tutor
        if rec is None or rec.interrupted:
            return ()
        rec.interrupted = True
        return self._report([rec])

    def tutor_stopped(self) -> tuple[Turn, ...]:
        """Sam's reply ended."""
        rec, self._tutor = self._tutor, None
        if rec is None:
            return ()
        rec.open = False
        return self._report([rec])

    def end(self) -> tuple[Turn, ...]:
        """The talk ended: whatever is open closes."""
        changed: list[_Rec] = []
        self._close_learner(changed)
        self._speaking = None
        rec, self._tutor = self._tutor, None
        if rec is not None:
            rec.open = False
            changed.append(rec)
        return self._report(changed)

    def on_frame(self, frame: Frame, direction: FrameDirection) -> tuple[Turn, ...]:
        """The turns a pipeline frame changes; the one place frames map to turn events (spec 0007)."""
        downstream = direction == FrameDirection.DOWNSTREAM
        if isinstance(frame, UserStartedSpeakingFrame) and downstream:
            return self.user_started()
        if isinstance(frame, UserStoppedSpeakingFrame) and downstream:
            return self.user_stopped()
        if isinstance(frame, TranscriptionFrame):
            return self.learner_words(frame.text)
        if isinstance(frame, BotStartedSpeakingFrame) and downstream:
            return self.tutor_started()
        if isinstance(frame, TTSTextFrame):
            return self.tutor_text(frame.text)
        if isinstance(frame, InterruptionFrame) and downstream:
            return self.interrupted()
        if isinstance(frame, BotStoppedSpeakingFrame) and downstream:
            return self.tutor_stopped()
        return ()


def reads_push(data: FramePushed) -> bool:
    """Whether the turn rule reads this push of a frame (pure).

    Sam's words are read where the audio output pushes them, which is when they
    play. Gemini sends them about 2 s ahead of the voice, and the output drops
    what is still queued at a cut, so reading them earlier would keep words
    nobody heard. Every other frame is read at its first push.
    """
    if isinstance(data.frame, TTSTextFrame):
        return isinstance(data.source, BaseOutputTransport)
    return data.first_push


def turn_message(turn: Turn) -> dict:
    """The `turn` server message for one turn: the whole text every time, so the window replaces (pure)."""
    return {
        "type": "turn",
        "seq": turn.seq,
        "speaker": turn.speaker,
        "text": turn.text,
        "interrupted": turn.interrupted,
        "open": turn.open,
    }


class TurnFeed(BaseObserver):
    """Sends each changed turn to the window as a `turn` message (spec 0007).

    Holds its own tracker on the same frames the history's recorder reads. A
    failed send is logged without the text and the talk goes on. It keeps the
    turns it sent, so the review reads what you saw (spec 0011).
    """

    def __init__(self, notify: Callable[[dict], Awaitable[None]]):
        super().__init__()
        self._notify = notify
        self._tracker = TurnTracker()
        self._turns: dict[int, Turn] = {}

    def turns(self) -> tuple[Turn, ...]:
        """Every turn of the talk so far, in order, as last sent."""
        return tuple(self._turns[seq] for seq in sorted(self._turns))

    async def on_push_frame(self, data: FramePushed):
        if not reads_push(data):
            return
        for turn in self._tracker.on_frame(data.frame, data.direction):
            self._turns[turn.seq] = turn
            try:
                await self._notify(turn_message(turn))
            except Exception as e:  # the text must not reach the log, so only the type and seq are named
                logger.warning(f"Could not send turn {turn.seq} to the window: {type(e).__name__}")
