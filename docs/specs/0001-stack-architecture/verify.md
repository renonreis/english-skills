# Verify: Stack & architecture · spec 0001 · updated 2026-12-02
_Steps derived from spec 0001 acceptance criteria and the latency update. `/check verify` runs these; `/test` locks the durable ones._

## UI / manual
- [ ] Open the built debug app on a warm machine → "Starting the tutor…", then "Ready" within 60 s → AC-1
- [ ] Quit with Cmd+Q → `pgrep -f tutor_bot` prints nothing within 5 s → AC-2
- [ ] Stop Ollama, open the app → "Ollama is not running" with `ollama serve`; start Ollama → the window reaches "Ready" by itself → AC-3
- [ ] First Start talking in a fresh debug bundle → the macOS microphone prompt shows the app's reason text; Deny → "Microphone blocked" with a button that opens Privacy & Security → AC-4
- [ ] With speakers (no headphones), press Echo test and stay quiet → "Echo test passed", and the bot log shows `Echo test finished: 0 voice starts` → AC-6
- [ ] Talk 10 turns with your own voice, using a few real mistakes ("Yesterday I go…") → each `Turn timing` line in `~/Library/Logs/english-skills/bot.log` shows the transcript with your mistake kept; median at most 1.5 s and worst at most 2.0 s once 0.2 s is added → latency budget, Parakeet acceptance
- [ ] Talk for 10 minutes → bot plus Ollama footprint (`footprint -p <pid>`) stays under 9 GB and swap does not keep growing → AC-7

## Commands
- [ ] `lsof -iTCP -sTCP:LISTEN | grep python` → only `127.0.0.1` → AC-5
- [ ] `curl -s http://127.0.0.1:<port>/health` without the token → 401 → AC-5
- [ ] `scripts/probe/run` (app closed) → 3 turns, no ERROR lines, the summary line meets median at most 1.5 s and worst at most 2.0 s → latency budget
- [ ] `STT_ENGINE=whisper scripts/probe/run` → 3 turns, `stt_final` about 1.1 s, no ERROR lines → STT fallback (value sourcing: STT engine)
- [ ] Start the bot with `PARAKEET_REPO=mlx-community/does-not-exist BOT_TOKEN=t BOT_PORT=7862 bot/.venv/bin/python -m tutor_bot` → `/health` answers `{"status":"missing","missing":["stt_model"],"fix":"scripts/setup"}` → value sourcing: health
- [ ] Feed the first clause aggregator "That costs 1,000 dollars, which is a lot." and "We meet at 10:30, right after lunch." → first chunks `That costs 1,000 dollars,` and `We meet at 10:30,`; "Nice work, really nice work, friend." → `Nice work, really nice work,` → value sourcing: speak early

## Acceptance-criteria coverage
- AC-1 … app opens to Ready · AC-2 … quit stops the bot · AC-3 … Ollama missing and recovery · AC-4 … microphone prompt and blocked state · AC-5 … loopback and 401 · AC-6 … echo test · AC-7 … 10 minute memory
- Latency budget … `scripts/probe/run` and 10 turns of your voice · Value sourcing rows: STT engine (whisper fallback), health (stt_model), speak early (aggregator cases), turn timing log (every probe run)
