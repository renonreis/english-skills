"""Write the learner turns as 16 kHz mono WAVs, spoken by Kokoro (am_michael, as the probe does).

Run with the bot's python: bot/.venv/bin/python make_turns.py OUT_DIR
"""

import sys
import wave
from pathlib import Path

import numpy as np
from kokoro_onnx import Kokoro

sys.path.insert(0, str(Path(__file__).parent))
from conversation import BARGE_IN, PAUSE_TURNS, TURNS  # noqa: E402


def save16k(path: Path, x: np.ndarray, sr: int) -> None:
    """Resample float samples to 16 kHz and write them as 16 bit PCM."""
    n = int(len(x) * 16000 / sr)
    y = np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes((np.clip(y, -1, 1) * 32767).astype(np.int16).tobytes())


def main() -> None:
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    cache = Path.home() / ".cache/pipecat/kokoro-onnx"
    kokoro = Kokoro(str(cache / "kokoro-v1.0.onnx"), str(cache / "voices-v1.0.bin"))
    lines = [t for t, _ in TURNS] + [BARGE_IN]
    names = [f"turn{i:02d}.wav" for i in range(len(TURNS))] + ["barge.wav"]
    for name, line in zip(names, lines, strict=True):
        audio, sr = kokoro.create(line, voice="am_michael", lang="en-us")
        save16k(out / name, audio, sr)
        print(name, f"{len(audio) / sr:.1f}s", line)
    for i, (first, pause, rest) in enumerate(PAUSE_TURNS):
        a, sr = kokoro.create(first, voice="am_michael", lang="en-us")
        b, _ = kokoro.create(rest, voice="am_michael", lang="en-us")
        save16k(out / f"pause{i:02d}.wav", np.concatenate([a, np.zeros(int(sr * pause), dtype=a.dtype), b]), sr)
        # Where the rest starts, so the probe can tell whether the tutor cut in during the pause.
        (out / f"pause{i:02d}.json").write_text(f'{{"rest_at": {(len(a) / sr) + pause:.3f}, "pause": {pause}}}')
        print(f"pause{i:02d}.wav", f"first part {len(a) / sr:.1f}s, pause {pause}s")


if __name__ == "__main__":
    main()
