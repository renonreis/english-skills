# Verify: Stack & architecture · spec 0001 · updated 2026-12-02 (memory and first chunk fix)
_Steps derived from spec 0001 acceptance criteria and the latency update. `/check verify` runs these; `/test` locks the durable ones._

## UI / manual
- [ ] Open the built debug app on a warm machine → "Starting the tutor…", then "Ready" within 60 s → AC-1
- [ ] Quit with Cmd+Q → `pgrep -f tutor_bot` prints nothing within 5 s → AC-2
- [ ] With the app at "Ready", kill the bot's private `ollama serve` (its pid is in the bot log) → the window shows "Starting the tutor…" or stays usable, then "Ready" by itself → AC-3
- [ ] Start the bot with `OLLAMA_BIN=/nonexistent` → `/health` answers `missing` with `ollama` and `brew install ollama && scripts/setup` → AC-3
- [ ] First Start talking in a fresh debug bundle → the macOS microphone prompt shows the app's reason text; Deny → "Microphone blocked" with a button that opens Privacy & Security → AC-4
- [ ] With speakers (no headphones), press Echo test and stay quiet → "Echo test passed", and the bot log shows `Echo test finished: 0 voice starts` → AC-6
- [ ] Talk 10 turns with your own voice, using a few real mistakes ("Yesterday I go…") → each `Turn timing` line in `~/Library/Logs/english-skills/bot.log` shows the transcript with your mistake kept; on a quiet Mac (load average under 4), median at most 2.0 s and worst at most 2.5 s once 0.2 s is added → latency budget, Parakeet acceptance
- [ ] Talk for 10 minutes → bot plus its private `ollama serve` and `llama-server` footprint (`footprint -p <pid>`) stays under 9 GB, the `llama-server` footprint stops growing after the first turns, and swap does not keep growing → AC-7

## Commands
- [ ] `lsof -iTCP -sTCP:LISTEN | grep python` → only `127.0.0.1` → AC-5
- [ ] While the app runs, `lsof -iTCP -sTCP:LISTEN | grep ollama` → the private server listens only on `127.0.0.1`; after Cmd+Q it is gone within 5 s (your own Ollama on 11434, if any, stays) → AC-2, AC-5
- [ ] While the app runs, `ps -o pid,pgid,command` for the bot, its `ollama serve`, and the `llama-server` runner → all three share one process group → AC-2
- [ ] Kill the private `llama-server` runner, then speak → the turn fails once, the bot restarts the server, health goes `loading` then `ready`, and the next turn answers → AC-3
- [ ] Bot log after start → `prompt cache is disabled` from the runner, and the chat model is `qwen3.5:4b-q4_K_M` → value sourcing: private Ollama
- [ ] Replay 30 distinct turns against the private server and sample the `llama-server` footprint every 10 → flat after the first session → AC-7
- [ ] `curl -s http://127.0.0.1:<port>/health` without the token → 401 → AC-5
- [ ] `scripts/probe/run` (app closed) → 3 turns, no ERROR lines, the summary line shows a load average under 4 and meets median at most 2.0 s and worst at most 2.5 s → latency budget
- [ ] `scripts/probe/run` while the machine is busy (load average 4 or more) → the summary line says `NOT COUNTED` → latency budget (quiet Mac rule)
- [ ] `STT_ENGINE=whisper scripts/probe/run` → 3 turns, `stt_final` about 1.1 s, no ERROR lines → STT fallback (value sourcing: STT engine)
- [ ] Start the bot with `PARAKEET_REPO=mlx-community/does-not-exist BOT_TOKEN=t BOT_PORT=7862 bot/.venv/bin/python -m tutor_bot` → `/health` answers `{"status":"missing","missing":["stt_model"],"fix":"scripts/setup"}` → value sourcing: health
- [ ] Feed the first clause aggregator "That costs 1,000 dollars, which is a lot." and "We meet at 10:30, right after lunch." → first chunks `That costs 1,000 dollars,` and `We meet at 10:30,`; "Nice work, really nice work, friend." → `Nice work, really nice work,` → value sourcing: speak early
- [ ] Feed the aggregator "I really think that the weather today is perfect for a long walk." → first chunk `I really think that the weather` (6 words), then the rest as one sentence → value sourcing: speak early (cap)
- [ ] Send the TTS "That is **great** news." → Kokoro receives `That is great news.` → value sourcing: speak (markdown filter)

## Acceptance-criteria coverage
- AC-1 … app opens to Ready · AC-2 … quit stops the bot · AC-3 … Ollama missing and recovery · AC-4 … microphone prompt and blocked state · AC-5 … loopback and 401 · AC-6 … echo test · AC-7 … 10 minute memory
- Latency budget … `scripts/probe/run` and 10 turns of your voice · Value sourcing rows: STT engine (whisper fallback), health (stt_model, ollama), private Ollama (port, settings, cache off), speak early (aggregator cases, cap), speak (markdown filter), turn timing log (every probe run)
