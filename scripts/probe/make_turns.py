"""Write turns.wav: three spoken learner turns with silence between (48 kHz mono).

Spoken by macOS `say` (voice Samantha) and converted by `afconvert`, so the
probe needs no microphone and no local model (spec 0004, AC-13).
Usage: make_turns.py OUT.wav
"""

import subprocess
import sys
import tempfile
import wave
from pathlib import Path

LINES = [
    "Hi Sam. Yesterday I go to the park with my friends and we played football.",
    "I think the weather is very nice today. What do you like to do on weekends?",
    "My favorite food is pizza, because it is very delicious and easy to make.",
]
RATE = 48000
LEAD_SECS = 6.0  # before the first turn: the talk connects and Sam greets
GAP_SECS = 9.0  # after each turn: room for Sam's reply


def spoken(line: str, work: Path, index: int) -> bytes:
    """One line as 16 bit mono PCM at RATE, through `say` and `afconvert`."""
    aiff, wav = work / f"turn{index}.aiff", work / f"turn{index}.wav"
    subprocess.run(["say", "-v", "Samantha", "-o", str(aiff), line], check=True)
    subprocess.run(["afconvert", "-f", "WAVE", "-d", f"LEI16@{RATE}", "-c", "1", str(aiff), str(wav)], check=True)
    with wave.open(str(wav), "rb") as w:
        return w.readframes(w.getnframes())


def silence(secs: float) -> bytes:
    """`secs` seconds of 16 bit silence at RATE."""
    return b"\x00\x00" * int(RATE * secs)


def main(out: str) -> None:
    """Write the three turns, joined with the probe's silences, to `out`."""
    with tempfile.TemporaryDirectory() as tmp:
        parts = [silence(LEAD_SECS)]
        for i, line in enumerate(LINES):
            parts += [spoken(line, Path(tmp), i), silence(GAP_SECS)]
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(b"".join(parts))


if __name__ == "__main__":
    main(sys.argv[1])
