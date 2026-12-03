# Verify: Stack & architecture · spec 0001 · updated 2026-12-03 (speech model spike: Phonon with Kokoro fallback)
_Steps derived from spec 0001 acceptance criteria and the latency update. `/check verify` runs these; `/test` locks the durable ones._

## UI / manual
- [x] Open the built debug app on a warm machine → "Starting the tutor…", then "Ready" within 60 s → AC-1
- [x] Quit with Cmd+Q → `pgrep -f tutor_bot` prints nothing within 5 s → AC-2
- [x] With the app at "Ready", kill the bot's private `ollama serve` (its pid is in the bot log) → the window shows "Starting the tutor…" or stays usable, then "Ready" by itself → AC-3
- [x] Start the bot with `OLLAMA_BIN=/nonexistent` → `/health` answers `missing` with `ollama` and `brew install ollama && scripts/setup` → AC-3
- [ ] First Start talking in a fresh debug bundle → the macOS microphone prompt shows the app's reason text; Deny → "Microphone blocked" with a button that opens Privacy & Security → AC-4
- [ ] With speakers (no headphones), press Echo test and stay quiet → "Echo test passed", and the bot log shows `Echo test finished: 0 voice starts` → AC-6
- [ ] Talk 10 turns with your own voice, using a few real mistakes ("Yesterday I go…") → each `Turn timing` line in `~/Library/Logs/english-skills/bot.log` shows the transcript with your mistake kept; on a quiet Mac (load average under 4), median at most 2.0 s and worst at most 2.5 s once 0.2 s is added → latency budget, Parakeet acceptance
- [ ] Talk for 10 minutes → bot plus its private `ollama serve`, `llama-server`, and Phonon runner footprint (`footprint -p <pid>`) stays under 9 GB, the `llama-server` footprint stops growing after the first turns, and swap does not keep growing → AC-7

## Commands
- [x] `lsof -iTCP -sTCP:LISTEN | grep python` → only `127.0.0.1` → AC-5
- [x] While the app runs, `lsof -iTCP -sTCP:LISTEN | grep ollama` → the private server listens only on `127.0.0.1`; after Cmd+Q it is gone within 5 s (your own Ollama on 11434, if any, stays) → AC-2, AC-5
- [x] While the app runs, `ps -o pid,pgid,command` for the bot, its `ollama serve`, and the `llama-server` runner → all three share one process group → AC-2
- [x] Kill the private `llama-server` runner, then speak → the turn fails once, the bot restarts the server, health goes `loading` then `ready`, and the next turn answers → AC-3
- [x] Bot log after start → `prompt cache is disabled` from the runner, and the chat model is `qwen3.5:4b-q4_K_M` → value sourcing: private Ollama
- [x] Replay 30 distinct turns against the private server and sample the `llama-server` footprint every 10 → flat after the first session → AC-7
- [x] `curl -s http://127.0.0.1:<port>/health` without the token → 401 → AC-5
- [x] `scripts/probe/run` (app closed) → 3 turns, no ERROR lines, the summary line shows a load average under 4 and meets median at most 2.0 s and worst at most 2.5 s → latency budget
- [x] `scripts/probe/run` while the machine is busy (load average 4 or more) → the summary line says `NOT COUNTED` → latency budget (quiet Mac rule)
- [x] `STT_ENGINE=whisper scripts/probe/run` → 3 turns, `stt_final` about 1.1 s, no ERROR lines → STT fallback (value sourcing: STT engine)
- [x] Start the bot with `PARAKEET_REPO=mlx-community/does-not-exist BOT_TOKEN=t BOT_PORT=7862 bot/.venv/bin/python -m tutor_bot` → `/health` answers `{"status":"missing","missing":["stt_model"],"fix":"scripts/setup"}` → value sourcing: health
- [x] Feed the first clause aggregator "That costs 1,000 dollars, which is a lot." and "We meet at 10:30, right after lunch." → first chunks `That costs 1,000 dollars,` and `We meet at 10:30,`; "Nice work, really nice work, friend." → `Nice work, really nice work,` → value sourcing: speak early
- [x] Feed the aggregator "I really think that the weather today is perfect for a long walk." → first chunk `I really think that the weather` (6 words), then the rest as one sentence → value sourcing: speak early (cap)
- [x] Send the TTS "That is **great** news." → the voice service receives `That is great news.`, with Phonon and with `TTS_ENGINE=kokoro` → value sourcing: speak (markdown filter)
- [x] While the app runs, `curl -s http://127.0.0.1:<private port>/api/ps` → both `qwen3.5:4b-q4_K_M` and `phonon:latest` are loaded → value sourcing: private Ollama (two models)
- [x] Start the bot with `TTS_MODEL=phonon:does-not-exist` → `/health` answers `missing` with `tts_model` and `ollama pull phonon:does-not-exist`, and the window names the speech model → AC-3
- [x] `TTS_ENGINE=kokoro scripts/probe/run` → 3 turns, Kokoro speaks, no ERROR lines → TTS fallback (value sourcing: speak)
- [x] Speak over the tutor while Phonon is talking → its audio stops within a moment and the log shows no stream error → barge in with the Phonon service
- [x] Run `PhononTTSService` against a stub server that streams PCM in uneven chunks → frames play in order, the TTFB metric closes, and an empty answer leaves no open metric → PhononTTSService contract
- [x] With the app at "Ready" and after 60 spoken replies, `curl -s http://127.0.0.1:<private port>/api/ps` → the chat model and Phonon are both still loaded, with `expires_at` far in the future (the keep alive of -1 reaches the speech model too), and no `Turn timing` line shows a reload jump → value sourcing: private Ollama (two models)
- [x] Kill the Phonon runner (`pgrep -P <ollama serve pid>`, the `runner --model phonon` one) while the tutor talks → that chunk is lost, the log shows the speech error and a restart, health goes `loading` then `ready`, and the next reply speaks → model error watch
- [x] Start the bot against an Ollama without speech support, or with `TTS_VOICE=NoSuchVoice` → `/health` answers `missing` with `tts_speech` and the fix naming `brew upgrade ollama` and `tts_engine = "kokoro"` → value sourcing: health (`tts_speech`)
- [x] Start the bot with both `LLM_MODEL` and `TTS_MODEL` set to tags that are not pulled → `fix` holds both `ollama pull` commands joined with `&&`, and the window shows one line for each → value sourcing: health (several missing)
- [x] `TTS_MODEL=phonon:40m-en scripts/setup` (a noncommercial checkpoint) → setup stops after the pull, naming the license, and leaves `config.toml` untouched → value sourcing: speak (license check)
- [x] Start the bot with `TTS_ENGINE=nope` → it exits at start with a message naming `phonon` and `kokoro` → config validation
- [x] Run `scripts/setup`, then open the app from Finder → the bot log shows the engines, models, and voice from `config.toml` (`tts_engine`, `tts_model`, `tts_voice`, `stt_engine`) → value sourcing: spawn bot
- [x] After Cmd+Q, `pgrep -f "ollama runner"` and `pgrep -f llama-server` show nothing the app started (your own Ollama's runners, if any, stay) → AC-2 with two runners

## Acceptance-criteria coverage
- AC-1 … app opens to Ready · AC-2 … quit stops the bot · AC-3 … Ollama missing and recovery · AC-4 … microphone prompt and blocked state · AC-5 … loopback and 401 · AC-6 … echo test · AC-7 … 10 minute memory
- Latency budget … `scripts/probe/run` and 10 turns of your voice · Value sourcing rows: STT engine (whisper fallback), health (stt_model, ollama), private Ollama (port, settings, cache off), speak early (aggregator cases, cap), speak (markdown filter, engine, Phonon fallback), PhononTTSService contract, turn timing log (every probe run)
