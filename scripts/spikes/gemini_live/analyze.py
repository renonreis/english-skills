"""Summarize a Gemini probe run: latency, barge in, voice clarity (Parakeet round trip), and cost.

Run with the bot's python (it needs Parakeet): bot/.venv/bin/python -I analyze.py OUT_DIR
Clarity: Parakeet transcribes each reply and the words are compared with Gemini's own
transcript of what it said (WER), the same round trip the voice spike used for Phonon.
"""

import json
import re
import statistics
import sys
import wave
from pathlib import Path

import numpy as np

sys.path.insert(0, "/Users/renon/Projects/_AI/english-skills/bot/src")
from tutor_bot.speech import load_parakeet, transcribe_parakeet  # noqa: E402

# Paid tier, USD per 1M tokens (ai.google.dev/gemini-api/docs/pricing, Gemini 4 Live).
PRICE_IN = {"TEXT": 0.75, "AUDIO": 3.00}
PRICE_OUT = {"TEXT": 4.50, "AUDIO": 12.00}


def words(text: str) -> list[str]:
    return re.sub(r"[^a-z0-9' ]", " ", text.lower().replace("-", " ")).split()


def wer(ref: str, hyp: str) -> float:
    r, h = words(ref), words(hyp)
    if not r:
        return 0.0
    d = np.zeros((len(r) + 1, len(h) + 1), dtype=int)
    d[:, 0] = range(len(r) + 1)
    d[0, :] = range(len(h) + 1)
    for i in range(1, len(r) + 1):
        for j in range(1, len(h) + 1):
            d[i, j] = min(d[i - 1, j] + 1, d[i, j - 1] + 1, d[i - 1, j - 1] + (r[i - 1] != h[j - 1]))
    return d[len(r), len(h)] / len(r)


def load24k(path: Path) -> np.ndarray:
    with wave.open(str(path), "rb") as w:
        return np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768


def voiced_secs(x: np.ndarray, sr: int = 24000) -> float:
    """Seconds from the first to the last 20 ms frame above a quiet threshold."""
    n = sr // 50
    frames = x[: len(x) // n * n].reshape(-1, n)
    loud = np.where(np.sqrt((frames**2).mean(axis=1)) > 0.01)[0]
    return 0.0 if len(loud) == 0 else (loud[-1] - loud[0] + 1) / 50


def cost(usage: dict | None) -> tuple[float, dict]:
    """USD for one turn from its usage metadata, and the token counts by modality."""
    if not usage:
        return 0.0, {}
    counts, usd = {}, 0.0
    for key, table in (("prompt_tokens_details", PRICE_IN), ("response_tokens_details", PRICE_OUT)):
        for item in usage.get(key, []):
            mod = item.get("modality", "TEXT")
            counts[f"{key.split('_')[0]}_{mod}"] = item.get("token_count", 0)
            usd += item.get("token_count", 0) * table.get(mod, table["TEXT"]) / 1e6
    thoughts = usage.get("thoughts_token_count", 0)
    if thoughts:
        counts["thoughts"] = thoughts
        usd += thoughts * PRICE_OUT["TEXT"] / 1e6
    return usd, counts


def main() -> None:
    out = Path(sys.argv[1])
    data = json.loads((out / "results.json").read_text())
    model = load_parakeet("mlx-community/parakeet-tdt-0.6b-v2")
    lat, wers, wpms, total_usd = [], [], [], 0.0
    first_t, last_t = None, None
    for t in data["turns"]:
        x = load24k(out / t["wav"])
        x16 = np.interp(np.linspace(0, len(x) - 1, int(len(x) * 16000 / 24000)), np.arange(len(x)), x)
        heard_back = transcribe_parakeet(model, x16.astype(np.float32)) if len(x) else ""
        # Gemini's own transcript can stop short of the audio (a split reply): no WER then.
        complete = t["said"] and abs(len(words(heard_back)) - len(words(t["said"]))) <= 2
        w = wer(t["said"], heard_back) if complete else None
        secs = voiced_secs(x)
        wpm = round(len(words(heard_back)) / secs * 60) if secs and heard_back else None
        usd, counts = cost(t.get("usage") or None)
        total_usd += usd
        first_t = first_t or t.get("speech_end_at")
        last_t = t.get("complete_at") or last_t
        if t["kind"] != "barge in" and t["latency"] is not None:
            lat.append(t["latency"])
        if w is not None:
            wers.append(w)
        if wpm:
            wpms.append(wpm)
        print(f"#{t['index']} {t['kind']}: latency {t['latency']}s, {secs:.1f}s voiced, {wpm} wpm, WER {w}")
        print(f"   learner: {t['text']}\n   gemini heard: {t['heard']!r}\n   tutor said: {t['said']!r}")
        print(f"   parakeet heard the tutor as: {heard_back!r}\n   tokens {counts} = ${usd:.4f}")
        if t["kind"] == "barge in":
            print(
                f"   barge in: reply playing {t.get('expect_interrupt')}, interrupted "
                f"{t.get('interrupt_after_barge')}s after speech start, old audio until "
                f"{t.get('stale_audio_after_barge')}s"
            )
    mins = (last_t - first_t) / 60 if first_t and last_t else 0
    print(f"\nmeta {data['meta']}")
    if lat:
        print(
            f"latency over {len(lat)} turns: median {statistics.median(lat):.2f}s, worst {max(lat):.2f}s, "
            f"best {min(lat):.2f}s"
        )
    print(f"voice: mean WER {np.mean(wers):.3f}, median {statistics.median(wpms)} wpm")
    if mins:
        print(f"cost at paid prices: ${total_usd:.4f} over {mins:.1f} min, about ${total_usd / mins * 60:.2f} per hour")


if __name__ == "__main__":
    main()
