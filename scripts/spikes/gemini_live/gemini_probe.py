# pyright: reportMissingImports=false, reportAttributeAccessIssue=false
# (google-genai lives in the probe's own uv environment, not in the bot venv.)
"""Play the scripted learner turns into a Gemini Live session in real time and time each reply.

Reads the key from GEMINI_API_KEY (the SDK does); never prints it. Writes OUT_DIR/results.json
and one 24 kHz WAV per reply. Usage (from this folder):

    uv run --no-project --env-file KEYFILE --with "google-genai==3.8.0" --with numpy \
        python -I gemini_probe.py TURNS_DIR OUT_DIR [VOICE] [MODEL]

Latency is the time from the last learner audio chunk sent (the end of speech) to the first
reply audio chunk received, so it holds the server's own end of turn wait, like the local
number holds Smart Turn's.
"""

import asyncio
import json
import os
import sys
import time
import wave
from pathlib import Path

from google import genai
from google.genai import types

sys.path.insert(0, str(Path(__file__).parent))
from conversation import BARGE_AFTER, PACE, PACE_SLOW, PAUSE_TURNS, PERSONA_V4, TURNS  # noqa: E402

CHUNK_SECS = 0.02
CHUNK_BYTES = int(16000 * CHUNK_SECS) * 2
SILENCE = b"\x00" * CHUNK_BYTES
REPLY_TIMEOUT_SECS = 30.0
GAP_SECS = 1.5  # silence after a reply before the next turn
BARGE_DELAY_SECS = 0.8  # after the reply's first audio


def read_pcm(path: Path) -> bytes:
    """Return the raw 16 kHz 16 bit mono frames of a WAV."""
    with wave.open(str(path), "rb") as w:
        assert w.getframerate() == 16000 and w.getnchannels() == 1 and w.getsampwidth() == 2, path
        return w.readframes(w.getnframes())


def save24k(path: Path, pcm: bytes) -> None:
    """Write Gemini's 24 kHz 16 bit mono reply audio."""
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(24000)
        w.writeframes(pcm)


class Mic:
    """Streams audio at real time pace, silence when nothing is queued, so server VAD sees a live mic."""

    def __init__(self, session):
        self.session = session
        self.queue: list[bytes] = []
        self.speech_end: float | None = None  # when the last queued speech chunk went out
        self.log: list | None = None
        self.t0 = 0.0
        self.label = ""
        self.speech_start: float | None = None
        self.sent = 0

    def say(self, pcm: bytes, log: list | None = None, t0: float = 0.0, label: str = "") -> None:
        self.log, self.t0, self.label = log, t0, label
        self.queue = [pcm[i : i + CHUNK_BYTES] for i in range(0, len(pcm), CHUNK_BYTES)]
        self.speech_end = None
        self.speech_start = None

    async def run(self) -> None:
        t0 = time.monotonic()
        while True:
            chunk = SILENCE
            if self.queue:
                chunk = self.queue.pop(0)
                if self.speech_start is None:
                    self.speech_start = time.monotonic()
                    if self.log is not None:
                        self.log.append([round(self.speech_start - self.t0, 3), "mic_start", self.label])
                if not self.queue:
                    self.speech_end = time.monotonic() + CHUNK_SECS
                    if self.log is not None:
                        self.log.append([round(self.speech_end - self.t0, 3), "mic_end", self.label])
            await self.session.send_realtime_input(audio=types.Blob(data=chunk, mime_type="audio/pcm;rate=16000"))
            self.sent += 1
            await asyncio.sleep(max(0.0, t0 + self.sent * CHUNK_SECS - time.monotonic()))


def new_turn(index: int, kind: str) -> dict:
    return {
        "index": index,
        "kind": kind,
        "audio": bytearray(),
        "heard": "",
        "said": "",
        "first_audio": None,
        "last_audio": None,
        "interrupted_at": None,
        "complete_at": None,
        "usage": None,
        "events": [],
    }


def log_message(state: dict, now: float, msg) -> None:
    """Keep a timeline of every server message, so split replies and interrupts can be read back."""
    sc = msg.server_content
    items = []
    if msg.usage_metadata:
        items.append(("usage", msg.usage_metadata.prompt_token_count))
    if msg.voice_activity:
        items.append(("voice_activity", str(msg.voice_activity.voice_activity_type)))
    if msg.go_away:
        items.append(("go_away", str(msg.go_away.time_left)))
    if sc is not None:
        if sc.model_turn and sc.model_turn.parts:
            n = sum(len(p.inline_data.data) for p in sc.model_turn.parts if p.inline_data and p.inline_data.data)
            if n:
                items.append(("audio", n))
        for name in ("input_transcription", "output_transcription"):
            tr = getattr(sc, name)
            if tr and tr.text:
                items.append((name, tr.text))
        for name in ("interrupted", "turn_complete", "generation_complete", "waiting_for_input"):
            if getattr(sc, name):
                items.append((name, True))
        for name in ("interaction_status", "turn_complete_reason"):
            if getattr(sc, name):
                items.append((name, str(getattr(sc, name))))
    for kind, detail in items:
        state["log"].append([round(now - state["t0"], 3), kind, detail])


async def receive(session, state: dict) -> None:
    """Route every server message to the current turn."""
    while True:
        async for msg in session.receive():
            now = time.monotonic()
            log_message(state, now, msg)
            turn = state["turn"]
            if turn is None:
                continue
            if msg.usage_metadata:
                turn["usage"] = msg.usage_metadata.model_dump(mode="json", exclude_none=True)
            if msg.go_away:
                turn["events"].append(["go_away", now, str(msg.go_away.time_left)])
            if msg.voice_activity:
                turn["events"].append(["voice_activity", now, str(msg.voice_activity.voice_activity_type)])
            sc = msg.server_content
            if sc is None:
                continue
            if sc.input_transcription and sc.input_transcription.text:
                turn["heard"] += sc.input_transcription.text
            if sc.output_transcription and sc.output_transcription.text:
                turn["said"] += sc.output_transcription.text
            if sc.interrupted:
                turn["interrupted_at"] = turn["interrupted_at"] or now
            # On a barge in turn, what arrives before the interrupt belongs to the reply talked over.
            stale = turn.get("expect_interrupt") and turn["interrupted_at"] is None
            if sc.model_turn and sc.model_turn.parts:
                for part in sc.model_turn.parts:
                    if part.inline_data and part.inline_data.data:
                        if stale:
                            turn["stale_bytes"] = turn.get("stale_bytes", 0) + len(part.inline_data.data)
                            turn["stale_last"] = now
                            continue
                        if turn["first_audio"] is None:
                            turn["first_audio"] = now
                        turn["last_audio"] = now
                        turn["audio"] += part.inline_data.data
            if sc.turn_complete:
                if stale or (turn.get("expect_interrupt") and turn["first_audio"] is None):
                    # The talked over reply closes here; the barge in reply comes after it.
                    turn["events"].append(["stale_turn_complete", now, ""])
                else:
                    turn["complete_at"] = now
                    state["done"].set()


async def wait_reply(state: dict) -> None:
    try:
        await asyncio.wait_for(state["done"].wait(), REPLY_TIMEOUT_SECS)
    except TimeoutError:
        state["turn"]["events"].append(["timeout", time.monotonic(), ""])


async def main() -> None:
    turns_dir, out = Path(sys.argv[1]), Path(sys.argv[2])
    voice = sys.argv[3] if len(sys.argv) > 3 else "Kore"
    pace = PACE_SLOW if os.environ.get("PACE") == "slow" else PACE
    model = sys.argv[4] if len(sys.argv) > 4 else "gemini-4-live"
    out.mkdir(parents=True, exist_ok=True)
    config = types.LiveConnectConfig(
        response_modalities=[types.Modality.AUDIO],
        system_instruction=PERSONA_V4 + pace,
        speech_config=types.SpeechConfig(
            language_code="en-US",
            voice_config=types.VoiceConfig(prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=voice)),
        ),
        input_audio_transcription=types.AudioTranscriptionConfig(),
        output_audio_transcription=types.AudioTranscriptionConfig(),
    )
    # GEMINI_API_KEY from the environment. The Live socket exists on v1beta and v1alpha only (v1 gives 404).
    client = genai.Client(http_options=types.HttpOptions(api_version="v1beta"))
    results: list[dict] = []
    t_connect = time.monotonic()
    async with client.aio.live.connect(model=model, config=config) as session:
        connect_secs = time.monotonic() - t_connect
        state = {"turn": None, "done": asyncio.Event(), "log": [], "t0": time.monotonic()}
        mic = Mic(session)
        tasks = [asyncio.create_task(receive(session, state)), asyncio.create_task(mic.run())]
        await asyncio.sleep(1.0)
        try:
            for i, (text, kind) in enumerate(TURNS):
                state["done"].clear()
                state["turn"] = turn = new_turn(i, kind)
                turn["text"] = text
                mic.say(read_pcm(turns_dir / f"turn{i:02d}.wav"), state["log"], state["t0"], f"turn{i:02d}")
                if i == BARGE_AFTER:
                    # Wait for the reply to start, then talk over it.
                    while turn["first_audio"] is None and not state["done"].is_set():
                        await asyncio.sleep(0.01)
                    await asyncio.sleep(BARGE_DELAY_SECS)
                    turn["barge_reply_playing"] = not state["done"].is_set()
                    turn["speech_end_at"] = mic.speech_end
                    results.append(turn)
                    state["done"].clear()
                    barge = new_turn(i, "barge in")
                    barge["expect_interrupt"] = turn["barge_reply_playing"]
                    state["turn"] = barge
                    barge["text"] = "(barge in) " + (turns_dir / "barge.wav").name
                    # Interrupt events land on the barge turn from here on.
                    mic.say(read_pcm(turns_dir / "barge.wav"), state["log"], state["t0"], "barge")
                    while mic.speech_start is None:
                        await asyncio.sleep(0.005)
                    barge["barge_start"] = mic.speech_start
                    barge["prev_last_audio"] = turn["last_audio"]
                    await wait_reply(state)
                    barge["speech_end_at"] = mic.speech_end
                    barge["prev_last_audio_after"] = turn["last_audio"]
                    results.append(barge)
                else:
                    await wait_reply(state)
                    turn["speech_end_at"] = mic.speech_end
                    results.append(turn)
                print(f"turn {i}: heard={turn['heard']!r} said={turn['said']!r}", flush=True)
                await asyncio.sleep(GAP_SECS)
            for j in range(len(PAUSE_TURNS)):
                state["done"].clear()
                state["turn"] = turn = new_turn(100 + j, "mid sentence pause")
                info = json.loads((turns_dir / f"pause{j:02d}.json").read_text())
                turn["text"] = " ... ".join([PAUSE_TURNS[j][0], PAUSE_TURNS[j][2]])
                mic.say(read_pcm(turns_dir / f"pause{j:02d}.wav"), state["log"], state["t0"], f"pause{j:02d}")
                while mic.speech_start is None:
                    await asyncio.sleep(0.005)
                rest_at = mic.speech_start + info["rest_at"]
                while mic.speech_end is None:
                    await asyncio.sleep(0.01)
                await wait_reply(state)
                turn["speech_end_at"] = mic.speech_end
                turn["cut_in"] = turn["first_audio"] is not None and turn["first_audio"] < rest_at
                turn["first_audio_vs_rest"] = round(turn["first_audio"] - rest_at, 3) if turn["first_audio"] else None
                results.append(turn)
                print(f"pause {j}: cut_in={turn['cut_in']} heard={turn['heard']!r} said={turn['said']!r}", flush=True)
                await asyncio.sleep(6.0)
        finally:
            for t in tasks:
                t.cancel()
    rows = []
    for r in results:
        name = f"reply{r['index']:02d}{'-barge' if r['kind'] == 'barge in' else ''}.wav"
        save24k(out / name, bytes(r["audio"]))
        end = r.get("speech_end_at")
        row = {k: v for k, v in r.items() if k not in ("audio",)}
        row["wav"] = name
        row["audio_secs"] = round(len(r["audio"]) / 2 / 24000, 2)
        row["latency"] = round(r["first_audio"] - end, 3) if r["first_audio"] and end else None
        if r["kind"] == "barge in":
            row["interrupt_after_barge"] = (
                round(r["interrupted_at"] - r["barge_start"], 3) if r["interrupted_at"] else None
            )
            row["stale_audio_after_barge"] = (
                round(r["stale_last"] - r["barge_start"], 3) if r.get("stale_last") else None
            )
        rows.append(row)
    meta = {"model": model, "voice": voice, "connect_secs": round(connect_secs, 3), "sdk": genai.__version__}
    (out / "results.json").write_text(json.dumps({"meta": meta, "turns": rows}, indent=1, default=str))
    (out / "timeline.json").write_text(json.dumps(state["log"], default=str))
    print(json.dumps(meta))


if __name__ == "__main__":
    asyncio.run(main())
