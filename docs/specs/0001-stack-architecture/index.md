# 0001. Local voice pipeline behind a thin Tauri window

**Date**: 2026-12-02 (latency update 2026-12-02: Parakeet replaces Whisper, first chunk at the comma, Qwen confirmed; memory and first chunk fix 2026-12-02: Qwen GGUF on a private Ollama with its prompt cache off, first chunk capped at 8 words, markdown filtered before speech; budget revision 2026-12-02: 2.0 s median and 2.5 s ceiling on a quiet Mac, first chunk cap 6 words; speech model spike 2026-12-03 (tag corrected during the build: `phonon:latest`, since `phonon:31m-en` has only the `default` voice): Phonon, a streaming voice served by the private Ollama, replaces Kokoro, which stays as a fallback; the end to end LFM3-Audio model was measured and not adopted)
**Status**: In Progress

## Summary

The tutor runs as two local processes on your Mac. A Python voice bot (built on Pipecat, a framework that chains speech recognition, a chat model, and speech synthesis) does the listening, thinking, and speaking. A small Tauri window (a native macOS window that shows a web page) owns the microphone and speaker, shows the interface, and starts and stops the bot for you. Everything runs offline: Parakeet on the Mac's GPU hears you, a small model answers through a private Ollama server that the bot starts and stops itself, and Phonon (a small voice model on that same server that starts playing while it is still generating) speaks.

## Requirements

**User stories**:
- As the learner, I want to open one app and be talking to the tutor in seconds, without starting anything by hand.
- As the learner, I want the whole conversation to stay on my Mac, with no account and no internet.

**Acceptance criteria** (observable once the scaffold is built; the conversation itself is feature 5). "Warm machine" means every model is already on disk (setup ran) and no bot process is running.
- **AC-1**: Opening the app starts the bot; the window shows "starting", then "ready" within 60 s on a warm machine. "Ready" means models loaded and the chat model warmed in Ollama. If not ready within 90 s, or the bot exits, the window shows "the bot failed" with the log file path and a Restart button.
- **AC-2**: Quitting the app (Cmd+Q, or closing its only window) stops the bot within 5 s; `pgrep -f tutor_bot` then returns nothing. If the app itself is killed or crashes, the bot exits on its own within 5 s.
- **AC-3**: If Ollama is not installed, or the chat model or the speech model is not pulled, the window names which one is missing and the command that fixes it, and recovers to "ready" by itself once you fix it, without restarting the app. If the bot's private Ollama server exits, the bot starts it again on the next health probe, so the window returns to "ready" by itself.
- **AC-4**: In a built debug bundle (`tauri build --debug`), the first microphone request shows the macOS permission prompt with the app's reason text; after Allow, the bot receives live audio. If you deny it, the window shows a "microphone blocked" state with a button that opens the Privacy & Security settings.
- **AC-5**: The bot listens only on `127.0.0.1` (`lsof -iTCP -sTCP:LISTEN` shows no other address), and a request without the per launch token is refused with 401.
- **AC-6**: In the built bundle the WebRTC connection to the bot is established offline (no STUN server). With speakers (no headphones), a 30 s test clip played by the window at normal volume while you stay silent produces zero "user started speaking" events in the bot log. If it produces any, the window shows a "use headphones" hint (the agreed plan B) and the result is noted in Follow-up.
- **AC-7**: While talking, total memory of the bot plus its private Ollama (the server and its model runner) stays under 9 GB and macOS swap does not keep growing over a 10 minute session.

## Decision

**Chosen option**: Option 1: Pipecat bot over local WebRTC, inside a Tauri 2 window.

Two processes in one repository: a Python Pipecat bot (`bot/`) and a Tauri 2 + React window (`app/`) that spawns it, connects to it over local WebRTC, and owns the audio devices. If WebRTC cannot connect inside WKWebView, the fallback is Pipecat's WebSocket transport (Option 2), not Electron.

**Implementation skills**: `init` (`pipecat-ai/skills`, `.claude/skills/init/`) · `tauri-v2` (`nodnarbnitram/claude-code-extensions`, `.claude/skills/tauri-v2/`) · `uv` (`astral-sh/agent-plugins`, `.claude/skills/uv/`) · `ollama` (`balloob/llm-skills`, `.claude/skills/ollama/`)

## Proposed stack

| Layer | Choice | Reason |
|---|---|---|
| Architecture | Two local processes: window (UI, audio devices) and bot (voice pipeline), one repo | The web view gives echo cancellation for free, and Python is where the voice models live. |
| Bot language and runtime | Python 3.12, pinned and managed by uv; the app runs the synced `bot/.venv/bin/python` directly | The system Python (3.15) is too new for many audio and ML wheels. Running the venv's python (not `uv run`) means killing the process really kills the bot. |
| Voice framework | Pipecat (`pipecat-ai`, 1.17 or newer, pinned in the lockfile) with the extras for WebRTC, Silero, local Smart Turn, MLX Whisper (fallback only), and Kokoro (fallback only), plus `parakeet-mlx` as a direct dependency | Ready pieces for every stage plus barge in (you can interrupt the tutor) by default. |
| Bot HTTP server | FastAPI on uvicorn, started before any model loads | `/health` must answer "loading" while models load, and it carries the WebRTC offer endpoint. |
| Transport | Pipecat SmallWebRTC (local peer to peer WebRTC), `iceServers: []`, one session at a time | Pipecat's default client and server path, with Opus audio; no STUN keeps it offline. A second connection is refused while one is live. |
| Voice activity and turn end | Silero VAD (`confidence 0.7`, `start_secs 0.2`, `stop_secs 0.2`, `min_volume 0.6`, all tunable by env) plus Smart Turn v3 local (Pipecat's default stop strategy) | VAD notices that you are speaking; Smart Turn decides you finished your thought, so pauses while you look for a word do not cut you off. |
| Speech to text | Parakeet TDT 0.6B v2 (`mlx-community/parakeet-tdt-0.6b-v2`, bf16) through `parakeet-mlx`, wrapped in a small bot owned `SegmentedSTTService` (`ParakeetSTTService`, contract below), `ttfs_p99_latency` 1.5 s. Fallback: Whisper large-v3-turbo 4 bit through Pipecat's MLX Whisper service, `ttfs_p99_latency` 2.5 s, chosen with `STT_ENGINE=whisper` | Measured on the M4: 0.16 s median per learner sentence against 1.11 s for Whisper turbo, with the same accuracy, and it keeps learner mistakes verbatim ("I go", "she don't") so the tutor can recast them. Moonshine medium was faster than Whisper but changed words. |
| Model server | A private Ollama server owned by the bot, serving the chat model and the speech model: the installed `ollama` binary (0.40.9 or newer, for speech) run as `ollama serve` on a free `127.0.0.1` port, with `LLAMA_ARG_CACHE_RAM=0`, `OLLAMA_MAX_LOADED_MODELS=2` (chat plus speech), `OLLAMA_NO_CLOUD=1`, `OLLAMA_KEEP_ALIVE=-1`, and `OLLAMA_NOPRUNE=1`, sharing your downloaded models (read only); OpenAI compatible endpoint. Your own Ollama, if you run one, is never touched | Only an environment variable on the server process turns off llama.cpp's RAM prompt cache, which otherwise grows by about 60 MB per turn up to 8 GB. Owning the server means the setting always holds and the app no longer needs you to start Ollama. |
| Chat model | Qwen 3.5 4B GGUF (`qwen3.5:4b-q4_K_M`, served by Ollama's llama.cpp runner), called with `reasoning_effort: "none"` so it never thinks before answering. Warmed with one token before "ready" and kept loaded for as long as the private server runs (`OLLAMA_KEEP_ALIVE=-1`) | Small and quick: first text in about 0.5 s, steady to turn 20. The MLX build (`qwen3.5:4b`, nvfp4) answers 0.13 s sooner but its runner keeps about 100 MB per turn with no cap, which breaks AC-7 in a 10 minute talk. Gemma 4 E4B was the first pick, but its Ollama build is 9.6 GB; Qwen with thinking on took 11 s per reply. |
| Text to speech | Phonon 31M English with Gradium's English voice pack (`phonon:latest`, 40 voices, Apache 2.0 per its license layer, about 0.2 to 0.35 GB loaded) on the private Ollama, through its OpenAI compatible `/v1/audio/speech` endpoint as streamed 24 kHz PCM, voice `Freya`, wrapped in a small bot owned `PhononTTSService` (contract below), with Pipecat's markdown transform on its input. Fallback: Kokoro (82M, ONNX on CPU, voice `af_heart`) through the existing Kokoro service, chosen with `TTS_ENGINE=kokoro` | Measured on the M4: a 15 word reply fully synthesized in 0.12 s alone and 0.28 s while the chat model generates, against 0.97 s alone for Kokoro, and audio starts as it is generated. Memory stays flat over 60 replies. `phonon:31m-en` is the same checkpoint without the voice pack (only `default`); the 40M checkpoints are separate tags under a noncommercial license. The fallback costs nothing at runtime and covers a Phonon regression on an Ollama upgrade. |
| Speaking early | A bot owned text aggregator for the TTS (wiring and rule below): the first spoken chunk of each reply ends at a clause break, or after 6 words if no break comes first; every later chunk is a full sentence, as Pipecat does by default | The chat model writes about 13 chunks per second, so waiting for a full first sentence costs up to a second; the first chunk goes to the voice as soon as it can stand alone. With Kokoro (about 65 ms per word, nothing plays until the chunk is done) the cap also bounds synthesis time. Later chunks stay whole sentences, so the voice keeps a natural rhythm. |
| Window shell | Tauri 2 (2.13 or newer), single window, quit on last window close; the Rust side spawns the bot itself with `std::process::Command`, so no shell plugin is installed | Native WKWebView window of a few MB; you already have Rust. |
| Window UI | React + TypeScript on Vite, with Pipecat's React client and SmallWebRTC client transport | Typed hooks for connection state, transcripts, and bot events; a base for the later releases. |
| JS package manager | pnpm | Already installed and the default path in Tauri and Vite docs. |
| Model setup | `scripts/setup` downloads the selected STT model (Parakeet by default, Whisper only when `STT_ENGINE=whisper`), Kokoro only when `TTS_ENGINE=kokoro`, Silero, and Smart Turn weights, runs `uv sync`, checks that `ollama --version` is 0.40.9 or newer (else it stops with `brew upgrade ollama`), and `ollama pull`s the chat model and, unless `TTS_ENGINE=kokoro`, the exact `TTS_MODEL` tag (through your running Ollama, or a temporary `ollama serve` that it stops afterwards). It writes the engines, models, and voice it set up into `config.toml`, so the app always runs what setup downloaded; switching engines means running setup again with the variable set (for example `TTS_ENGINE=kokoro scripts/setup`). At runtime `HF_HUB_OFFLINE=1` | Nothing downloads during a conversation; a missing model fails loudly instead of hanging on the network. |
| Local storage | Not decided here; spec for feature 3 (data model) | Release 1 keeps nothing on disk. |
| Observability | Bot logs through loguru to stdout; the window writes them to `~/Library/Logs/english-skills/bot.log` (rotated at 5 MB, 3 files kept). One line per turn with the latency from the start of your silence (the VAD stop moment minus `stop_secs`) to the first TTS audio frame | You can see where latency goes without any hosted tool. |

**Process shape**

```
Tauri window (app/)                              Python bot (bot/)
  React UI ── SmallWebRTC client  <──WebRTC audio──>  SmallWebRTC transport
  mic (echoCancellation, noiseSuppression,            Silero VAD + Smart Turn v3
       autoGainControl on) + speaker                  Parakeet STT (MLX)
  Rust: pick free port + token, spawn, watch,  ────>  chat via private `ollama serve` (child, OpenAI API)
        kill process group on exit                    markdown filter → Phonon TTS (same private Ollama)
  HTTP to 127.0.0.1:BOT_PORT with token header        parent watchdog: exit if the app dies
```

**Lifecycle**

1. At launch the Rust side picks a free localhost port and a random token, then spawns `bot/.venv/bin/python -m tutor_bot` in its own process group with `BOT_PORT`, `BOT_TOKEN`, and the config below.
2. The bot starts uvicorn first, caps the MLX buffer cache, starts its private Ollama server (`ollama serve` as a child in the bot's own process group, on a free port, environment below), then loads only the selected STT model (Parakeet by default; Whisper is never loaded alongside it), Kokoro only when `TTS_ENGINE=kokoro`, Silero, and Smart Turn in a background task, then warms the models in series: a one token chat request first, then, with Phonon, one short speech request (`"Hi."`, with the configured voice) under the same timeout, so both runners are loaded before "ready".
3. The window polls `/health` every 500 ms: `loading` → `ready`, or `missing` (shown as AC-3, polling continues), or 90 s timeout / child exit → "the bot failed" with log path and Restart (no automatic restart loop).
4. On quit (Cmd+Q, last window closed, `RunEvent::Exit`) the Rust side sends SIGTERM to the bot's process group, then SIGKILL after 3 s. The private Ollama server and its model runner are in that group, so they stop with the bot.
5. The bot watches its parent process id once a second and exits if the parent is gone (covers crashes and dev mode Ctrl+C); on any exit it terminates its private Ollama server first.
6. If the WebRTC connection drops (for example after the Mac sleeps), the window shows "disconnected" and reconnects with a fresh offer when you press Start again.

**Bot HTTP surface** (all on `127.0.0.1`, every request carries `Authorization: Bearer <BOT_TOKEN>`; Host must be `127.0.0.1:<port>`, Origin must be the Tauri origin)

| Endpoint | Method | Key inputs | Key outputs | Key errors |
|---|---|---|---|---|
| `/health` | GET | none | `{status: "loading" \| "ready" \| "missing", missing: ["ollama" \| "ollama_server" \| "model" \| "tts_model" \| "tts_speech" \| "stt_model"], fix: "<command>"}`, probed again on every call | 401 bad token |
| `/api/offer` | POST | WebRTC SDP offer, `pc_id` (optional, for renegotiation) | SDP answer, `pc_id` | 401 bad token, 409 a session is already live, 503 not ready |

The bot's CORS allows only the Tauri origins (`tauri://localhost`, and `http://localhost:1420` for the Vite dev server). The app's CSP adds `connect-src http://127.0.0.1:*`.

**Value sourcing**

| Action | Value | Source |
|---|---|---|
| Spawn bot | port | the Rust side binds port 0 to get a free port, passes it as `BOT_PORT` and to the web view |
| Spawn bot | token | random 32 bytes per launch, generated by the Rust side, passed as `BOT_TOKEN` and to the web view |
| Spawn bot | paths to `uv`, the repo, and Ollama; the engines, models, and voice | `~/Library/Application Support/english-skills/config.toml`, written by `scripts/setup` (an app opened from Finder does not inherit the terminal's PATH or variables): `repo`, `python`, `ollama`, `llm_model`, `stt_engine`, `tts_engine`, `tts_model`, `tts_voice`; the Rust side passes each one present as `LLM_MODEL`, `STT_ENGINE`, `TTS_ENGINE`, `TTS_MODEL`, `TTS_VOICE` (`SetupConfig` in `app/src-tauri/src/bot.rs`, every new field optional so an old `config.toml` still loads) |
| Health | which dependency is missing, and its fix | the bot checks that `OLLAMA_BIN` exists (else `missing` holds `ollama`, fix `brew install ollama && scripts/setup`), probes its private server's `/v1/models` (a server that is not answering is started again, and health answers `loading` meanwhile), and checks `LLM_MODEL` there (else `model`, fix `ollama pull <tag>`) and, with Phonon, `TTS_MODEL` (else `tts_model`, fix `ollama pull <tag>`). A server that misses its 20 s deadline, or the restart limit, gives `missing` with `ollama_server` and the fix `see ~/Library/Logs/english-skills/bot.log`. The bot keeps the set of warmed models; it is emptied at the same points as today (a server found gone, a missing model, a chat or speech error that restarts the server), and health stays `loading` until every model the engine needs is warm again. A speech warm up answered with a 4xx (an Ollama without speech support, or a voice the model does not have) is terminal: `missing` holds `tts_speech` and the fix is `brew upgrade ollama, or set tts_engine = "kokoro" in config.toml`; a 5xx or a connection error is retried on the next probe while health answers `loading`. When several items are missing, `fix` joins their commands with ` && ` (duplicates once), and the window shows one line per item. If the selected STT model is not in the Hugging Face cache, `missing` holds `stt_model` and the fix is `scripts/setup` |
| Chat request | model name | `LLM_MODEL`, default from `bot/models.md` |
| Speak | engine, model, and voice | `TTS_ENGINE` (`phonon` default, or `kokoro`); `TTS_MODEL` (`phonon:latest`, the only tag that carries Freya; `scripts/setup` checks after every pull that its license is Apache 2.0, so `latest` can never move Sam to a noncommercial checkpoint unnoticed); `TTS_VOICE`, default per engine from `bot/models.md` (`Freya` for Phonon, `af_heart` for Kokoro) |
| Speak | where Phonon audio comes from | `POST <private Ollama>/v1/audio/speech` with `model`, `input` (the chunk), `voice`, `response_format: "pcm"`; the streamed body is 16 bit mono PCM at 24 kHz, the pipeline's output rate. No `speed` or `instructions` field (Ollama answers 400 to them) |
| Transcribe | STT engine and model | `STT_ENGINE` (`parakeet` default, or `whisper`), with `PARAKEET_REPO` or `WHISPER_REPO`, defaults in `bot/models.md` |
| End the turn | how long to wait for the transcript | the engine's `ttfs_p99_latency`: 1.5 s for Parakeet (measured 0.17 s for 5 s of speech, 0.66 s for 30 s, 1.0 s for 45 s), 2.5 s for Whisper (measured 1.1 s warm); the turn still ends as soon as the transcript arrives |
| Private Ollama | its port | the bot binds port 0 on `127.0.0.1` for a free port, then passes it as `OLLAMA_HOST=127.0.0.1:<port>` to `ollama serve`; if the server reports the address in use, the bot picks a new free port and tries again (up to 3 times). The port then stays the same for the bot's lifetime, restarts included, so the chat client's base URL `http://127.0.0.1:<port>/v1` never changes |
| Private Ollama | when it is up | `/api/version` polled every 200 ms, deadline 20 s from spawn |
| Private Ollama | restart limit | at most 3 restarts in any 60 s; past that the bot stops restarting and health reports `ollama_server` until the app restarts |
| Private Ollama | binary, models folder, and settings | binary: the `ollama` path that `scripts/setup` writes to `config.toml`, passed by the Rust side as `OLLAMA_BIN` (when unset, as in `scripts/probe/run`, the bot looks `ollama` up on its PATH); models: inherited `OLLAMA_MODELS`, else Ollama's default `~/.ollama/models` (the folder your own Ollama uses, so nothing downloads twice); settings: `LLAMA_ARG_CACHE_RAM=0` (RAM prompt cache off), `OLLAMA_MAX_LOADED_MODELS=2` (the chat model and Phonon stay loaded together; with `TTS_ENGINE=kokoro` only one is ever loaded), `OLLAMA_NO_CLOUD=1` (no calls to ollama.com), `OLLAMA_KEEP_ALIVE=-1` (the model never unloads mid conversation; the server dies with the app anyway), and `OLLAMA_NOPRUNE=1` (it never deletes model files your own Ollama may be writing), constants in the bot; it only reads the models folder, never pulls; its output goes to the bot log |
| Speak early | where the first chunk ends | the first `,` `;` or `:` that is followed by a space (never between digits, so "1,000" and "10:30" stay whole), once the chunk holds at least 2 whitespace separated words and 12 characters; else the first whitespace after the 6th complete word (`FIRST_CHUNK_MAX_WORDS` = 6, words counted with `split()` as in the 2 word minimum), or the sentence end, whichever comes first; a clause break before the 6th word wins |
| Speak | text the voice reads | the aggregated chunk after Pipecat's `strip_markdown` transform (asterisks, headings, and list marks removed), for either engine |
| Turn timing log | per stage times of a turn | the `TurnTimer` observer: transcript, turn end, first chat text, first TTS audio, bot speaking, each counted from the VAD stop |
| Echo hint | VAD fired while the bot was speaking and no words were transcribed | the bot sends an app message `echo_suspected` to the window |
| Latency log | start of your silence to first audio | VAD stop timestamp minus `stop_secs`, to the first TTS audio frame |

**Configuration required** (defaults in `.env.example`, committed; real values in `.env`, ignored):
- `BOT_PORT`, `BOT_TOKEN`: set by the app at spawn, never by hand.
- `OLLAMA_BIN`: path to the `ollama` binary, set by the app from `config.toml`. `OLLAMA_BASE_URL` is removed: the bot always talks to its own private server.
- `LLM_MODEL`: chat model tag.
- `TTS_ENGINE` (`phonon` or `kokoro`), `TTS_MODEL`, `TTS_VOICE`: which voice engine runs, the Phonon tag, and the voice name. The app passes them from `config.toml` (written by `scripts/setup`), like `STT_ENGINE` and `LLM_MODEL`.
- `STT_ENGINE` (`parakeet` or `whisper`), `PARAKEET_REPO`, `WHISPER_REPO`: which recognizer runs, and its model id.
- `VAD_CONFIDENCE`, `VAD_START_SECS`, `VAD_STOP_SECS`, `VAD_MIN_VOLUME`: tunable turn detection.
- `HF_HUB_OFFLINE=1`: set at runtime.
- `src-tauri/Info.plist` with `NSMicrophoneUsageDescription`, and `src-tauri/Entitlements.plist` with `com.apple.security.device.audio-input`.

**Repository layout**: `app/` (Tauri + React, with `app/src-tauri/`), `bot/` (uv project, package `tutor_bot`, plus `bot/models.md` with exact model ids and tags), `scripts/setup`, `.env.example`, `.gitignore`, and a README run section.

**Security model**: single user, local only. Loopback bind, a per launch bearer token, and Host and Origin checks, so neither another machine nor a web page in your browser can open a session. No network calls besides the private Ollama server on localhost, which runs with its cloud features off. The window holds no shell or process permission: the bot is spawned by the app's own Rust code, and the web view can only call the app's four commands.

**Latency budget**: from the start of your silence to the tutor's first spoken word. Target and ceiling, read from the `Turn timing` log (VAD stop minus `stop_secs` to the first TTS audio frame) over the 3 replayed probe turns plus 10 turns of your own voice: median at most 2.0 s, and the worst turn (the 95th percentile once there are 20 or more turns) at most 2.5 s, on a quiet Mac; feature 5 turns this into its latency criterion. A quiet Mac means the 1 minute load average from `uptime` is under 4 when the run starts (heavy apps such as a browser with busy tabs closed); `scripts/probe/run` prints it and marks a run on a busier machine as not counting. The 1.5 s goal of the latency update stays the aim; Phonon is the change meant to reach it. Expected split with Phonon, worst case: VAD silence 0.2 s, transcript and turn end 0.2 to 0.4 s, first chat text 0.3 to 0.6 s, text up to the 6th word 0.3 s, first Phonon audio under 0.1 s, about 1.4 s; this is a plan, not a measurement, so the budget stays 2.0 s and 2.5 s until `scripts/probe/run` confirms it on a quiet Mac, and a later revision may tighten it to 1.5 s (Follow-up). Planned split with Kokoro (the fallback) for the worst case, a first chunk cut at the 6th word: VAD silence 0.2 s, transcript and turn end 0.2 to 0.4 s, first chat text 0.3 to 0.6 s after that, text up to the 6th word 0.3 s, Kokoro about 0.6 s while the chat model keeps generating, about 1.9 s, under the 2.5 s ceiling; replies that open with a clause break come in sooner, which keeps the median under 2.0 s. Measured with the 8 word cap and the GGUF model on a quiet Mac: median about 1.9 s, worst 2.45 s; under load (load average 16, swap nearly full) 2.0 to 4.3 s, because Kokoro and the chat model then compete with every other app. Measured before this update (Whisper turbo, full sentence first): 2.5 to 3.5 s, with transcription about 1.1 s and the first sentence plus Kokoro 1.0 to 2.0 s. The `Turn timing` log line shows the real split on every turn. Kokoro on CoreML was measured no faster than on the CPU, so it stays on the CPU. Kokoro inside the bot runs as fast as alone (0.43 s against 0.46 s for a 5 word chunk); its time grows with the chunk, which is why the first chunk is capped. Transcription and Kokoro run off the event loop in worker threads; MLX's buffer cache is capped once at startup, before any model loads, for whichever engine runs (`mx.set_cache_limit`, 256 MB), so the recognizer does not hold memory it no longer needs; AC-7 is measured with the cap on. The private Ollama server runs with llama.cpp's RAM prompt cache off, so the model runner stays flat over a session (measured 1.36 GB over 6 sessions of 6 turns, besides the 3.3 GB model file it maps from disk).

**`ParakeetSTTService` contract** (`bot/src/tutor_bot/speech.py`): a `SegmentedSTTService` with `wants_wav_segments` false and `segment_sample_rate` 16000. It loads `PARAKEET_REPO` once with `parakeet_mlx.from_pretrained` (bf16), transcribes each segment's float32 samples in a worker thread (`asyncio.to_thread`; if the library only takes a path, a temporary WAV file is written and deleted in a `finally`), and yields one finalized `TranscriptionFrame` with `Language.EN`, no interim frames. An empty or whitespace only result yields nothing and is logged, so the LLM is not called; the turn ends through the stop strategy's timeout with no reply.

**Private Ollama contract** (`bot/src/tutor_bot/ollama_server.py`): starts `OLLAMA_BIN serve` with the environment in Value sourcing, in the bot's process group (never `start_new_session` or `setsid`, so the app's group kill reaches it and its `llama-server` runner), before readiness probes it; waits for `/api/version` per Value sourcing; restarts it, within the restart limit, when a health probe finds it gone or a chat request fails because the server or its runner died; terminates it (SIGTERM, then SIGKILL after 3 s) when the bot stops, including when the parent watcher finds the app gone (dev mode Ctrl+C has no group kill, so this path matters). Its stdout and stderr go to the bot log with an `ollama` prefix; after the first warm up the bot looks for `prompt cache is disabled` in that output and logs an ERROR if it is missing (the cache setting stopped reaching the runner, so AC-7 is at risk). It exposes the base URL and the native API root; readiness, the warm up, and the chat service take both from it, never from the environment.

**`PhononTTSService` contract** (`bot/src/tutor_bot/speech.py`): a Pipecat `TTSService` subclass built like the Kokoro service: `sample_rate=24000`, `push_start_frame=True`, `push_stop_frames=True`, `can_generate_metrics()` true. `run_tts` opens `client.stream("POST", ".../v1/audio/speech", ...)` on one shared `httpx.AsyncClient` (Value sourcing for the body) and passes `response.aiter_bytes()` to Pipecat's `_stream_audio_frames_from_iterator(..., in_sample_rate=24000, context_id=...)`, which keeps whole 16 bit samples across reads (a final odd byte is padded with zero, which is inaudible). The TTFB metric stops on the first frame and again in a `finally`, so an empty or failed answer never leaves it open. It takes the base URL from the private Ollama object, never from the environment. On barge in, Pipecat cancels the generator, and leaving the `async with` closes the HTTP stream (Phonon may finish that chunk on the server; at 31M that cost is negligible). A connection error is retried once (the keep alive connection may be dead after a server restart); after that, or on a non 200 answer, it logs, yields an `ErrorFrame`, and that chunk is skipped while the reply goes on. Pipecat's own `OpenAITTSService` is not used and not subclassed: its voice check sits inside `run_tts` and accepts only OpenAI's voice names, so a subclass would rewrite `run_tts` anyway.

**Model error watch** (`bot/src/tutor_bot/pipeline.py`): the chat error watcher becomes one observer for both model services: an `ErrorFrame` pushed by the chat service or by `PhononTTSService` logs a warning and runs the same callback as today (empty the warmed set, `ensure_running`). The window gets no new message; a lost chunk is heard as a shorter reply.

**Files the speech model change touches**: `bot/src/tutor_bot/speech.py` (the new service; the aggregator mixin shared by both engines), `bot/src/tutor_bot/pipeline.py` (pick the TTS by `TTS_ENGINE`; the model error watch), `bot/src/tutor_bot/config.py` (`TTS_ENGINES = ("phonon", "kokoro")` validated like `STT_ENGINES`, so an unknown engine stops the bot at start; one dict of per engine defaults, `{"phonon": ("phonon:31m-en", "Freya"), "kokoro": (None, "af_heart")}`, used only when the variable is unset, as in `scripts/probe/run`), `bot/src/tutor_bot/ollama_server.py` (`OLLAMA_MAX_LOADED_MODELS=2`; `check_cache_off` stays tied to the chat warm up, since only the llama.cpp runner prints that line), `bot/src/tutor_bot/readiness.py` (the warmed set, the `tts_model` and `tts_speech` checks, the speech warm up; Kokoro files required only for `kokoro`; the `tts_model` name compared the same way as the chat model's), `app/src-tauri/src/bot.rs` (the new optional `config.toml` fields), `app/src/App.tsx` (one line per missing item; `tts_model`: "The tutor's voice model is not downloaded."; `tts_speech`: "This Ollama cannot speak with the tutor's voice."), `scripts/setup` (the version check, pull the exact `TTS_MODEL` and stop unless `ollama show --license` starts with the Apache License, Kokoro only for `kokoro`, write the engines, models, and voice into `config.toml`), `.env.example`, `bot/models.md` (Phonon row with its Apache 2.0 credit, Kokoro marked fallback), and the README. `scripts/probe/run` keeps working unchanged.

**Files the budget revision touches**: `FIRST_CHUNK_MAX_WORDS` in `bot/src/tutor_bot/speech.py` becomes 6; `scripts/probe/run` prints the 1 minute load average at start, the targets `median <= 2.0, ceiling 2.5`, and `NOT COUNTED (load average N >= 4)` when the machine is busy.

**Files the model and URL change touches**: the default tag `qwen3.5:4b-q4_K_M` goes in `bot/src/tutor_bot/config.py` (`DEFAULT_LLM_MODEL`), `scripts/setup` (`LLM_MODEL`), and `bot/models.md` (tag and size, 3.3 GB); `config.toml` holds `llm_model` from the last setup, so you run `scripts/setup` again once (the README says so). `OLLAMA_BASE_URL`, `ollama_base_url`, and `ollama_root` leave `config.py` and `.env.example`; tests that set them change with it. `scripts/probe/run` keeps working unchanged: the bot starts its private server with `ollama` from the PATH.

**Setup and Ollama**: `scripts/setup` pulls through your Ollama on `127.0.0.1:11434` when it answers; otherwise it starts a temporary `ollama serve` on a free port, waits for it, pulls, and stops it with a `trap` on exit.

**First chunk aggregator** (same file as the STT service): a `SimpleTextAggregator` subclass that applies the speaking early rule, installed by both voice services through one mixin (`EarlyFirstChunkMixin`, listed before the Pipecat base class so its `_handle_llm_response_start` runs first), which replaces `_text_aggregator` after `super().__init__()` and passes the markdown transform. The first chunk flag resets at every `LLMFullResponseStartFrame` and after every interruption, so a reply after barge in also starts early. The 6 word cap applies only to the first chunk and only when no clause break came first: the chunk ends at the whitespace after its 6th word, the cut text keeps its words intact, and the rest of the reply continues as full sentences. The markdown filter goes in through the TTS service's `text_transforms` argument (`("*", strip_markdown)`; Pipecat 1.14 replaced `MarkdownTextFilter` with it), not inside the aggregator. This touches a private Pipecat attribute: pin Pipecat in the lockfile and check this class on every Pipecat upgrade.

## Consequences

**Positive**:
- Fully offline and free to run; nothing leaves the Mac.
- Every stage is a swappable Pipecat service, so changing the voice, the model, or the recognizer is a config change.
- The window stays tiny, and the React base fits the later releases.
- The voice no longer competes with the chat model for the CPU: Phonon on the GPU is fast enough that synthesis leaves the critical path (0.28 s for a whole 15 word reply while the chat model generates).

**Negative / tradeoffs**:
- Echo cancellation and WebRTC loopback in WKWebView are unverified; the fallbacks are headphones (echo) and the WebSocket transport (connection).
- Several GB of RAM in use while talking, which is a lot on a 16 GB Mac with other apps open; AC-7 checks it.
- Two runtimes to maintain (Python and Rust/TypeScript), and the app only runs on this machine after `scripts/setup`; it is not a shareable bundle.
- The microphone flow is only testable in a built debug bundle, which slows the edit and check loop.
- A 4B model keeps latency low but gives simpler, sometimes less accurate corrections than a larger one.
- Parakeet v2 is English only and was checked on synthetic voices (two Portuguese voices speaking English), not yet on your own voice; Whisper stays one env var away.
- Parakeet holds about 0.8 GB more GPU memory than Whisper turbo (1.28 GB against 0.47 GB); with the MLX chat model that measured about 8.7 GB, close to AC-7's 9 GB. The GGUF model lowers it (runner 1.36 GB plus the mapped model file), to be measured again.
- Parakeet's weights are CC-BY-4.0, so the README and `bot/models.md` must credit NVIDIA.
- The GGUF chat model answers about 0.13 s later than the MLX build, which uses part of the latency budget the cap freed.
- The bot now owns a third process tree (`ollama serve` and its `llama-server` runner) that it must start, restart, and stop; a crash that skips cleanup can leave it running until the process group is killed.
- If you also run your own Ollama with a model loaded, that memory is outside AC-7 but still competes for the Mac's 16 GB.
- With the RAM prompt cache off, each session's first turn processes the whole prompt (measured 0.51 s first text, no worse than later turns).
- A first chunk cut at the 6th word can end mid phrase (more often than at 8), with a falling tone where the sentence goes on.
- The fix depends on llama.cpp reading `LLAMA_ARG_CACHE_RAM` inside Ollama's runner, an internal detail that an Ollama upgrade could change.
- Speech now depends on Ollama's speech support (0.40.9 or newer, Apple Silicon only), which is weeks old; an Ollama upgrade could break it, and `TTS_ENGINE=kokoro` is the way back.
- The private server holds a second model runner (Phonon, about 0.2 to 0.35 GB) and one more process for the group kill to reach.
- `phonon:latest` is a moving tag: a future pull can change the voice pack or the checkpoint (the license check catches only a license change); Phonon's voices are less tested than Kokoro's; the voice was picked from one sample sentence, not a full conversation.
- Sam's voice changes for anyone used to Kokoro's `af_heart`.
- Two TTS engines to keep working; the fallback path is only exercised when someone sets `TTS_ENGINE=kokoro`.

**Neutral**:
- Setup downloads several GB of models once (Parakeet alone is 4.6 GB on disk).
- You no longer start Ollama yourself for this app; it only needs to be installed.
- Packaging the bot as a real sidecar binary is deferred with "Packaged app for others".

## Follow-up

- [x] Confirm and record in `bot/models.md` the model ids and Pipecat extras (done in the scaffold; Qwen 3.5 4B replaced Gemma 4 E4B).
- [ ] Record Parakeet in `bot/models.md` and the README, with the CC-BY-4.0 credit.
- [x] Run the WebRTC and echo spike first in the scaffold (AC-6): WebRTC connects offline; the echo test gave 0 false voice starts in about 34 s (speakers or headphones not yet confirmed).
- [x] Measure memory (AC-7) and the real latency split once the loop works: 7.9 GB bot plus Ollama; split in the latency budget above.
- [ ] Measure memory again with Parakeet (AC-7), replay the recorded turns and talk 10 turns yourself on a quiet Mac (median at most 2.0 s, worst at most 2.5 s), and confirm the transcript keeps your mistakes. Parakeet is accepted only after this check with your real voice; if it mishears you, set `STT_ENGINE=whisper`.
- [ ] Measure the chat model's first text at turn 20 of one conversation (the prompt grows with the history); cap the history if it pushes the median over 2.0 s.
- [ ] Listen for a choppy break between the first clause and the rest of the reply; if it sounds wrong, raise the 12 character minimum.
- [ ] Record the installed skills in root `AGENTS.md` `## Agent skills` (`/audit`), with `MCP servers: none` (Tauri MCP and Ollama MCP were offered and deferred, not declined).
- [x] Ollama's MLX backend: was in use (`ollama ps` showed the `mlx` runner); replaced by the GGUF build on the llama.cpp runner (memory fix, 2026-12-02).
- [ ] Measure AC-7 again with the private Ollama: 10 minutes of talk, bot plus `ollama serve` plus its `llama-server` runner under 9 GB, and the runner flat after the first turns.
- [x] Run `scripts/probe/run` with the GGUF model and the 8 word cap: missed 1.5 s (median about 1.9 s on a quiet Mac). The MTP build (`qwen3.5:4b-mtp-q4_K_M`) was measured and is no faster; the budget was revised to 2.0 s and 2.5 s and the cap lowered to 6 words (2026-12-02).
- [ ] Run `scripts/probe/run` on a quiet Mac with the 6 word cap: median at most 2.0 s and worst at most 2.5 s, load average under 4.
- [x] Spike a streaming TTS to reach the 1.5 s goal: Phonon measured 0.28 s for a whole 15 word reply under chat load, flat memory over 60 replies; adopted with Kokoro as fallback (2026-12-03). The end to end LFM3-Audio-2B was measured in the same spike and not adopted (rationale).
- [ ] After the Phonon build, run `scripts/probe/run` on a quiet Mac; if the median is at most 1.5 s and the worst at most 2.0 s over the probe plus 10 turns of your voice, revise the budget to those numbers (`/architect`).
- [ ] Listen to Freya over 10 turns of real conversation; if it tires or mispronounces, try Harper (`TTS_VOICE`), and record the pick in `bot/models.md`.
- [ ] On every Ollama or Pipecat upgrade: check that `/v1/audio/speech` still streams Phonon (health shows `tts_speech` if not), and run `TTS_ENGINE=kokoro scripts/probe/run` so the fallback stays alive; `TTS_ENGINE=kokoro` is the way back.
- [ ] Feature 5 (the conversation): turn the 10 seeded mistakes of the spike ("Yesterday I go…", "I am living here since two years"…) into the recast acceptance check. The current chat model gave 3 natural recasts out of 10 (it ignored the mistake, or corrected it out loud); the target is 8 out of 10.
- [ ] After feature 5's prompt work, run the same 10 sentence test on `lfm3-audio:2b` (audio in, text out, about 0.12 s to first text against 0.66 s for Parakeet plus the chat model); adopt it as the listening and chat model only if it reaches 8 of 10 recasts and a transcript of your words stays available. If it fails again, remove it by hand with `ollama rm lfm3-audio:2b` (2 GB, in the models folder your own Ollama shares; nothing prunes it automatically, and `OLLAMA_NOPRUNE=1` keeps the private server from touching it).
- [ ] Consider `qwen3.5:2b-q4_K_M` (1.9 GB) if the chat model stays the slow stage: measure latency and check 20 recasts against the 4B first.
- [ ] Remove the MTP build with `ollama rm qwen3.5:4b-mtp-q4_K_M` (4.1 GB), unused.
- [ ] Listen for the cut at the 6th word; if it sounds broken, raise the cap to 8 words and measure again.
- [ ] Check on every Ollama upgrade that its runner still reads `LLAMA_ARG_CACHE_RAM` (the bot log shows `prompt cache is disabled`).
- [ ] Feature 5 (the conversation): reword the prompt so the tutor never speaks meta text such as "Note: I corrected…" or "Here is a recast:" (seen in 1 to 2 of 20 replies; a prompt line alone did not reduce it).
- [ ] Remove the MLX `qwen3.5:4b` model with `ollama rm` once the GGUF build is accepted (4.0 GB on disk), if no other app uses it.

## Rationale

See [rationale.md](rationale.md).
