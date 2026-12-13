# 0004. Gemini Live as the tutor's voice engine

**Date**: 2026-12-08
**Status**: In Progress

## Summary

The tutor stops running its own speech, chat, and voice models and hands the whole conversation to Google's Gemini Live (`gemini-4-live`), one cloud model that hears you, answers, and speaks. The window, the bot process, its `/health` check, and the WebRTC link stay as they are; only the engine behind them changes. Your API key lives in the macOS Keychain (the system's password store), Gemini's own voice detection decides when your turn ends, and context compression (Gemini dropping the oldest part of the talk once it grows past a limit) keeps long talks inside the free tier. Every way it can fail (no key, a bad key, no internet, a free tier limit) reaches the window as a plain line with the fix.

## Requirements

**User stories**:
- As the learner, I want to press Start and talk to Sam on Gemini Live, so the tutor answers fast, waits through my pauses, and recasts my mistakes.
- As the learner, I want my API key stored safely once, so I never paste it into a file and it never shows up in a log.
- As the learner, when the key is missing or bad, the internet is down, or a free tier limit hits, I want the window to tell me plainly what happened and what to do.
- As the learner, I want a long practice talk to keep going past 15 minutes instead of ending on a limit.
- As the learner, I want the window to remind me, before I talk, that the free tier lets Google use what I say.
- As the developer, I want one log line per reply with its latency, so I can tell whether the engine is still fast.

**Acceptance criteria** (checked in the built debug app and with the commands in [verify.md](verify.md)):
- **AC-1**: With a valid key and internet, Start connects to `gemini-4-live` (voice `Kore`, language `en-US`, `thinking_level` MINIMAL, the tutor prompt in `persona.py`, `persona_v4` until spec 0005 replaces it with `PERSONA_V5`), Sam greets you in one short sentence, and you hold a spoken conversation of at least 10 turns in the real app.
- **AC-2**: `scripts/setup` stores the key in the login Keychain (service `english-skills`, account `gemini_api_key`) through the `security` tool's own hidden prompt, and skips that step when the item already exists, unless you run `scripts/setup --key`. The bot reads the key with `/usr/bin/security find-generic-password -w` and holds it only in memory. The key never appears in `config.toml`, the repo, any process's arguments or environment, any `repr`, or `bot.log` (`scripts/check-key-not-logged` prints 0 matches after a talk). Tracebacks and exception texts cannot carry it either: loguru runs with `diagnose=False` and `backtrace=False`, and a log filter masks the key's value and any `AIza` key pattern.
- **AC-3**: With no key in the Keychain, the window shows Setup needed with the row for `gemini_key` and the command `scripts/setup --key`; once you add the key, the window reaches Ready by itself within 10 s, with no restart.
- **AC-4**: With a key Google rejects, `/health` reports `gemini_key_invalid` with the command `scripts/setup --key`, and recovers by itself within 10 s once a valid key replaces it.
- **AC-5**: With the internet off, `/health` reports `internet` (no command) and the window reaches Ready by itself within 10 s of the internet coming back. A Google server error reports `gemini_down` (no command, recovers by itself). A model id Google does not offer to the key reports `gemini_model` (no command; you fix `gemini_model` in `config.toml`, then quit and open the app again).
- **AC-6**: When a talk ends on Gemini's side (the connection is lost past Pipecat's 3 retries, a free tier limit, or a key revoked mid talk), the talk stops, the window shows Disconnected with one plain line saying why, and Start begins a fresh talk. After a free tier limit, `/health` reports `gemini_quota` (no command) for 60 s, then Ready.
- **AC-7**: Context compression is on (sliding window, trigger 8,000 tokens). A 20 minute talk with a turn about every 15 s runs to the end without hitting the 15 minute audio cap or the 65,000 tokens per minute limit. When Gemini rolls the connection over (about every 10 minutes), the bot reconnects with the session resumption handle, logs `Gemini session resumed`, and Sam still knows what you said in the last minute.
- **AC-8**: Gemini's server VAD (voice activity detection, its own judgment of when you speak) decides turns, with Google's defaults. A pause of 1.5 to 2.0 s in the middle of your sentence does not make Sam answer. Speaking over Sam stops its voice within 1.0 s. The window receives `UserStartedSpeaking` and `UserStoppedSpeaking` from Gemini's voice activity signals, so its listening state still works.
- **AC-9**: Reply latency, from your last loud mic chunk inside the turn (between Gemini's `ACTIVITY_START` and `ACTIVITY_END`) to the first reply audio frame the bot sends down to the transport, has a median of at most 1.5 s and a maximum of at most 2.0 s, over the probe's turns and over at least 10 turns of a real talk.
- **AC-10**: The bot logs one `Gemini turn:` line per reply (latency, Gemini's end of turn wait, context tokens, what Gemini heard, what Sam said), one `Gemini barge in:` line per interruption, and one `Gemini session resumed` line per rollover. `TurnTimer` and the `Turn timing` lines are gone.
- **AC-11**: When an `InterruptionFrame` cuts Sam off and none of your words follow within 3.0 s (`ECHO_GRACE_SECS`, tuned in verify), the bot sends `echo_suspected` and the window shows the existing headphones notice. The echo test button and its messages are gone. (Spec 0005 AC-8 moves the start of the 3.0 s window from the cut to the end of your turn after it.)
- **AC-12**: The local engine is gone: `scripts/setup` downloads no model and no longer needs Ollama; the repo holds no Ollama, Parakeet, Whisper, Kokoro, Phonon, Silero, or Smart Turn code or dependency; the bot starts no child process except `security`. When old models are still on disk, setup ends by printing the commands that delete them, and deletes nothing itself.
- **AC-13**: `scripts/probe/run` (app closed) makes its synthetic learner turns with macOS `say`, plays them through the bot to Gemini, and prints the latency summary against AC-9.
- **AC-14**: Ready's line says "Press Start and say hello. Free tier: Google may use what you say to improve its products.", Starting says "Checking your Gemini key and connection.", and no window text says the app is offline or runs on this Mac.

## Decision

**Chosen option**: Option 2: Replace the local pipeline with Pipecat's `GeminiLiveLLMService` on server VAD, in one pass.

The pipeline becomes `transport.input() -> user_agg -> Gemini4LiveService -> transport.output() -> assistant_agg`, keyed from the Keychain, with compression and session resumption on, and `/health` reporting Gemini's state instead of the local models'.

**Implementation skills**: `gemini-live-api-dev` (`google-gemini/gemini-skills`, `.claude/skills/gemini-live-api-dev/`) · `init` (`pipecat-ai/skills`, `.claude/skills/init/`) · `uv` (`astral-sh/agent-plugins`, `.claude/skills/uv/`) · `tauri-v2` (`nodnarbnitram/claude-code-extensions`, `.claude/skills/tauri-v2/`)

## Feature design

**Data model sketch**: none. Nothing is kept on disk. The only new stored value is the Keychain item (service `english-skills`, account `gemini_api_key`, label `English Skills Gemini API key`), written by `security` and read by the bot.

**The engine** (`bot/src/tutor_bot/gemini.py`, replaces `pipeline.py`):
- `Gemini4LiveService(GeminiLiveLLMService)`, a thin subclass with two changes to Pipecat 1.17 (1.18 still has the first):
  - `_is_gemini_3` returns true for major version 3 or higher, so `gemini-4-live` skips the Gemini 2.5 context seeding workarounds.
  - It overrides `_reconnect`: when `_session_resumption_handle` is set before it calls the parent, it logs `Gemini session resumed` after the parent returns. A socket close (the rollover about every 10 minutes included) reaches Pipecat as an `APIError` from `google-genai`'s receive, so `_handle_connection_lost` calls `_reconnect` with the newest handle. `go_away` messages are ignored: the close that follows already reconnects.
  - It overrides `_send_user_audio` with a 10 s limit. A lossy upload can hold the send for seconds and still deliver it, or block it for good while the socket stays open, which mutes the talk and makes its close time out. Past the limit it aborts the socket, Pipecat reconnects, and that reconnect drops the resumption handle (Gemini refuses it while it still holds the stuck session, 1008), so Pipecat seeds a new session with the talk so far. The new session is then sent the mic audio since Gemini last ended a turn of yours (at most 60 s, without the quiet before the first sound and after the last), so what you said during the stall is not lost; words Gemini had already transcribed from that turn can show twice.
  - It handles `voice_activity` server messages (which 1.17 ignores) by overriding `_handle_server_message` (it handles `voice_activity`, then calls the parent): `ACTIVITY_START` pushes `UserStartedSpeakingFrame` downstream, `ACTIVITY_END` pushes `UserStoppedSpeakingFrame` downstream. Neither is an interruption; Gemini's own `interrupted` signal still triggers barge in. The decision (which message maps to which frame) is a pure function, `activity_frame(message) -> Frame | None`.
- Settings: `model` from `GEMINI_MODEL`, `voice` from `GEMINI_VOICE`, `language` `en-US`, `thinking` `ThinkingConfig(thinking_level="MINIMAL")` set explicitly (Pipecat otherwise forces LOW), `context_window_compression` `{"enabled": True, "trigger_tokens": GEMINI_CONTEXT_TRIGGER_TOKENS}`, `vad` left unset (server VAD with Google's defaults), `http_options=HttpOptions(api_version="v1beta")` (the SDK default `v1` gives HTTP 404 on the Live socket).
- `system_instruction` is `PERSONA_V4`, moved from the spike into `bot/src/tutor_bot/persona.py` as a module constant. Feature 5 owns any change to it. The old `SYSTEM_PROMPT` goes.
- Session resumption is Pipecat's: it always asks for handles and reconnects with the newest one when the socket drops (up to 3 failures in a row, reset after 10 s of a stable connection). The bot logs `Gemini session resumed` when a reconnect carries a handle.
- The user aggregator gets explicit `LLMUserAggregatorParams` with no `vad_analyzer` and `ExternalUserTurnStrategies()`, so it never starts, ends, or interrupts a turn by itself; Gemini's frames are the only turn signals. (Empty `UserTurnStrategies` lists do not do this: Pipecat 1.17 replaces them with its defaults, a VAD and a transcription start and a Smart Turn stop.) A pytest runs the frames of one turn through the aggregator and asserts exactly one `UserStartedSpeakingFrame` and one `UserStoppedSpeakingFrame` reach the output.
- `PipelineParams(enable_metrics=True, enable_usage_metrics=True)`, so `LLMUsageMetricsData` reaches the observers.
- Logging (`__main__.py`): `logger.add(sys.stdout, level=..., diagnose=False, backtrace=False, filter=mask_secrets)`, where `mask_secrets` (pure, tested with a record that holds the key inside an exception text) replaces the key's value, once known, and any `AIza[0-9A-Za-z_-]{35}` with `[key]`. The app sends the bot's stdout and stderr to `bot.log`.
- On client ready the bot asks for the greeting exactly as today (`Greet me in one short sentence and ask how my day is going.`).

**Observers** (in `gemini.py`, each a thin class whose decisions live in pure helpers tested by pytest):
- `GeminiTurnLog` replaces `TurnTimer`, as an observer. Zero point: the last mic chunk whose RMS (root mean square, the loudness of the 16 bit samples) is over `LOUD_RMS` (500), counting only chunks between the turn's `UserStartedSpeakingFrame` and `UserStoppedSpeakingFrame` (so echo or noise while Sam talks cannot move it). It records `activity_end` (the `UserStoppedSpeakingFrame` above) and `first_audio` (the first `TTSAudioRawFrame` pushed downstream after it). Latency is `first_audio` minus the zero point; a turn with no loud chunk logs `latency n/a`. It logs on `BotStoppedSpeakingFrame` (downstream copy only): `Gemini turn: latency 1.12s (activity_end +1.08s); context 5210 tokens; heard: "..."; said: "..."`. Context tokens come from the last `LLMUsageMetricsData.prompt_tokens` (`context n/a` before the first one arrives). Heard and said are the user `TranscriptionFrame` and `TTSTextFrame` texts that arrived since the previous line; a user transcript that lands after Sam starts (Pipecat flushes it on punctuation or after 0.5 s) goes on the line where it arrives. The greeting logs `Gemini greeting started` instead. An `InterruptionFrame` while Sam speaks logs `Gemini barge in: interrupted 0.48s after your voice started`.
- `EchoWatch` becomes an observer (it sees every frame wherever it is pushed): an `InterruptionFrame` while Sam speaks starts a 3.0 s window (`ECHO_GRACE_SECS`, tuned in verify); if no user `TranscriptionFrame` with text arrives in it, the bot sends the RTVI server message `{"type": "echo_suspected"}`. The echo test (`ECHO_TEST_TEXT`, the `echo_test` client message, `echo_test_result`) is removed.
- `EngineErrorWatch` replaces `ModelErrorWatch`: a fatal `ErrorFrame` from the Gemini service (Pipecat pushes one after 3 failed reconnects in a row, or on a send error; its `error` text is generic, so the classifier reads `frame.exception`, the `APIError` with the close code and reason) is classified by `classify_engine_error(exception) -> code` (pure). The watch then, in this order: stores a quota end for `/health`, sends `{"type": "engine_error", "code": code}` and awaits the send, waits 0.5 s so it leaves the transport, and cancels the worker (Pipecat's default error policy would keep it running). A quota close is retried 3 times by Pipecat before it is fatal; that is accepted. A failure before any talk starts is not an `engine_error`: it shows as `/api/offer` answering 503 with the health body.

**`/health` and the readiness check** (`bot/src/tutor_bot/readiness.py`, rewritten):

| `status` | `missing` | `fix` | When | Recovers |
|---|---|---|---|---|
| `loading` | `[]` | null | before the first check answers | by itself |
| `missing` | `["gemini_key"]` | `scripts/setup --key` | `security` exits 44 (no such item) | by itself: the key is read again on each check |
| `missing` | `["gemini_key_invalid"]` | `scripts/setup --key` | the model check answers 400 with `API_KEY_INVALID`, 401, or 403 whose body status is `PERMISSION_DENIED` | by itself |
| `missing` | `["internet"]` | null | the model check cannot connect or times out (5 s) | by itself |
| `missing` | `["gemini_down"]` | null | the model check answers 5xx, or any status this table does not name (the status and the first 200 characters of the body are logged) | by itself |
| `missing` | `["gemini_model"]` | null | the model check answers 404 | quit and open the app again |
| `missing` | `["gemini_quota"]` | null | a talk ended on a quota error, or the model check answered 429, less than 60 s ago | by itself after 60 s |
| `failed` | `["keychain"]` | the `security` error text | `security` fails with any other exit code | quit and open the app again |
| `ready` | `[]` | null | key found and the model check answered 200 | |

- The model check is `GET https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}` with the key in the `x-goog-api-key` header (never in the URL), through `httpx` with a 5 s timeout. It costs no tokens.
- Each check reads the key once (one `security` run) and calls Google once. The result is cached for 5 s, pass or fail, keyed on a hash of the key, so a new key starts a fresh check. So the window's 500 ms poll causes at most one `security` run and one call every 5 s, which keeps AC-3 to AC-5 within 10 s. `/api/offer` uses the same cached result and answers 503 with it when not ready.
- Only one check runs at a time (an `asyncio.Lock`); a poll that arrives during a check gets the previous result, or `loading` before the first.
- `classify_check(status_code | None, body) -> (missing, fix)` is pure and tested.

**`classify_engine_error`** (pure, tested with captured samples): it reads the exception's close code and message (`APIError.code`, `str(exception)`); text naming `RESOURCE_EXHAUSTED`, `quota`, or `rate limit` → `gemini_quota`; `API key`, `API_KEY_INVALID`, `PERMISSION_DENIED`, or `UNAUTHENTICATED` → `gemini_key_invalid`; a connection error (`ConnectionClosed` without a server reason, `OSError`, DNS failure, timeout) → `internet`; anything else → `gemini_error`. The build captures the real close codes and reasons in `bot/tests/data/engine_errors.json` (code and reason text only, never a key) and the pure function is tested against them.

**Window** (`app/src/App.tsx`, the smallest change; spec 0003 owns the design):
- `MISSING_TEXT` becomes:
  - `gemini_key`: "Your Gemini API key is not set."
  - `gemini_key_invalid`: "Google rejected your Gemini API key."
  - `internet`: "Gemini is not reachable. Check your internet connection."
  - `gemini_down`: "Gemini is not answering right now. It will retry by itself."
  - `gemini_model`: "This Gemini model is not available to your key."
  - `gemini_quota`: "You reached a Gemini free tier limit. Wait a minute."
  - `keychain`: "The Keychain could not be read."
- The quit and reopen rule (`App.tsx` today checks `ollama_server` and `tts_speech`) now checks `gemini_model` and `keychain`. With a command it reads "Fix: {fix}. Then quit and open the app again." as today; with `fix` null (`gemini_model`) it reads "Edit gemini_model in config.toml, then quit and open the app again."
- `engine_error` server message: the window keeps the code, and the Disconnected state shows its line from `ENGINE_ERROR_TEXT`: `gemini_quota` "The talk ended: you reached a Gemini free tier limit. Wait a minute, then press Start."; `gemini_key_invalid` "The talk ended: Google rejected your API key. Run scripts/setup --key."; `internet` "The talk ended: the connection to Gemini was lost. Check your internet, then press Start."; `gemini_error` "The talk ended: Gemini closed the session. Press Start to try again." The line clears on the next Start.
- The Echo test button and the `echo_test_result` handling go; `echo_suspected` keeps its notice.
- Copy that said local changes (spec 0003 carries it): Starting reads "Checking your Gemini key and connection.", Ready reads "Press Start and say hello. Free tier: Google may use what you say to improve its products.", and the header tag reads `free talk` in every state.
- No "free tier limit near" notice: Google sends no warning before the per minute limit, so only a talk ended by a limit is shown.

**API surface** (the bot's HTTP surface is unchanged in shape):

| Endpoint or message | Method | Key inputs | Key outputs | Auth | Key errors |
|---|---|---|---|---|---|
| `/health` | GET | none | `{status, missing, fix}` per the table above | bearer spawn token | 401 bad token |
| `/api/offer` | POST | SDP offer | SDP answer; starts one Gemini talk | bearer spawn token | 503 with the health body when not ready, 409 while the window is in a talk (a stopped one still closing does not count, and one cancelled while connecting is closed to make room) |
| `/api/offer` | PATCH | ICE candidates | `{status: "ok"}` | bearer spawn token | 401 |
| RTVI server message | out | none | `{"type": "echo_suspected"}` | inside the WebRTC session | none |
| RTVI server message | out | none | `{"type": "engine_error", "code": "gemini_quota" \| "gemini_key_invalid" \| "internet" \| "gemini_error"}` | inside the WebRTC session | none |
| Gemini model check | GET (outgoing) | `x-goog-api-key` header | 200, 400, 401, 403, 404, 429, 5xx | API key | mapped by `classify_check` |
| Gemini Live socket | WebSocket (outgoing, `v1beta`) | key, model, setup config, mic audio 16 kHz | reply audio 24 kHz, transcripts, `voice_activity`, `interrupted`, usage, resumption handles | API key | mapped by `classify_engine_error` |

**Value sourcing**:

| Action | Value produced / displayed | Source |
|---|---|---|
| Setup | the key | typed by you into `security add-generic-password -U -s english-skills -a gemini_api_key -l "English Skills Gemini API key" -w` (with `-w` last and no value, `security` prompts with hidden input twice) |
| Setup | whether to ask for the key | `security find-generic-password -s english-skills -a gemini_api_key` exit status (0 found, 44 missing), or the `--key` flag |
| Setup | which old models to list for deletion | presence of `~/.cache/huggingface/hub/models--mlx-community--parakeet-tdt-0.6b-v2`, `models--mlx-community--whisper-large-v3-turbo-q4`, `~/.cache/pipecat/kokoro-onnx`, and, if `ollama` is on PATH, `ollama list` naming `qwen3.5:4b-q4_K_M` or `phonon:latest` |
| Each readiness check (at most every 5 s) | the key | `/usr/bin/security find-generic-password -s english-skills -a gemini_api_key -w` stdout, stripped; kept in the readiness state with `repr=False`, never in `Config` |
| Session | model id | `GEMINI_MODEL` env from `config.toml` `gemini_model`, default `gemini-4-live`; `config.load()` exits if it does not start with `gemini-` |
| Session | voice | `GEMINI_VOICE` env from `config.toml` `gemini_voice`, default `Kore`; `config.load()` exits if empty or not letters only |
| Session | compression trigger | `GEMINI_CONTEXT_TRIGGER_TOKENS`, default 8,000, range 4,000 to 32,000; `config.load()` exits outside it, naming the range |
| Session | prompt | `persona.PERSONA_V4` |
| Echo watch | the window length | `ECHO_GRACE_SECS` = 3.0 in `gemini.py` |
| Session | thinking level | the constant `GEMINI_THINKING_LEVEL = "MINIMAL"` in `gemini.py` |
| Session | resumption handle | Pipecat's `_session_resumption_handle`, updated from `session_resumption_update` |
| `/health` | `status`, `missing`, `fix` | the key read plus `classify_check` on the cached model check, plus the stored quota time |
| `/health` | quota hold | the time `EngineErrorWatch` stored for a `gemini_quota` end, held `QUOTA_HOLD_SECS` = 60 s |
| Turn log | zero point | the last `InputAudioRawFrame` with RMS over `LOUD_RMS` = 500 between the turn's `UserStartedSpeakingFrame` and `UserStoppedSpeakingFrame` |
| Turn log | latency | the first downstream `TTSAudioRawFrame` after `UserStoppedSpeakingFrame`, minus the zero point |
| Turn log | Gemini's end of turn wait | `UserStoppedSpeakingFrame` from `ACTIVITY_END` minus the zero point |
| Turn log | context tokens | the last `LLMUsageMetricsData.prompt_tokens` in a `MetricsFrame` (needs `enable_usage_metrics=True`); `n/a` before the first |
| Turn log | heard and said | user `TranscriptionFrame` text and `TTSTextFrame` text since the last line |
| Window | voice state | `UserStartedSpeaking`, `UserStoppedSpeaking` (from `voice_activity`), `BotStartedSpeaking`, `BotStoppedSpeaking` |
| Window | Setup needed rows and command | `/health` `missing` and `fix`, through `MISSING_TEXT` |
| Window | Disconnected reason | the last `engine_error` code, through `ENGINE_ERROR_TEXT` |
| Probe | learner turns | `say -v Samantha -o <turn>.aiff "<line>"`, then `afconvert -f WAVE -d LEI16@48000 -c 1`, joined with the same silences as today by `make_turns.py` |
| Probe | the key | the bot's own Keychain read, as in the app (the probe passes no key) |
| Probe | pass or fail | `scripts/probe/summary` reads only the `Gemini turn:` lines (latency values; `n/a` lines are counted and listed, not timed): median at most 1.5 s, max at most 2.0 s. The `Session started (load average ...)` line and the quiet Mac gate go from the bot and the summary. |

**Key invariants**:
- The API key never leaves three places: the Keychain, the `security` pipe, and the bot's memory (then the outgoing header and socket setup). No log line, `repr`, exception message, argument list, environment variable, or file holds it.
- The bot and the window listen only on `127.0.0.1` behind the spawn token. The bot's only outside calls go to `generativelanguage.googleapis.com`: the model check and the Live socket.
- One live talk at a time (the existing 409 rule). A stopped talk goes on closing Gemini and saving its history while the next one runs, and a talk the window never got into gives its place to the next one.
- An expected failure is a `/health` value or an `engine_error` message, never a crash; an unknown error is logged with its text and reported as `gemini_error`.
- Turns are Gemini's: nothing local decides when you stopped speaking.

**Security model**: the bot stays behind the spawn token, loopback Host check, and Tauri Origin check from spec 0001. New: one secret. It sits in the login Keychain (encrypted at rest, unlocked with your Mac login); its access list allows `/usr/bin/security`, which created it, so the bot reads it without a prompt. That protects the key from file leaks, backups in plain text, and logs, not from malware running as you: any process of your user can run `security find-generic-password -w` the same way. Restricting the item to a signed app (a partition list) is out of scope for a personal tool. The key goes to Google in a header over TLS. Privacy: on the free tier Google may use what you say to improve its products and human reviewers may read it, as the scope accepts; nothing personal should be said in a talk until the paid tier lands.

**Configuration required**:
- `config.toml` (written by `scripts/setup`): `repo`, `python`, `gemini_model` (default `gemini-4-live`), `gemini_voice` (default `Kore`). The keys `ollama`, `llm_model`, `stt_engine`, `tts_engine`, `tts_model`, `tts_voice` go; an old file with them still loads (serde ignores unknown keys) and they are ignored.
- Env the app passes to the bot: `BOT_PORT`, `BOT_TOKEN`, `BOT_PARENT_PID`, `GEMINI_MODEL`, `GEMINI_VOICE`. `HF_HUB_OFFLINE` and `OLLAMA_BIN` go.
- Env for tuning only: `GEMINI_CONTEXT_TRIGGER_TOKENS` (4,000 to 32,000). `.env.example` lists these and drops the `STT_*`, `TTS_*`, `LLM_MODEL`, `VAD_*`, `SMART_TURN_*` lines.
- Dependencies: `pipecat-ai[google,runner,webrtc]==1.17.0` (the `google` extra brings `google-genai>=3.2,<4`), `fastapi`, `uvicorn`, `httpx`. `parakeet-mlx` and the `kokoro`, `local-smart-turn`, `mlx-whisper`, `openai`, `whisper` extras go.
- Keychain item: service `english-skills`, account `gemini_api_key`.

**Critical test scenarios**:
- Happy path: setup with a key, open the app, Start, a 10 turn talk with a pause in the middle of a sentence and one barge in, Stop, verifies **AC-1**, **AC-8**, **AC-10**
- Failure case: no key, then a bad key, then Wi-Fi off, each reaching Ready by itself once fixed, verifies **AC-3**, **AC-4**, **AC-5**
- Failure case: Wi-Fi off mid talk → Disconnected with the connection line (the `engine_error` arrives before the transport closes), verifies **AC-6**
- Long talk: a 20 minute talk across a connection rollover, verifies **AC-7**
- Secret: after a talk, `scripts/check-key-not-logged` prints 0, and `ps -Eww` on the bot shows no key, verifies **AC-2**
- Latency: `scripts/probe/run` passes and the real talk's lines meet the target, verifies **AC-9**, **AC-13**

## Build plan

Skateboard: the first milestone is a whole usable tutor on Gemini; the next ones make it safe, then clean, then measured.

1. **A talk on Gemini, keyed from the Keychain.** Add `persona.py`, `gemini.py` (`Gemini4LiveService` with the version fix, `v1beta`, MINIMAL thinking, compression, `voice_activity` frames; the session runner), the `pipecat-ai[google]` extra, the `GEMINI_*` config values in `config.py` with their range checks, a `keychain.read_key()` edge function, and wire `server.py` to start the Gemini session; `/health` answers `ready` when the key is found. Set the user aggregator params, `enable_usage_metrics`, and the log setup with `mask_secrets`. Pytest for `activity_frame`, `_is_gemini_3`, the config checks, one Started and one Stopped per turn through the aggregator, `mask_secrets`, and that no `Config` or state `repr` holds the key. Satisfies **AC-1**, **AC-2**, **AC-7**, **AC-8**.
2. **Setup and the app shell.** Rewrite `scripts/setup` (uv env, the Keychain step with `--key`, `config.toml` with the `gemini_*` keys, the old model cleanup commands printed only), add `scripts/check-key-not-logged` (reads the key from the Keychain into a variable and prints only `grep -c` counts over `~/Library/Logs/english-skills/bot.log*`), and update `bot.rs` (`SetupConfig` fields, the env it passes, no `HF_HUB_OFFLINE` or `OLLAMA_BIN`). Satisfies **AC-2**, **AC-12**.
3. **Health and failures.** Rewrite `readiness.py` (key read, the cached model check, `classify_check`, the quota hold), add `EngineErrorWatch` and `classify_engine_error` with captured samples (send, wait, then cancel), rewire `EchoWatch` as an observer, and update `App.tsx` (`MISSING_TEXT`, the quit and reopen codes, `ENGINE_ERROR_TEXT` on Disconnected, the echo test button removed). Pytest for both classifiers, the cache timing, and the quota hold. Also the Starting and Ready lines and the `free talk` tag. Satisfies **AC-3**, **AC-4**, **AC-5**, **AC-6**, **AC-11**, **AC-14**.
4. **Remove the local engine.** Delete `pipeline.py`, `speech.py`, `ollama_server.py`, `scripts/probe/check_turn_timer.py`, and their tests; drop the dependencies and `uv lock`; remove `HF_HUB_OFFLINE` and `cap_mlx_cache` from `__main__.py`; rewrite `bot/models.md` as the Gemini model and voice note; drop the `check_turn_timer.py` step from `.github/workflows/ci.yml`. Satisfies **AC-12**.
5. **Turn log and probe.** Add `GeminiTurnLog` (pure helpers for the RMS zero point and the line format, tested), rewrite `make_turns.py` on `say` and `afconvert`, point `scripts/probe/run` and `summary` at the `Gemini turn:` lines with the 1.5 s and 2.0 s targets (the quiet Mac load gate goes, since the work runs at Google). Satisfies **AC-9**, **AC-10**, **AC-13**.

## Consequences

**Positive**:
- No held turn tail: the spike answered 1.1 s after sentences with a 1.5 s or 2.0 s pause in them, where Smart Turn took 3.1 to 3.9 s.
- About 9 GB of models and a private Ollama server leave the Mac; setup takes seconds, and the bot no longer loads anything at start.
- Recasts landed 6 of 6 in every spike run, against 5 of 6 for the local Qwen.
- Far less bot code: no model warm up, no Ollama restarts, no MLX memory cap.

**Negative / tradeoffs**:
- The app needs the internet, and every word goes to Google. On the free tier your voice may train Google's models and human reviewers may read it.
- Sam's memory of the talk is a sliding window: with an 8,000 token trigger, roughly the last 5 minutes of audio stay in context. Something you said 10 minutes ago can be forgotten.
- Gemini's input transcript "fixes" some mistakes (the spike heard "I made" for "I make"). It is not a reliable record of your mistakes for features 6, 8, and 9.
- Gemini's voice runs about 190 words a minute, about 35% faster than the pace picked in feature 5, and the prompt barely slows it. Feature 5 owns that.
- Silence you stream counts as tokens (server VAD needs the whole stream).
- Latency is approximate: the zero point is a loudness threshold on the mic, not a model's judgment of speech.
- Pipecat 1.17 gets a subclass that overrides four private members (`_is_gemini_3`, `_handle_server_message`, `_reconnect`, `_send_user_audio`); a Pipecat upgrade must be checked against all four.
- The spike key file `~/.config/english-skills/gemini-spike.env` stays on disk by your choice, in plain text.

**Neutral**:
- The window keeps its shape; only its missing texts, the Disconnected line, and the echo test button change.
- `thinking_level` MINIMAL is a choice the spike did not measure (it ran LOW through Pipecat's default). Verify compares recasts and latency; `GEMINI_THINKING_LEVEL` is one constant to move back to LOW.
- The bot no longer calls `os.getloadavg()` for the probe's quiet Mac rule.

## Migration plan

**Strategy**: replace directly. The app has one user, nothing is stored, and the local engine stays readable in git history and spec 0001; a strangler period would mean keeping two engines and the Ollama lifecycle alive for no user.
**Phases**:
1. Milestones 1 to 3 on one branch: Gemini runs; the local code still exists but nothing calls it.
2. Milestone 4 deletes it in the same branch, before merge.
**Rollback**: revert the merge commit; then `scripts/setup` from that commit downloads the local models again (about 9 GB).
**Risks**: a Pipecat behavior the spike did not exercise (the rollover reconnect, `voice_activity` frames reaching the window) fails in the real app; verify AC-7 and AC-8 cover both before the merge.

## Stale specs and rules

- **Spec 0001**: its speech, chat, and voice models, the private Ollama contract, Smart Turn, the latency budget, the memory ceiling, and the latency probe on Kokoro are superseded by this spec. The window, the bot process lifecycle, the spawn token, `/health` as the readiness contract, and the WebRTC link stay. Marked at its top.
- **Spec 0002**: superseded by this spec. It designed the conversation on the local stack (Phonon Hadley at 0.85x, Smart Turn holds, early release, a verbatim repeat at 0.75x), none of which runs on Gemini. Feature 5's next `/architect` run carries over what still holds (`persona_v4`, recasts, asking the last question again in simpler words).
- **Spec 0003**: updated in place with this spec: the Setup needed rows for the new codes, the Disconnected reason line, the echo test states and button removed, and the mode tag no longer reading `offline`. Its held turn state (`turn_held`, `turn_resumed`) has no sender any more; spec 0005 removes it.
- **AGENTS.md** (for `/sync`, which owns it): the Summary line ("fully offline"), the Stack line (Parakeet, Qwen, Phonon, Ollama), the setup command comment ("about 9 GB"), the `check_turn_timer.py` test command, and the **Local only** rule, which becomes: "One outside service: the bot and the window listen only on `127.0.0.1` behind the spawn token; the bot's only outside calls go to Gemini at `generativelanguage.googleapis.com`. Never add another outside call, and never type, print, log, or commit the API key." Also the new skill line for `gemini-live-api-dev`.

## Follow-up

- [ ] Land the `gemini-live-api-dev` skill in the repo: it was installed during this spec run (kept on branch `docs/gemini-live-engine-spec`, commit 7811687) but `zd-gate` blocks its two `YOUR_API_KEY` placeholder lines as credentials and its guarded path needs a workflow risk approval. Decide how to land it (for example the engineer's approval plus an edited copy) before `/develop`, or install it locally with `npx skills add google-gemini/gemini-skills --skill gemini-live-api-dev`.
- [ ] `/sync` after the build: the AGENTS.md edits listed above, plus `gemini-live-api-dev` under `## Agent skills` once it is in the repo.
- [x] Feature 5 (`/architect live tutor conversation`): the conversation design on Gemini, including the voice and its speed, now that spec 0002 is superseded. Done in [spec 0005](../0005-live-tutor-conversation-gemini/index.md).
- [ ] Spec 0003's Paper artboards: add the new Setup needed rows and the Disconnected reason, and archive the echo test artboards (with 0003's build).
- [ ] On every Pipecat upgrade: check whether `_is_gemini_3` and the `voice_activity` handling are fixed upstream, and drop the overrides that are.
- [ ] The paid tier (deferred in the scope): when it comes, raise the compression trigger and review the free tier text in the window.

## Rationale

See [rationale.md](rationale.md).
