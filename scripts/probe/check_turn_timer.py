"""Check the TurnTimer observer against spec 0001 (Value sourcing: turn timing log).

Feeds it synthetic frames on a fake clock and checks every line it logs.
Run with the bot's python: bot/.venv/bin/python scripts/probe/check_turn_timer.py
Exits 1 on a failure. (The repo gets a test runner with feature 2.)
"""

import asyncio
import os
import sys
from pathlib import Path

os.environ.setdefault("BOT_TOKEN", "check")
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "bot" / "src"))

from loguru import logger  # noqa: E402
from pipecat.frames.frames import (  # noqa: E402
    BotStartedSpeakingFrame,
    LLMTextFrame,
    MetricsFrame,
    TranscriptionFrame,
    TTSAudioRawFrame,
    UserStoppedSpeakingFrame,
    VADUserStartedSpeakingFrame,
    VADUserStoppedSpeakingFrame,
)
from pipecat.metrics.metrics import TTFBMetricsData, TurnMetricsData  # noqa: E402
from pipecat.observers.base_observer import FramePushed  # noqa: E402
from pipecat.processors.frame_processor import FrameDirection  # noqa: E402

from tutor_bot import pipeline  # noqa: E402


class Clock:
    now = 100.0

    def monotonic(self) -> float:
        return self.now


clock = Clock()
pipeline.time = clock  # TurnTimer reads time.monotonic() through this name
lines: list[str] = []
logger.remove()
logger.add(lambda m: lines.append(m.record["message"]), level="INFO")


def heard(text: str, finalized: bool = True) -> TranscriptionFrame:
    return TranscriptionFrame(text, "user", "2026-12-03T00:00:00", finalized=finalized)


def prediction(complete: bool) -> MetricsFrame:
    return MetricsFrame(
        data=[
            TurnMetricsData(
                processor="BaseSmartTurn", is_complete=complete, probability=0.5, e2e_processing_time_ms=10.0
            )
        ]
    )


def reply() -> list:
    return [LLMTextFrame("Oh,"), TTSAudioRawFrame(b"\x00\x00", 24000, 1), BotStartedSpeakingFrame()]


DOWN, UP = FrameDirection.DOWNSTREAM, FrameDirection.UPSTREAM


async def feed(timer, steps) -> None:
    """steps: (seconds since the run started, frame[, direction]) tuples, in
    order. A frame goes downstream unless its step names a direction."""
    start = clock.now
    for at, frame, *direction in steps:
        clock.now = start + at
        # The timer never reads the source or destination, so the stub passes None for both.
        pushed = FramePushed(None, None, frame, direction[0] if direction else DOWN, 0)  # pyright: ignore[reportArgumentType]
        await timer.on_push_frame(pushed)
    clock.now = start + 100


def case(name: str, ok: bool, got: str) -> bool:
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"\n      got: {got}"))
    return ok


async def main() -> int:
    results = []

    # 1. Smart Turn said unfinished, then its 2.5 s silence wait ended the turn.
    lines.clear()
    t = pipeline.TurnTimer()
    await feed(
        t,
        [
            (0, VADUserStoppedSpeakingFrame()),
            (0.13, heard("I think that, um,")),
            (0.15, prediction(False)),
            (2.5, UserStoppedSpeakingFrame()),
        ]
        + [(3.0 + i * 0.1, f) for i, f in enumerate(reply())],
    )
    got = lines[0] if lines else ""
    results.append(
        case(
            "held: last prediction unfinished",
            len(lines) == 1
            and got.startswith("Turn timing (held): stt_final +0.13s, turn_end +2.50s")
            and got.endswith('heard: "I think that, um,"'),
            got,
        )
    )

    # 2. Smart Turn said complete; other metrics (TTFB) change nothing.
    lines.clear()
    t = pipeline.TurnTimer()
    await feed(
        t,
        [
            (0, VADUserStoppedSpeakingFrame()),
            (0.15, heard("I like pizza.")),
            (0.16, prediction(True)),
            (0.17, UserStoppedSpeakingFrame()),
            (0.3, MetricsFrame(data=[TTFBMetricsData(processor="llm", value=0.2)])),
        ]
        + [(0.5 + i * 0.1, f) for i, f in enumerate(reply())],
    )
    got = lines[0] if lines else ""
    results.append(
        case(
            "finished: last prediction complete",
            len(lines) == 1
            and got.startswith("Turn timing: stt_final +0.15s, turn_end +0.17s")
            and "longest pause" not in got,
            got,
        )
    )

    # 3. No prediction at all (Smart Turn skipped an empty segment): not held.
    lines.clear()
    t = pipeline.TurnTimer()
    await feed(
        t,
        [(0, VADUserStoppedSpeakingFrame()), (0.15, heard("Yes.")), (0.2, UserStoppedSpeakingFrame())]
        + [(0.5 + i * 0.1, f) for i, f in enumerate(reply())],
    )
    got = lines[0] if lines else ""
    results.append(case("finished: no prediction", got.startswith("Turn timing: "), got))

    # 4. A pause splits the sentence: times count from the last VAD stop, the
    #    prediction after it decides, and heard joins both segments.
    lines.clear()
    t = pipeline.TurnTimer()
    await feed(
        t,
        [
            (0, VADUserStoppedSpeakingFrame()),
            (0.12, heard("Yesterday I go")),
            (0.14, prediction(False)),
            (2.0, VADUserStoppedSpeakingFrame()),
            (2.2, heard("to the park.")),
            (2.25, prediction(True)),
            (2.3, UserStoppedSpeakingFrame()),
        ]
        + [(2.6 + i * 0.1, f) for i, f in enumerate(reply())],
    )
    got = lines[0] if lines else ""
    results.append(
        case(
            "split turn: last VAD stop and last prediction",
            len(lines) == 1
            and got.startswith("Turn timing: stt_final +0.20s, turn_end +0.30s")
            and got.endswith('heard: "Yesterday I go to the park."'),
            got,
        )
    )

    # 5. A blank transcript sets no stage time and adds no words.
    lines.clear()
    t = pipeline.TurnTimer()
    await feed(
        t,
        [
            (0, VADUserStoppedSpeakingFrame()),
            (0.1, heard("  ")),
            (0.3, heard("Hello there.")),
            (0.35, prediction(True)),
            (0.4, UserStoppedSpeakingFrame()),
        ]
        + [(0.7 + i * 0.1, f) for i, f in enumerate(reply())],
    )
    got = lines[0] if lines else ""
    results.append(
        case(
            "blank transcript: no time, no words",
            got.startswith("Turn timing: stt_final +0.30s") and got.endswith('heard: "Hello there."'),
            got,
        )
    )

    # 6. A reply interrupted before the tutor spoke writes no line; its words
    #    join the next line, and the next line starts fresh after it.
    lines.clear()
    t = pipeline.TurnTimer()
    await feed(
        t,
        [
            (0, VADUserStoppedSpeakingFrame()),
            (0.1, heard("First idea.")),
            (0.12, prediction(True)),
            (0.15, UserStoppedSpeakingFrame()),
            (0.5, LLMTextFrame("Oh")),
            (1.0, VADUserStoppedSpeakingFrame()),
            (1.1, heard("Second idea.")),
            (1.12, prediction(True)),
            (1.15, UserStoppedSpeakingFrame()),
        ]
        + [(1.5 + i * 0.1, f) for i, f in enumerate(reply())]
        + [
            (5.0, VADUserStoppedSpeakingFrame()),
            (5.1, heard("Third.")),
            (5.12, prediction(True)),
            (5.15, UserStoppedSpeakingFrame()),
        ]
        + [(5.5 + i * 0.1, f) for i, f in enumerate(reply())],
    )
    first, second = (lines + ["", ""])[:2]
    results.append(
        case(
            "interrupted reply: no line, words carried over",
            len(lines) == 2
            and first.endswith('heard: "First idea. Second idea."')
            and second.endswith('heard: "Third."'),
            " | ".join(lines),
        )
    )

    # 7. A transcript that is not finalized (you spoke again before it arrived)
    #    is timed as `stt`.
    lines.clear()
    t = pipeline.TurnTimer()
    await feed(
        t,
        [
            (0, VADUserStoppedSpeakingFrame()),
            (1.1, heard("I go to work.", finalized=False)),
            (1.15, prediction(True)),
            (2.3, UserStoppedSpeakingFrame()),
        ]
        + [(2.6 + i * 0.1, f) for i, f in enumerate(reply())],
    )
    got = lines[0] if lines else ""
    results.append(
        case("not finalized: stt, finished", got.startswith("Turn timing: stt +1.10s, turn_end +2.30s"), got)
    )

    # 8. Two pauses you resumed after: the line gives the longer one and the
    #    count, and the next line starts with none.
    lines.clear()
    t = pipeline.TurnTimer()
    await feed(
        t,
        [
            (0, VADUserStoppedSpeakingFrame()),
            (0.1, heard("Yesterday I")),
            (0.12, prediction(False)),
            (0.9, VADUserStartedSpeakingFrame()),
            (1.5, VADUserStoppedSpeakingFrame()),
            (1.6, heard("went to")),
            (1.62, prediction(False)),
            (2.9, VADUserStartedSpeakingFrame()),
            (3.5, VADUserStoppedSpeakingFrame()),
            (3.6, heard("the park.")),
            (3.62, prediction(True)),
            (3.7, UserStoppedSpeakingFrame()),
        ]
        + [(4.0 + i * 0.1, f) for i, f in enumerate(reply())]
        + [
            (10.0, VADUserStoppedSpeakingFrame()),
            (10.1, heard("Yes.")),
            (10.12, prediction(True)),
            (10.2, UserStoppedSpeakingFrame()),
        ]
        + [(10.5 + i * 0.1, f) for i, f in enumerate(reply())],
    )
    first, second = (lines + ["", ""])[:2]
    results.append(
        case(
            "two resumed pauses: the longer one, then none",
            len(lines) == 2
            and first.startswith("Turn timing: stt_final +0.10s, turn_end +0.20s")
            and first.endswith('; longest pause 1.40s (2 resumed); heard: "Yesterday I went to the park."')
            and "longest pause" not in second,
            " | ".join(lines),
        )
    )

    # 9. Every VAD event comes twice, once each way (the user aggregator
    #    broadcasts it): only the downstream copy counts, so one pause stays
    #    one, measured from the downstream stop to the downstream start.
    lines.clear()
    t = pipeline.TurnTimer()
    await feed(
        t,
        [
            (0, VADUserStoppedSpeakingFrame(), DOWN),
            (0.05, VADUserStoppedSpeakingFrame(), UP),
            (0.1, heard("I want to")),
            (0.12, prediction(False)),
            (1.2, VADUserStartedSpeakingFrame(), UP),
            (1.25, VADUserStartedSpeakingFrame(), DOWN),
            (2.0, VADUserStoppedSpeakingFrame(), DOWN),
            (2.0, VADUserStoppedSpeakingFrame(), UP),
            (2.1, heard("travel.")),
            (2.12, prediction(True)),
            (2.2, UserStoppedSpeakingFrame()),
        ]
        + [(2.5 + i * 0.1, f) for i, f in enumerate(reply())],
    )
    got = lines[0] if lines else ""
    results.append(
        case(
            "both directions: one pause, downstream timing",
            len(lines) == 1 and got.endswith('; longest pause 1.25s (1 resumed); heard: "I want to travel."'),
            got,
        )
    )

    # 10. Your first words, and speech that starts after the turn ended, follow
    #     no pause inside a turn: no field.
    lines.clear()
    t = pipeline.TurnTimer()
    await feed(
        t,
        [
            (0, VADUserStartedSpeakingFrame()),
            (1.0, VADUserStoppedSpeakingFrame()),
            (1.1, heard("I like tea.")),
            (1.12, prediction(True)),
            (1.2, UserStoppedSpeakingFrame()),
            (1.5, VADUserStartedSpeakingFrame()),
            (2.0, VADUserStoppedSpeakingFrame()),
            (2.1, heard("And coffee.")),
            (2.12, prediction(True)),
            (2.2, UserStoppedSpeakingFrame()),
        ]
        + [(2.5 + i * 0.1, f) for i, f in enumerate(reply())],
    )
    got = lines[0] if lines else ""
    results.append(
        case(
            "first words, speech after the turn end: no pause",
            len(lines) == 1 and "longest pause" not in got and got.endswith('heard: "I like tea. And coffee."'),
            got,
        )
    )

    # 11. A reply interrupted before the tutor spoke carries its pauses to the
    #     next line, with its words.
    lines.clear()
    t = pipeline.TurnTimer()
    await feed(
        t,
        [
            (0, VADUserStoppedSpeakingFrame()),
            (0.1, heard("My job")),
            (0.12, prediction(False)),
            (1.6, VADUserStartedSpeakingFrame()),
            (2.0, VADUserStoppedSpeakingFrame()),
            (2.1, heard("is hard.")),
            (2.12, prediction(True)),
            (2.2, UserStoppedSpeakingFrame()),
            (2.5, LLMTextFrame("Oh")),
            (3.0, VADUserStartedSpeakingFrame()),
            (3.8, VADUserStoppedSpeakingFrame()),
            (3.9, heard("Very hard.")),
            (3.92, prediction(True)),
            (4.0, UserStoppedSpeakingFrame()),
        ]
        + [(4.3 + i * 0.1, f) for i, f in enumerate(reply())],
    )
    got = lines[0] if lines else ""
    results.append(
        case(
            "interrupted reply: pauses carried over",
            len(lines) == 1 and got.endswith('; longest pause 1.60s (1 resumed); heard: "My job is hard. Very hard."'),
            got,
        )
    )

    print(f"{sum(results)} of {len(results)} passed")
    return 0 if all(results) else 1


sys.exit(asyncio.run(main()))
