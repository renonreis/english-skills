# 0001. Local voice pipeline behind a thin Tauri window

**Date**: 2026-12-02
**Status**: In Progress

## Summary

The tutor runs as two local processes on your Mac. A Python voice bot (built on Pipecat, a framework that chains speech recognition, a chat model, and speech synthesis) does the listening, thinking, and speaking. A small Tauri window (a native macOS window that shows a web page) owns the microphone and speaker, shows the interface, and starts and stops the bot for you. Everything runs offline: Whisper on the Mac's GPU hears you, a small model in Ollama answers, and Kokoro speaks.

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
| Voice framework | Pipecat (`pipecat-ai`, 1.17 or newer, pinned in the lockfile) with the extras for WebRTC, Silero, local Smart Turn, MLX Whisper, and Kokoro | Ready pieces for every stage plus barge in (you can interrupt the tutor) by default. |
| Bot HTTP server | FastAPI on uvicorn, started before any model loads | `/health` must answer "loading" while models load, and it carries the WebRTC offer endpoint. |
| Transport | Pipecat SmallWebRTC (local peer to peer WebRTC), `iceServers: []`, one session at a time | Pipecat's default client and server path, with Opus audio; no STUN keeps it offline. A second connection is refused while one is live. |
| Voice activity and turn end | Silero VAD (`confidence 0.7`, `start_secs 0.2`, `stop_secs 0.2`, `min_volume 0.6`, all tunable by env) plus Smart Turn v3 local (Pipecat's default stop strategy) | VAD notices that you are speaking; Smart Turn decides you finished your thought, so pauses while you look for a word do not cut you off. |
| Speech to text | Whisper large-v3-turbo, 4 bit, through Pipecat's MLX Whisper service | Runs on the M4 GPU and handles a Brazilian accent far better than small English only models. |
| Chat model server | Ollama (already installed, 0.40.x), OpenAI compatible endpoint, `OLLAMA_MAX_LOADED_MODELS=1` recommended | Already on the machine; one command to pull models. |
| Chat model | Gemma 4 E4B instruct, 4 bit (exact tag in `bot/models.md`); fallback Qwen 3.5 4B with thinking off. Warmed with `keep_alive: 30m` before "ready" | Small and quick, with no hidden "thinking" step that adds silence. Warming avoids a slow first reply. |
| Text to speech | Kokoro (82M, ONNX on CPU) through Pipecat's Kokoro service, default an American English female voice (exact id in `bot/models.md`) | Natural English voices at a tiny size; CPU leaves the GPU to Whisper and the chat model. |
| Speaking early | Pipecat's sentence aggregation, tuned so the first spoken piece may end at a comma | Cuts the silence at the start of every reply. |
| Window shell | Tauri 2 (2.13 or newer), single window, quit on last window close; shell plugin scoped to the one bot command | Native WKWebView window of a few MB; you already have Rust. |
| Window UI | React + TypeScript on Vite, with Pipecat's React client and SmallWebRTC client transport | Typed hooks for connection state, transcripts, and bot events; a base for the later releases. |
| JS package manager | pnpm | Already installed and the default path in Tauri and Vite docs. |
| Model setup | `scripts/setup` downloads Whisper, Kokoro, Silero, and Smart Turn weights, runs `uv sync`, and `ollama pull`s the chat model; at runtime `HF_HUB_OFFLINE=1` | Nothing downloads during a conversation; a missing model fails loudly instead of hanging on the network. |
| Local storage | Not decided here; spec for feature 3 (data model) | Release 1 keeps nothing on disk. |
| Observability | Bot logs through loguru to stdout; the window writes them to `~/Library/Logs/english-skills/bot.log` (rotated at 5 MB, 3 files kept). One line per turn with the latency from the start of your silence (the VAD stop moment minus `stop_secs`) to the first TTS audio frame | You can see where latency goes without any hosted tool. |

**Process shape**

```
Tauri window (app/)                              Python bot (bot/)
  React UI ── SmallWebRTC client  <──WebRTC audio──>  SmallWebRTC transport
  mic (echoCancellation, noiseSuppression,            Silero VAD + Smart Turn v3
       autoGainControl on) + speaker                  MLX Whisper STT
  Rust: pick free port + token, spawn, watch,  ────>  Ollama chat (OpenAI API)
        kill process group on exit                    Kokoro TTS
  HTTP to 127.0.0.1:BOT_PORT with token header        parent watchdog: exit if the app dies
```

**Lifecycle**

1. At launch the Rust side picks a free localhost port and a random token, then spawns `bot/.venv/bin/python -m tutor_bot` in its own process group with `BOT_PORT`, `BOT_TOKEN`, and the config below.
2. The bot starts uvicorn first, then loads Whisper, Kokoro, Silero, and Smart Turn in a background task, then sends Ollama a one token warm up request.
3. The window polls `/health` every 500 ms: `loading` → `ready`, or `missing` (shown as AC-3, polling continues), or 90 s timeout / child exit → "the bot failed" with log path and Restart (no automatic restart loop).
4. On quit (Cmd+Q, last window closed, `RunEvent::Exit`) the Rust side sends SIGTERM to the bot's process group, then SIGKILL after 3 s.
5. The bot watches its parent process id once a second and exits if the parent is gone (covers crashes and dev mode Ctrl+C).
6. If the WebRTC connection drops (for example after the Mac sleeps), the window shows "disconnected" and reconnects with a fresh offer when you press Start again.

**Bot HTTP surface** (all on `127.0.0.1`, every request carries `Authorization: Bearer <BOT_TOKEN>`; Host must be `127.0.0.1:<port>`, Origin must be the Tauri origin)

| Endpoint | Method | Key inputs | Key outputs | Key errors |
|---|---|---|---|---|
| `/health` | GET | none | `{status: "loading" \| "ready" \| "missing", missing: ["ollama" \| "model"], fix: "<command>"}`, probed again on every call | 401 bad token |
| `/api/offer` | POST | WebRTC SDP offer, `pc_id` (optional, for renegotiation) | SDP answer, `pc_id` | 401 bad token, 409 a session is already live, 503 not ready |

The bot's CORS allows only the Tauri origins (`tauri://localhost`, and `http://localhost:1420` for the Vite dev server). The app's CSP adds `connect-src http://127.0.0.1:*`.

**Value sourcing**

| Action | Value | Source |
|---|---|---|
| Spawn bot | port | the Rust side binds port 0 to get a free port, passes it as `BOT_PORT` and to the web view |
| Spawn bot | token | random 32 bytes per launch, generated by the Rust side, passed as `BOT_TOKEN` and to the web view |
| Spawn bot | paths to `uv`, the repo, and Ollama | `~/Library/Application Support/english-skills/config.toml`, written by `scripts/setup` (an app opened from Finder does not inherit the terminal's PATH) |
| Health | which dependency is missing, and its fix | the bot probes `OLLAMA_BASE_URL/models` and checks `LLM_MODEL`; fix is `ollama serve` or `ollama pull <tag>` |
| Chat request | model name | `LLM_MODEL`, default from `bot/models.md` |
| Speak | voice | `TTS_VOICE`, default from `bot/models.md` |
| Echo hint | VAD fired while the bot was speaking and no words were transcribed | the bot sends an app message `echo_suspected` to the window |
| Latency log | start of your silence to first audio | VAD stop timestamp minus `stop_secs`, to the first TTS audio frame |

**Configuration required** (defaults in `.env.example`, committed; real values in `.env`, ignored):
- `BOT_PORT`, `BOT_TOKEN`: set by the app at spawn, never by hand.
- `OLLAMA_BASE_URL`: default `http://127.0.0.1:11434/v1`.
- `LLM_MODEL`, `TTS_VOICE`: model tag and voice id.
- `VAD_CONFIDENCE`, `VAD_START_SECS`, `VAD_STOP_SECS`, `VAD_MIN_VOLUME`: tunable turn detection.
- `HF_HUB_OFFLINE=1`: set at runtime.
- `src-tauri/Info.plist` with `NSMicrophoneUsageDescription`, and `src-tauri/Entitlements.plist` with `com.apple.security.device.audio-input`.

**Repository layout**: `app/` (Tauri + React, with `app/src-tauri/`), `bot/` (uv project, package `tutor_bot`, plus `bot/models.md` with exact model ids and tags), `scripts/setup`, `.env.example`, `.gitignore`, and a README run section.

**Security model**: single user, local only. Loopback bind, a per launch bearer token, and Host and Origin checks, so neither another machine nor a web page in your browser can open a session. No network calls besides Ollama on localhost. The shell plugin permission allows only the one bot command.

**Latency budget**: from the start of your silence to the tutor's first spoken word, at most 1.5 s on the M4 (rough split: turn detection 0.4 s, transcription 0.3 s, first chat tokens 0.5 s, first speech audio 0.3 s). This split is unmeasured; feature 5 makes the 1.5 s an acceptance criterion and the per turn log shows the real split. Whisper and the chat model share the GPU, so transcription and Kokoro run off the event loop in worker threads.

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

**Neutral**:
- Setup downloads several GB of models once.
- Packaging the bot as a real sidecar binary is deferred with "Packaged app for others".

## Follow-up

- [ ] Confirm and record in `bot/models.md`: the Gemma 4 E4B Ollama tag (and the Qwen 3.5 4B fallback), the MLX Whisper large-v3-turbo 4 bit model id, the Kokoro voice id, and the Pipecat extras names, when scaffolding.
- [ ] Run the WebRTC and echo spike first in the scaffold and record the result here (AC-6).
- [ ] Measure memory (AC-7) and the real latency split once the loop works.
- [ ] Record the installed skills in root `AGENTS.md` `## Agent skills` (`/audit`), with `MCP servers: none` (Tauri MCP and Ollama MCP were offered and deferred, not declined).
- [ ] Ollama's MLX backend is optional today; try it if latency is over budget.

## Rationale

See [rationale.md](rationale.md).
