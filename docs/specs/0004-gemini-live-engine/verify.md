# Verify: Gemini Live engine · spec 0004 · 2026-12-08
_Steps derived from spec 0004 acceptance criteria. `/check verify` runs these in the built debug app (`cd app && pnpm tauri build --debug`) with a real free tier key and real speech. Never type, print, or paste the key: use `scripts/setup --key` and `scripts/check-key-not-logged`. Free tier: say nothing personal in a talk._

## Setup and the key
- [ ] Remove the item (`security delete-generic-password -s english-skills -a gemini_api_key`, which prints no key), run `scripts/setup` → it asks for the key through `security`'s hidden prompt, downloads no model, does not ask for Ollama, and writes `config.toml` with `gemini_model` and `gemini_voice` and no `ollama` or `tts_*` keys → AC-2, AC-12
- [ ] Run `scripts/setup` again → it says the key is already in the Keychain and does not ask; `scripts/setup --key` asks again → AC-2
- [ ] With the old models still on disk, setup's last lines list the delete commands for the ones it found and nothing is deleted (`du -sh` of the Hugging Face cache is unchanged) → AC-12

## UI / manual (real app, real voice)
- [ ] Open the app → Starting reads "Checking your Gemini key and connection.", Ready reads "Press Start and say hello. Free tier: Google may use what you say to improve its products.", and the header tag is `free talk` → AC-14
- [ ] Open the app → Starting, then Ready; Start → Sam greets you in one short sentence; hold a 10 turn talk → AC-1
- [ ] Say a sentence with a 1.5 to 2 s pause in the middle ("Last weekend I went to the ... beach with my sister") → Sam does not answer during the pause → AC-8
- [ ] While Sam speaks, talk over it → its voice stops within about 1 s and it answers what you said; the window goes to listening while you speak and to the tutor when it answers → AC-8
- [ ] Make three grammar mistakes over the talk ("I go to the park yesterday", "she don't like it", "I am very interesting in music") → each comes back recast in Sam's reply (MINIMAL thinking; compare with the spike's 6 of 6) → AC-1
- [ ] Delete the key item while the app runs → within 10 s (note the clock times in the report) Setup needed shows "Your Gemini API key is not set." with `scripts/setup --key` and Copy; run it → Ready by itself within 10 s → AC-3
- [ ] Store a wrong key with `scripts/setup --key` (type any wrong text) → "Google rejected your Gemini API key." with `scripts/setup --key`; store the right one → Ready by itself within 10 s → AC-4
- [ ] Turn Wi-Fi off while Ready → within 10 s (note the times) "Gemini is not reachable." with no command; Wi-Fi on → Ready by itself within 10 s → AC-5
- [ ] Set `gemini_model = "gemini-0-nope"` in `config.toml`, quit and open → "This Gemini model is not available to your key." and "Edit gemini_model in config.toml, then quit and open the app again." (never "Fix: null"); restore it → AC-5
- [ ] Mid talk, turn Wi-Fi off for 30 s → the talk ends, Disconnected shows "The talk ended: the connection to Gemini was lost. ..."; Wi-Fi on, Start → a fresh talk → AC-6
- [ ] Talk for 20 minutes, a turn about every 15 s → no limit ends it; the log shows at least one `Gemini session resumed`; right after it, ask "what did I just tell you about ...?" about something from the last minute → Sam knows; `context` tokens in the `Gemini turn:` lines stay at or under about 8,000 after the trigger → AC-7
- [ ] With speakers loud and no headphones, let Sam talk → if an interruption comes with no words from you within 3 s, the headphones notice shows (and a real barge in with a long sentence never shows it; tune `ECHO_GRACE_SECS` if it does); the Echo test button is gone in every state → AC-11
- [ ] If a free tier limit happens in any run, Disconnected says "you reached a Gemini free tier limit", `/health` reports `gemini_quota` for about 60 s, then Ready (record it; it cannot be forced on purpose) → AC-6

## Commands
- [ ] `scripts/check-key-not-logged` after the talks above (the Wi-Fi drop and bad key runs included, so error texts and tracebacks are covered) → 0 matches in every `bot.log*` → AC-2
- [ ] `ps -Eww -p "$(pgrep -f 'python -m tutor_bot')" | grep -c AIza` → 0 (no key in the bot's arguments or environment) → AC-2
- [ ] `grep -E "Gemini turn:|Gemini barge in:|Gemini session resumed" ~/Library/Logs/english-skills/bot.log | tail -20` → one turn line per reply with latency, activity_end, first_audio, context, heard, said; `grep -c "Turn timing" ` on a new log → 0 → AC-10
- [ ] Real talk latency: from at least 10 `Gemini turn:` lines (latency is last loud chunk inside the turn to the first reply audio frame), median at most 1.5 s and max at most 2.0 s → AC-9
- [ ] In Web Inspector, log the RTVI events during one turn → exactly one `user-started-speaking` and one `user-stopped-speaking` per turn → AC-8
- [ ] App closed: `scripts/probe/run` → turns made with `say`, summary passes (median at most 1.5 s, max at most 2.0 s) → AC-9, AC-13
- [ ] `grep -rniE "ollama|parakeet|whisper|kokoro|phonon|silero|smart.?turn" bot/src bot/pyproject.toml scripts app/src app/src-tauri/src` → no hits outside comments that cite spec 0001 history → AC-12
- [ ] `(cd bot && .venv/bin/pytest)` and `uvx pre-commit run --all-files` → pass (classifiers, activity frames, config ranges, key not in `repr`) → AC-2, AC-4, AC-5, AC-6, AC-8, AC-10
