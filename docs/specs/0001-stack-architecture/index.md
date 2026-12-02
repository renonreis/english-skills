# 0001. Local voice pipeline behind a thin Tauri window

**Date**: 2026-12-02 (latency update 2026-12-02: Parakeet replaces Whisper, first chunk at the comma, Qwen confirmed)
**Status**: In Progress

## Summary

The tutor runs as two local processes on your Mac. A Python voice bot (built on Pipecat, a framework that chains speech recognition, a chat model, and speech synthesis) does the listening, thinking, and speaking. A small Tauri window (a native macOS window that shows a web page) owns the microphone and speaker, shows the interface, and starts and stops the bot for you. Everything runs offline: Parakeet on the Mac's GPU hears you, a small model in Ollama answers, and Kokoro speaks.

## Requirements

**User stories**:
- As the learner, I want to open one app and be talking to the tutor in seconds, without starting anything by hand.
- As the learner, I want the whole conversation to stay on my Mac, with no account and no internet.

**Acceptance criteria** (observable once the scaffold is built; the conversation itself is feature 5). "Warm machine" means every model is already on disk (setup ran) and no bot process is running.
- **AC-1**: Opening the app starts the bot; the window shows "starting", then "ready" within 60 s on a warm machine. "Ready" means models loaded and the chat model warmed in Ollama. If not ready within 90 s, or the bot exits, the window shows "the bot failed" with the log file path and a Restart button.
- **AC-2**: Quitting the app (Cmd+Q, or closing its only window) stops the bot within 5 s; `pgrep -f tutor_bot` then returns nothing. If the app itself is killed or crashes, the bot exits on its own within 5 s.
- **AC-3**: If Ollama is not running or the chat model is not pulled, the window names which one is missing and the command that fixes it, and recovers to "ready" by itself once you fix it, without restarting the app.
- **AC-4**: In a built debug bundle (`tauri build --debug`), the first microphone request shows the macOS permission prompt with the app's reason text; after Allow, the bot receives live audio. If you deny it, the window shows a "microphone blocked" state with a button that opens the Privacy & Security settings.
- **AC-5**: The bot listens only on `127.0.0.1` (`lsof -iTCP -sTCP:LISTEN` shows no other address), and a request without the per launch token is refused with 401.
- **AC-6**: In the built bundle the WebRTC connection to the bot is established offline (no STUN server). With speakers (no headphones), a 30 s test clip played by the window at normal volume while you stay silent produces zero "user started speaking" events in the bot log. If it produces any, the window shows a "use headphones" hint (the agreed plan B) and the result is noted in Follow-up.
- **AC-7**: While talking, total memory of the bot plus Ollama stays under 9 GB and macOS swap does not keep growing over a 10 minute session.

## Decision

**Chosen option**: Option 1: Pipecat bot over local WebRTC, inside a Tauri 2 window.

Two processes in one repository: a Python Pipecat bot (`bot/`) and a Tauri 2 + React window (`app/`) that spawns it, connects to it over local WebRTC, and owns the audio devices. If WebRTC cannot connect inside WKWebView, the fallback is Pipecat's WebSocket transport (Option 2), not Electron.

**Implementation skills**: `init` (`pipecat-ai/skills`, `.claude/skills/init/`) · `tauri-v2` (`nodnarbnitram/claude-code-extensions`, `.claude/skills/tauri-v2/`) · `uv` (`astral-sh/agent-plugins`, `.claude/skills/uv/`) · `ollama` (`balloob/llm-skills`, `.claude/skills/ollama/`)

## Proposed stack

| Layer | Choice | Reason |
|---|---|---|
| Architecture | Two local processes: window (UI, audio devices) and bot (voice pipeline), one repo | The web view gives echo cancellation for free, and Python is where the voice models live. |
| Bot language and runtime | Python 3.12, pinned and managed by uv; the app runs the synced `bot/.venv/bin/python` directly | The system Python (3.15) is too new for many audio and ML wheels. Running the venv's python (not `uv run`) means killing the process really kills the bot. |
| Voice framework | Pipecat (`pipecat-ai`, 1.17 or newer, pinned in the lockfile) with the extras for WebRTC, Silero, local Smart Turn, MLX Whisper (fallback only), and Kokoro, plus `parakeet-mlx` as a direct dependency | Ready pieces for every stage plus barge in (you can interrupt the tutor) by default. |
| Bot HTTP server | FastAPI on uvicorn, started before any model loads | `/health` must answer "loading" while models load, and it carries the WebRTC offer endpoint. |
| Transport | Pipecat SmallWebRTC (local peer to peer WebRTC), `iceServers: []`, one session at a time | Pipecat's default client and server path, with Opus audio; no STUN keeps it offline. A second connection is refused while one is live. |
| Voice activity and turn end | Silero VAD (`confidence 0.7`, `start_secs 0.2`, `stop_secs 0.2`, `min_volume 0.6`, all tunable by env) plus Smart Turn v3 local (Pipecat's default stop strategy) | VAD notices that you are speaking; Smart Turn decides you finished your thought, so pauses while you look for a word do not cut you off. |
| Speech to text | Parakeet TDT 0.6B v2 (`mlx-community/parakeet-tdt-0.6b-v2`, bf16) through `parakeet-mlx`, wrapped in a small bot owned `SegmentedSTTService` (`ParakeetSTTService`, contract below), `ttfs_p99_latency` 1.5 s. Fallback: Whisper large-v3-turbo 4 bit through Pipecat's MLX Whisper service, `ttfs_p99_latency` 2.5 s, chosen with `STT_ENGINE=whisper` | Measured on the M4: 0.16 s median per learner sentence against 1.11 s for Whisper turbo, with the same accuracy, and it keeps learner mistakes verbatim ("I go", "she don't") so the tutor can recast them. Moonshine medium was faster than Whisper but changed words. |
| Chat model server | Ollama (already installed, 0.40.x), OpenAI compatible endpoint, `OLLAMA_MAX_LOADED_MODELS=1` recommended | Already on the machine; one command to pull models. |
| Chat model | Qwen 3.5 4B (`qwen3.5:4b`), called with `reasoning_effort: "none"` so it never thinks before answering. Warmed with `keep_alive: 30m` before "ready" | Small and quick: first text in about 0.3 s. Gemma 4 E4B was the first pick, but its Ollama build is 9.6 GB and breaks AC-7; Qwen with thinking on took 11 s per reply. |
| Text to speech | Kokoro (82M, ONNX on CPU) through Pipecat's Kokoro service, default an American English female voice (exact id in `bot/models.md`) | Natural English voices at a tiny size; CPU leaves the GPU to Whisper and the chat model. |
| Speaking early | A bot owned text aggregator for the TTS (wiring and rule below): the first spoken chunk of each reply may end at a clause break; every later chunk is a full sentence, as Pipecat does by default | Kokoro needs 0.40 s for a short clause against 1.02 s for a full sentence, and the chat model reaches a comma sooner than a full stop. Later chunks stay whole sentences, so the voice keeps a natural rhythm. |
| Window shell | Tauri 2 (2.13 or newer), single window, quit on last window close; the Rust side spawns the bot itself with `std::process::Command`, so no shell plugin is installed | Native WKWebView window of a few MB; you already have Rust. |
| Window UI | React + TypeScript on Vite, with Pipecat's React client and SmallWebRTC client transport | Typed hooks for connection state, transcripts, and bot events; a base for the later releases. |
| JS package manager | pnpm | Already installed and the default path in Tauri and Vite docs. |
| Model setup | `scripts/setup` downloads the selected STT model (Parakeet by default, Whisper only when `STT_ENGINE=whisper`), Kokoro, Silero, and Smart Turn weights, runs `uv sync`, and `ollama pull`s the chat model; at runtime `HF_HUB_OFFLINE=1` | Nothing downloads during a conversation; a missing model fails loudly instead of hanging on the network. |
| Local storage | Not decided here; spec for feature 3 (data model) | Release 1 keeps nothing on disk. |
| Observability | Bot logs through loguru to stdout; the window writes them to `~/Library/Logs/english-skills/bot.log` (rotated at 5 MB, 3 files kept). One line per turn with the latency from the start of your silence (the VAD stop moment minus `stop_secs`) to the first TTS audio frame | You can see where latency goes without any hosted tool. |

**Process shape**

```
Tauri window (app/)                              Python bot (bot/)
  React UI ── SmallWebRTC client  <──WebRTC audio──>  SmallWebRTC transport
  mic (echoCancellation, noiseSuppression,            Silero VAD + Smart Turn v3
       autoGainControl on) + speaker                  Parakeet STT (MLX)
  Rust: pick free port + token, spawn, watch,  ────>  Ollama chat (OpenAI API)
        kill process group on exit                    Kokoro TTS
  HTTP to 127.0.0.1:BOT_PORT with token header        parent watchdog: exit if the app dies
```

**Lifecycle**

1. At launch the Rust side picks a free localhost port and a random token, then spawns `bot/.venv/bin/python -m tutor_bot` in its own process group with `BOT_PORT`, `BOT_TOKEN`, and the config below.
2. The bot starts uvicorn first, caps the MLX buffer cache, then loads only the selected STT model (Parakeet by default; Whisper is never loaded alongside it), Kokoro, Silero, and Smart Turn in a background task, then sends Ollama a one token warm up request.
3. The window polls `/health` every 500 ms: `loading` → `ready`, or `missing` (shown as AC-3, polling continues), or 90 s timeout / child exit → "the bot failed" with log path and Restart (no automatic restart loop).
4. On quit (Cmd+Q, last window closed, `RunEvent::Exit`) the Rust side sends SIGTERM to the bot's process group, then SIGKILL after 3 s.
5. The bot watches its parent process id once a second and exits if the parent is gone (covers crashes and dev mode Ctrl+C).
6. If the WebRTC connection drops (for example after the Mac sleeps), the window shows "disconnected" and reconnects with a fresh offer when you press Start again.

**Bot HTTP surface** (all on `127.0.0.1`, every request carries `Authorization: Bearer <BOT_TOKEN>`; Host must be `127.0.0.1:<port>`, Origin must be the Tauri origin)

| Endpoint | Method | Key inputs | Key outputs | Key errors |
|---|---|---|---|---|
| `/health` | GET | none | `{status: "loading" \| "ready" \| "missing", missing: ["ollama" \| "model" \| "stt_model"], fix: "<command>"}`, probed again on every call | 401 bad token |
| `/api/offer` | POST | WebRTC SDP offer, `pc_id` (optional, for renegotiation) | SDP answer, `pc_id` | 401 bad token, 409 a session is already live, 503 not ready |

The bot's CORS allows only the Tauri origins (`tauri://localhost`, and `http://localhost:1420` for the Vite dev server). The app's CSP adds `connect-src http://127.0.0.1:*`.

**Value sourcing**

| Action | Value | Source |
|---|---|---|
| Spawn bot | port | the Rust side binds port 0 to get a free port, passes it as `BOT_PORT` and to the web view |
| Spawn bot | token | random 32 bytes per launch, generated by the Rust side, passed as `BOT_TOKEN` and to the web view |
| Spawn bot | paths to `uv`, the repo, and Ollama | `~/Library/Application Support/english-skills/config.toml`, written by `scripts/setup` (an app opened from Finder does not inherit the terminal's PATH) |
| Health | which dependency is missing, and its fix | the bot probes `OLLAMA_BASE_URL/models` and checks `LLM_MODEL`; fix is `ollama serve` or `ollama pull <tag>`. If the selected STT model is not in the Hugging Face cache, `missing` holds `stt_model` and the fix is `scripts/setup` |
| Chat request | model name | `LLM_MODEL`, default from `bot/models.md` |
| Speak | voice | `TTS_VOICE`, default from `bot/models.md` |
| Transcribe | STT engine and model | `STT_ENGINE` (`parakeet` default, or `whisper`), with `PARAKEET_REPO` or `WHISPER_REPO`, defaults in `bot/models.md` |
| End the turn | how long to wait for the transcript | the engine's `ttfs_p99_latency`: 1.5 s for Parakeet (measured 0.17 s for 5 s of speech, 0.66 s for 30 s, 1.0 s for 45 s), 2.5 s for Whisper (measured 1.1 s warm); the turn still ends as soon as the transcript arrives |
| Speak early | where the first chunk ends | the first `,` `;` or `:` that is followed by a space (never between digits, so "1,000" and "10:30" stay whole), once the chunk holds at least 2 whitespace separated words and 12 characters; else the sentence end |
| Turn timing log | per stage times of a turn | the `TurnTimer` observer: transcript, turn end, first chat text, first TTS audio, bot speaking, each counted from the VAD stop |
| Echo hint | VAD fired while the bot was speaking and no words were transcribed | the bot sends an app message `echo_suspected` to the window |
| Latency log | start of your silence to first audio | VAD stop timestamp minus `stop_secs`, to the first TTS audio frame |

**Configuration required** (defaults in `.env.example`, committed; real values in `.env`, ignored):
- `BOT_PORT`, `BOT_TOKEN`: set by the app at spawn, never by hand.
- `OLLAMA_BASE_URL`: default `http://127.0.0.1:11434/v1`.
- `LLM_MODEL`, `TTS_VOICE`: model tag and voice id.
- `STT_ENGINE` (`parakeet` or `whisper`), `PARAKEET_REPO`, `WHISPER_REPO`: which recognizer runs, and its model id.
- `VAD_CONFIDENCE`, `VAD_START_SECS`, `VAD_STOP_SECS`, `VAD_MIN_VOLUME`: tunable turn detection.
- `HF_HUB_OFFLINE=1`: set at runtime.
- `src-tauri/Info.plist` with `NSMicrophoneUsageDescription`, and `src-tauri/Entitlements.plist` with `com.apple.security.device.audio-input`.

**Repository layout**: `app/` (Tauri + React, with `app/src-tauri/`), `bot/` (uv project, package `tutor_bot`, plus `bot/models.md` with exact model ids and tags), `scripts/setup`, `.env.example`, `.gitignore`, and a README run section.

**Security model**: single user, local only. Loopback bind, a per launch bearer token, and Host and Origin checks, so neither another machine nor a web page in your browser can open a session. No network calls besides Ollama on localhost. The window holds no shell or process permission: the bot is spawned by the app's own Rust code, and the web view can only call the app's four commands.

**Latency budget**: from the start of your silence to the tutor's first spoken word. Target and ceiling, read from the `Turn timing` log (VAD stop minus `stop_secs` to the first TTS audio frame) over the 3 replayed probe turns plus 10 turns of your own voice: median at most 1.5 s, and the 95th percentile at most 2.0 s; feature 5 turns this into its latency criterion. Planned split: VAD silence 0.2 s, transcript and turn end 0.3 s, first chat text up to the first comma 0.35 s, first clause audio from Kokoro 0.4 s, transport 0.05 s, about 1.3 s in all. Measured before this update (Whisper turbo, full sentence first): 2.5 to 3.5 s, with transcription about 1.1 s and the first sentence plus Kokoro 1.0 to 2.0 s. The `Turn timing` log line shows the real split on every turn. Kokoro on CoreML was measured no faster than on the CPU, so it stays on the CPU. Transcription and Kokoro run off the event loop in worker threads; MLX's buffer cache is capped once at startup, before any model loads, for whichever engine runs (`mx.set_cache_limit`, 256 MB), so the recognizer does not hold memory it no longer needs; AC-7 is measured with the cap on.

**`ParakeetSTTService` contract** (`bot/src/tutor_bot/speech.py`): a `SegmentedSTTService` with `wants_wav_segments` false and `segment_sample_rate` 16000. It loads `PARAKEET_REPO` once with `parakeet_mlx.from_pretrained` (bf16), transcribes each segment's float32 samples in a worker thread (`asyncio.to_thread`; if the library only takes a path, a temporary WAV file is written and deleted in a `finally`), and yields one finalized `TranscriptionFrame` with `Language.EN`, no interim frames. An empty or whitespace only result yields nothing and is logged, so the LLM is not called; the turn ends through the stop strategy's timeout with no reply.

**First chunk aggregator** (same file): a `SimpleTextAggregator` subclass that applies the speaking early rule, installed by a `KokoroTTSService` subclass that replaces `_text_aggregator` after `super().__init__()`. The first chunk flag resets at every `LLMFullResponseStartFrame` and after every interruption, so a reply after barge in also starts early. This touches a private Pipecat attribute: pin Pipecat in the lockfile and check this class on every Pipecat upgrade.

## Consequences

**Positive**:
- Fully offline and free to run; nothing leaves the Mac.
- Every stage is a swappable Pipecat service, so changing the voice, the model, or the recognizer is a config change.
- The window stays tiny, and the React base fits the later releases.

**Negative / tradeoffs**:
- Echo cancellation and WebRTC loopback in WKWebView are unverified; the fallbacks are headphones (echo) and the WebSocket transport (connection).
- Several GB of RAM in use while talking, which is a lot on a 16 GB Mac with other apps open; AC-7 checks it.
- Two runtimes to maintain (Python and Rust/TypeScript), and the app only runs on this machine after `scripts/setup`; it is not a shareable bundle.
- The microphone flow is only testable in a built debug bundle, which slows the edit and check loop.
- A 4B model keeps latency low but gives simpler, sometimes less accurate corrections than a larger one.
- Parakeet v2 is English only and was checked on synthetic voices (two Portuguese voices speaking English), not yet on your own voice; Whisper stays one env var away.
- Parakeet holds about 0.8 GB more GPU memory than Whisper turbo (1.28 GB against 0.47 GB), which brings bot plus Ollama to about 8.7 GB, close to AC-7's 9 GB.
- Parakeet's weights are CC-BY-4.0, so the README and `bot/models.md` must credit NVIDIA.

**Neutral**:
- Setup downloads several GB of models once (Parakeet alone is 4.6 GB on disk).
- Packaging the bot as a real sidecar binary is deferred with "Packaged app for others".

## Follow-up

- [x] Confirm and record in `bot/models.md` the model ids and Pipecat extras (done in the scaffold; Qwen 3.5 4B replaced Gemma 4 E4B).
- [ ] Record Parakeet in `bot/models.md` and the README, with the CC-BY-4.0 credit.
- [x] Run the WebRTC and echo spike first in the scaffold (AC-6): WebRTC connects offline; the echo test gave 0 false voice starts in about 34 s (speakers or headphones not yet confirmed).
- [x] Measure memory (AC-7) and the real latency split once the loop works: 7.9 GB bot plus Ollama; split in the latency budget above.
- [ ] Measure memory again with Parakeet (AC-7), replay the recorded turns and talk 10 turns yourself (median at most 1.5 s, 95th percentile at most 2.0 s), and confirm the transcript keeps your mistakes. Parakeet is accepted only after this check with your real voice; if it mishears you, set `STT_ENGINE=whisper`.
- [ ] Measure the chat model's first text at turn 20 of one conversation (the prompt grows with the history); cap the history if it pushes the median over 1.5 s.
- [ ] Listen for a choppy break between the first clause and the rest of the reply; if it sounds wrong, raise the 12 character minimum.
- [ ] Record the installed skills in root `AGENTS.md` `## Agent skills` (`/audit`), with `MCP servers: none` (Tauri MCP and Ollama MCP were offered and deferred, not declined).
- [x] Ollama's MLX backend: already in use (`ollama ps` shows the `mlx` runner).

## Rationale

See [rationale.md](rationale.md).
