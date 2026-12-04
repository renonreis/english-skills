"""Write turns.wav: three spoken learner turns with silence between (48 kHz mono).

Spoken by Kokoro, so the probe needs no microphone. Usage: make_turns.py OUT.wav
"""

import sys
import wave
from pathlib import Path

import numpy as np
from kokoro_onnx import Kokoro

LINES = [
    "Hi Sam. Yesterday I go to the park with my friends and we played football.",
    "I think the weather is very nice today. What do you like to do on weekends?",
    "My favorite food is pizza, because it is very delicious and easy to make.",
]

cache = Path.home() / ".cache/pipecat/kokoro-onnx"
kokoro = Kokoro(str(cache / "kokoro-v1.0.onnx"), str(cache / "voices-v1.0.bin"))


def silence(secs: float) -> np.ndarray:
    """Return `secs` seconds of silence at 24 kHz."""
    return np.zeros(int(24000 * secs), dtype=np.float32)


parts = [silence(6.0)]
for line in LINES:
    audio, _ = kokoro.create(line, voice="am_michael", lang="en-us")
    parts += [audio, silence(9.0)]
x = np.concatenate(parts)
x = np.interp(np.arange(0, len(x), 0.5), np.arange(len(x)), x)  # 24 kHz to 48 kHz
with wave.open(sys.argv[1], "wb") as w:
    w.setnchannels(1)
    w.setsampwidth(2)
    w.setframerate(48000)
    w.writeframes((np.clip(x, -1, 1) * 32767).astype(np.int16).tobytes())
