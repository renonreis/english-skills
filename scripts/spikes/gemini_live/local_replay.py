"""Send the same learner turns, as text, to the local Qwen 3.5 4B with the same persona prompt.

The baseline for reply quality: the local stack hears the turn through Parakeet, which keeps
mistakes verbatim, so the text is what Qwen would get. Run with the bot's python against a
private `ollama serve` on 127.0.0.1:11577: bot/.venv/bin/python -I local_replay.py OUT.json [MODEL]
"""

import json
import sys
import time
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).parent))
from conversation import PERSONA_V4, TURNS  # noqa: E402

OLLAMA = "http://127.0.0.1:11577"


def chat(model: str, messages: list[dict]) -> tuple[str, float]:
    """Stream one reply the way the bot asks for it; return the text and the first token time."""
    t0, first, text = time.monotonic(), None, ""
    body = {"model": model, "messages": messages, "stream": True, "reasoning_effort": "none", "max_tokens": 120}
    with httpx.stream("POST", f"{OLLAMA}/v1/chat/completions", json=body, timeout=120) as r:
        for line in r.iter_lines():
            if not line.startswith("data: ") or line == "data: [DONE]":
                continue
            delta = json.loads(line[6:])["choices"][0]["delta"].get("content") or ""
            if delta.strip() and first is None:
                first = time.monotonic() - t0
            text += delta
    return text.strip(), first or 0.0


def main() -> None:
    model = sys.argv[2] if len(sys.argv) > 2 else "qwen3.5:4b-q4_K_M"
    messages = [{"role": "system", "content": PERSONA_V4}]
    rows = []
    for i, (text, kind) in enumerate(TURNS):
        messages.append({"role": "user", "content": text})
        reply, first = chat(model, messages)
        messages.append({"role": "assistant", "content": reply})
        rows.append({"index": i, "kind": kind, "text": text, "said": reply, "first_text_secs": round(first, 3)})
        print(f"{i} [{first:.2f}s] {text}\n   -> {reply}", flush=True)
    Path(sys.argv[1]).write_text(json.dumps({"model": model, "turns": rows}, indent=1))


if __name__ == "__main__":
    main()
