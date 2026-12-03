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
    return MetricsFrame(data=[TurnMetricsData(processor="BaseSmartTurn", is_complete=complete,
                                              probability=0.5, e2e_processing_time_ms=10.0)])


def reply() -> list:
    return [LLMTextFrame("Oh,"), TTSAudioRawFrame(b"\x00\x00", 24000, 1), BotStartedSpeakingFrame()]


async def feed(timer, steps) -> None:
    """steps: (seconds since the run started, frame) pairs, in order."""
    start = clock.now
    for at, frame in steps:
        clock.now = start + at
        await timer.on_push_frame(FramePushed(None, None, frame, FrameDirection.DOWNSTREAM, 0))
    clock.now = start + 100


def case(name: str, ok: bool, got: str) -> bool:
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"\n      got: {got}"))
    return ok


async def main() -> int:
    results = []

    # 1. Smart Turn said unfinished, then its silence wait ended the turn.
    lines.clear(); t = pipeline.TurnTimer()
    await feed(t, [(0, VADUserStoppedSpeakingFrame()), (0.13, heard("I think that, um,")),
                   (0.15, prediction(False)), (3.0, UserStoppedSpeakingFrame())]
               + [(3.5 + i * 0.1, f) for i, f in enumerate(reply())])
    got = lines[0] if lines else ""
    results.append(case("held: last prediction unfinished", len(lines) == 1 and got.startswith(
        "Turn timing (held): stt_final +0.13s, turn_end +3.00s") and got.endswith('heard: "I think that, um,"'), got))

    # 2. Smart Turn said complete; other metrics (TTFB) change nothing.
    lines.clear(); t = pipeline.TurnTimer()
    await feed(t, [(0, VADUserStoppedSpeakingFrame()), (0.15, heard("I like pizza.")),
                   (0.16, prediction(True)), (0.17, UserStoppedSpeakingFrame()),
                   (0.3, MetricsFrame(data=[TTFBMetricsData(processor="llm", value=0.2)]))]
               + [(0.5 + i * 0.1, f) for i, f in enumerate(reply())])
    got = lines[0] if lines else ""
    results.append(case("finished: last prediction complete", len(lines) == 1 and got.startswith(
        "Turn timing: stt_final +0.15s, turn_end +0.17s"), got))

    # 3. No prediction at all (Smart Turn skipped an empty segment): not held.
    lines.clear(); t = pipeline.TurnTimer()
    await feed(t, [(0, VADUserStoppedSpeakingFrame()), (0.15, heard("Yes.")),
                   (0.2, UserStoppedSpeakingFrame())] + [(0.5 + i * 0.1, f) for i, f in enumerate(reply())])
    got = lines[0] if lines else ""
    results.append(case("finished: no prediction", got.startswith("Turn timing: "), got))

    # 4. A pause splits the sentence: times count from the last VAD stop, the
    #    prediction after it decides, and heard joins both segments.
    lines.clear(); t = pipeline.TurnTimer()
    await feed(t, [(0, VADUserStoppedSpeakingFrame()), (0.12, heard("Yesterday I go")),
                   (0.14, prediction(False)), (2.0, VADUserStoppedSpeakingFrame()),
                   (2.2, heard("to the park.")), (2.25, prediction(True)),
                   (2.3, UserStoppedSpeakingFrame())] + [(2.6 + i * 0.1, f) for i, f in enumerate(reply())])
    got = lines[0] if lines else ""
    results.append(case("split turn: last VAD stop and last prediction", len(lines) == 1 and got.startswith(
        "Turn timing: stt_final +0.20s, turn_end +0.30s") and got.endswith('heard: "Yesterday I go to the park."'), got))

    # 5. A blank transcript sets no stage time and adds no words.
    lines.clear(); t = pipeline.TurnTimer()
    await feed(t, [(0, VADUserStoppedSpeakingFrame()), (0.1, heard("  ")), (0.3, heard("Hello there.")),
                   (0.35, prediction(True)), (0.4, UserStoppedSpeakingFrame())]
               + [(0.7 + i * 0.1, f) for i, f in enumerate(reply())])
    got = lines[0] if lines else ""
    results.append(case("blank transcript: no time, no words", got.startswith(
        "Turn timing: stt_final +0.30s") and got.endswith('heard: "Hello there."'), got))

    # 6. A reply interrupted before the tutor spoke writes no line; its words
    #    join the next line, and the next line starts fresh after it.
    lines.clear(); t = pipeline.TurnTimer()
    await feed(t, [(0, VADUserStoppedSpeakingFrame()), (0.1, heard("First idea.")),
                   (0.12, prediction(True)), (0.15, UserStoppedSpeakingFrame()), (0.5, LLMTextFrame("Oh")),
                   (1.0, VADUserStoppedSpeakingFrame()), (1.1, heard("Second idea.")),
                   (1.12, prediction(True)), (1.15, UserStoppedSpeakingFrame())]
               + [(1.5 + i * 0.1, f) for i, f in enumerate(reply())]
               + [(5.0, VADUserStoppedSpeakingFrame()), (5.1, heard("Third.")), (5.12, prediction(True)),
                  (5.15, UserStoppedSpeakingFrame())] + [(5.5 + i * 0.1, f) for i, f in enumerate(reply())])
    first, second = (lines + ["", ""])[:2]
    results.append(case("interrupted reply: no line, words carried over", len(lines) == 2
                        and first.endswith('heard: "First idea. Second idea."')
                        and second.endswith('heard: "Third."'), " | ".join(lines)))

    # 7. A transcript that is not finalized (Whisper) is timed as `stt`.
    lines.clear(); t = pipeline.TurnTimer()
    await feed(t, [(0, VADUserStoppedSpeakingFrame()), (1.1, heard("I go to work.", finalized=False)),
                   (1.15, prediction(True)), (2.3, UserStoppedSpeakingFrame())]
               + [(2.6 + i * 0.1, f) for i, f in enumerate(reply())])
    got = lines[0] if lines else ""
    results.append(case("not finalized: stt, finished", got.startswith("Turn timing: stt +1.10s, turn_end +2.30s"), got))

    print(f"{sum(results)} of {len(results)} passed")
    return 0 if all(results) else 1


sys.exit(asyncio.run(main()))
