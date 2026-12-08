# 0004. Rationale: Gemini Live as the tutor's voice engine

## Context

The tutor today runs fully on your Mac (spec 0001): Parakeet hears you, Qwen 3.5 4B answers through a private Ollama server the bot starts itself, and Phonon speaks, with Silero and Smart Turn deciding when your turn ends. After talking to it, you found the turn handling slow when you pause (Smart Turn holds a sentence it judges unfinished for 3.1 to 3.9 s) and the replies less sharp than you want. A spike (PR #17, `docs/spikes/gemini-live.md` on `spike/gemini-live`) measured Google's Gemini Live (`gemini-4-live`) on the same scripted turns, and a throwaway app build (PR #19, `spike/gemini-live-app`) let you talk to it inside the window. On 2026-12-08 you chose to move the conversation to Gemini, Gemini only, on the free tier for now (scope replan, PR #20).

The forces:
- **A secret enters the project.** The bot has never held a credential beyond its own spawn token. A Gemini API key gives access to your Google quota, so it must not sit in a plain file, a log line, or a process listing. The spike read it from a file named in `config.toml`, which was fine for a throwaway build only.
- **An outside service and its failures.** Until now the only failures were local (a model not downloaded, Ollama not running), and each had a command that fixed it. Now the internet can be down, Google can reject the key, the model id can change, and the free tier can refuse a talk. The project's rule is that expected failures are values on `/health` that the window shows with a fix.
- **Free tier limits that can end a talk.** An audio session without context compression ends at 15 minutes. The free tier allows 65,000 tokens per minute for `gemini-4-live`, and every turn bills the whole context again (the spike measured audio growing about 22 tokens per second of session, silence included), so a plain session reaches that limit after about 10 to 16 minutes. The connection itself rolls over about every 10 minutes.
- **Pipecat 1.17 almost fits.** Its `GeminiLiveLLMService` replaces three local services with one, keeps the SmallWebRTC transport (so the window's echo cancellation stays), and already does session resumption and compression. But it treats `gemini-4-live` as "not Gemini 3" (it checks `== 3`), uses the SDK default API `v1` (HTTP 404 on the Live socket), forces `thinking_level` LOW on the model, and never emits `UserStartedSpeaking` or `UserStoppedSpeaking`, which the window's voice states, `TurnTimer`, and `EchoWatch` all rely on. Pipecat 1.18 (2026-12-05) still checks `== 3`.
- **The local engine leaves a large footprint to remove**: about 9 GB of models, the Ollama lifecycle in the bot, the MLX memory cap, the model warm up, the Kokoro based latency probe, and the AGENTS.md rule that the app never calls an outside service.

## Options considered

### Option 1: Keep the local engine and add Gemini as an opt in mode (hybrid)

Keep Parakeet, Qwen, and Phonon as the default and add `chat_engine = "gemini"` as the spike app build did, with both lifecycles in the bot.

**Pros**:
- Offline still works; nothing is lost if Google is down or the free tier says no.
- The spike code already exists for it.

**Cons**:
- Two engines to keep healthy: the Ollama lifecycle, model warm ups, and the MLX memory cap stay, plus everything Gemini needs.
- `/health`, the window, and the turn log need two sets of states and two latency lines.
- You already decided Gemini only; the scope moved offline mode to Deferred.

### Option 2: Replace the local pipeline with Pipecat's `GeminiLiveLLMService` on server VAD, in one pass

One pipeline (`transport.input() -> user_agg -> Gemini -> transport.output() -> assistant_agg`), a thin subclass for the 1.17 gaps, Gemini's own voice detection for turns, compression and resumption on, the key in the Keychain, and the local engine deleted.

**Pros**:
- The smallest bot that can work: no model loading, no child server, one outside service.
- Gemini's turn taking is what the spike praised: no cut in during 1.5 and 2.0 s pauses, answers 1.1 s after the end, barge in in about 0.5 s.
- Reuses Pipecat's reconnect with resumption handles instead of writing one.

**Cons**:
- Online only, and the free tier sends your voice to Google for training.
- Overrides on Pipecat private members, to recheck on every upgrade.
- Silence counts as tokens, and latency can only be measured from a loudness threshold.

### Option 3: Gemini with local turn detection (manual activity)

Keep Silero and Smart Turn locally; send audio to Gemini only while you speak, framed by `activityStart` and `activityEnd`.

**Pros**:
- Fewer input tokens (no silence streamed), so more headroom under 65,000 tokens per minute.
- Exact turn timing for the log, and `TurnTimer` keeps working.

**Cons**:
- Brings back Smart Turn's held turn wait (3.1 to 3.9 s), the main thing you wanted gone.
- Keeps the local turn models and their tuning in the bot.
- Gemini's own pause handling, the best result of the spike, goes unused.

### Option 4: Talk to the Gemini SDK directly, without Pipecat

Drop Pipecat and write the WebRTC to WebSocket bridge on `google-genai` directly, as the first spike probe did.

**Pros**:
- No private overrides; every message (`voice_activity`, `go_away`) is under your control.
- One dependency less.

**Cons**:
- Rewrites what Pipecat already does: the SmallWebRTC transport, audio resampling, playback flushing on barge in, the RTVI events the window reads, reconnects with resumption.
- More code to own for a one person project, against the AGENTS.md rule to keep the scaffold.

## Rationale

Option 2 is the one that matches the decision you already made (Gemini only) with the least code to own. The forces that matter most are the held turn wait and the size of the bot: Option 3 keeps both, and Option 1 keeps the whole local engine alive for an offline promise the scope has deferred. Option 4 trades three small overrides for rewriting a transport layer that works today; the overrides are cheaper, and the follow up to drop them when Pipecat fixes upstream keeps them honest.

The secret goes in the Keychain because it is the one place on a Mac built for this: encrypted at rest, unlocked by your login, readable by `/usr/bin/security` without a prompt because that tool created the item, and never a plain file. Having `security` prompt for the key itself (with `-w` last and no value) keeps the key out of your shell history and out of any process's arguments. The bot reads it, not the Rust shell, so it never travels through an environment variable that `ps -E` could show. A field in the window was the runner up; it is nicer but adds a Tauri command, Keychain code in Rust, and a new design state for one time setup.

The free tier limits shape two numbers. Compression removes the 15 minute audio cap. The trigger is set low, at 8,000 tokens, because the per minute limit counts the whole context on every turn: at a fast pace of 6 turns a minute, 8,000 tokens a turn is 48,000 a minute, under 65,000 with room for replies, while the spike's 25,000 token example would cross it at the third turn of a minute. The price is a shorter memory (about the last 5 minutes of audio), which a practice talk can live with. A hard session cap was the runner up; it adds a timer and a notice for a limit compression already removes, and AC-7 proves it in a 20 minute talk.

`thinking_level` MINIMAL is set explicitly because Pipecat would force LOW, Google's background reasoning mode, which explains the spike's reply that came in two pieces and the 32 to 242 thinking tokens per turn. Google's guidance for `gemini-4-live` makes MINIMAL the fast default for voice agents, with over 3x faster time to first audio. The spike did not measure MINIMAL, so verify compares recasts and latency, and LOW is one constant away.

`/health` asks Google for the model's info (`models.get`, no tokens) so a bad key, no internet, or a renamed model shows before you press Start, in the same Setup needed screen the local engine used. A quota limit cannot be seen that way, so it is learned from the talk that hit it and held for 60 s. Mid talk failures end the talk with a plain line instead of restarting by themselves: a silent restart would loop at a quota limit and hide a lost connection.

Echo: the scripted echo test needs a voice that reads a fixed text, which Gemini does not do reliably, so it goes; the Echo suspected notice survives because an `InterruptionFrame` (from Gemini's `interrupted`) with no words after it is the same symptom the local VAD watched for.

A cross check on another model (2026-12-08) found 17 gaps in the first draft; all were applied with your OK. The main ones: the fatal error text is generic, so errors are classified from the exception; the passing health cache dropped from 60 s to 5 s to keep the 10 s recovery; the user aggregator gets explicit params so turn events are not doubled; usage metrics need their own flag; the key is masked in logs and tracebacks; and the Keychain claim now says what it does not protect against.

## Evidence

From the spike (`docs/spikes/gemini-live.md` on `spike/gemini-live`, 4 runs, 42 replies, synthetic Kokoro learner, free tier):
- Latency, last learner chunk sent to first reply audio: median 1.12 s, worst 1.39 s, p95 1.31 s. Gemini's `ACTIVITY_END` arrived with the first audio, about 1.1 s after the learner stopped.
- Pauses: no reply during 1.5 s or 2.0 s of silence in the middle of a sentence.
- Barge in: `interrupted` 0.45 to 0.55 s after the learner started; reply audio stopped within 0.22 to 0.54 s.
- Recasts: 6 of 6 in every run; memory and topic questions right in 4 of 4.
- Voice: `Kore` at a median 187 to 198 words a minute; machine transcription of it was as good as Phonon's.
- Tokens: about 22 audio tokens per second of session in the prompt, silence included; system prompt 663 tokens; replies about 90 to 170 audio tokens.
- The `voice_activity` messages (`ACTIVITY_START` about 0.5 s after the learner starts, `ACTIVITY_END` with the first reply audio) are in every run's `timeline.json`.

From the app spike (`spike/gemini-live-app`, PR #19): the subclass with `_is_gemini_3` for 4.x and `api_version="v1beta"` connected and greeted in the real app; the key stayed out of every `repr` (tested) and the spike log had 0 key matches.

From Pipecat 1.17's source (`pipecat/services/google/gemini_live/llm.py`): `_is_gemini_3` checks `version[0] == 3`; `_resolved_thinking_config` forces `LOW` when no level is set on a model that reports `interaction_status`; `SessionResumptionConfig` is sent on every connect and the newest handle is reused on reconnect (`MAX_CONSECUTIVE_FAILURES` 3, reset after 10 s); `voice_activity` and `go_away` messages are not handled; compression sends a sliding window with an optional `trigger_tokens`. Pipecat 1.18.0 still checks `== 3`.

From the `gemini-live-api-dev` skill (`google-gemini/gemini-skills`): `v1beta` is required for the Live API; `gemini-4-live` runs fast default mode with `thinking_level` omitted or MINIMAL; audio only sessions are limited to 15 minutes without compression and a connection lives about 10 minutes, so session resumption is needed.
