# Verify: Gemini Live engine · spec 0004 · 2026-12-08
_Steps derived from spec 0004 acceptance criteria. `/check verify` runs these in the built debug app (`cd app && pnpm tauri build --debug`) with a real free tier key and real speech. Never type, print, or paste the key: use `scripts/setup --key` and `scripts/check-key-not-logged`. Free tier: say nothing personal in a talk._

## Setup and the key
- [ ] Remove the item (`security delete-generic-password -s english-skills -a gemini_api_key`, which prints no key), run `scripts/setup` → it asks for the key through `security`'s hidden prompt, downloads no model, does not ask for Ollama, and writes `config.toml` with `gemini_model` and `gemini_voice` and no `ollama` or `tts_*` keys → AC-2, AC-12
- [ ] Run `scripts/setup` again → it says the key is already in the Keychain and does not ask; `scripts/setup --key` asks again → AC-2
- [ ] With the old models still on disk, setup's last lines list the delete commands for the ones it found and nothing is deleted (`du -sh` of the Hugging Face cache is unchanged) → AC-12

## UI / manual (real app, real voice)
- [x] Open the app → Starting reads "Checking your Gemini key and connection.", Ready reads "Press Start and say hello. Free tier: Google may use what you say to improve its products.", and the header tag is `free talk` → AC-14 _(agent, 2026-12-12: window check)_
- [ ] Open the app → Starting, then Ready; Start → Sam greets you in one short sentence; hold a 10 turn talk → AC-1
- [ ] Say a sentence with a 1.5 to 2 s pause in the middle ("Last weekend I went to the ... beach with my sister") → Sam does not answer during the pause → AC-8 _(agent, 2026-12-12, open: **failed** with the synthetic voice, see Results)_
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
- [ ] `scripts/check-key-not-logged` after the talks above (the Wi-Fi drop and bad key runs included, so error texts and tracebacks are covered) → 0 matches in every `bot.log*` → AC-2 _(agent, 2026-12-12, open: partly: 0 matches, but the Wi-Fi drop and bad key runs were not done)_
- [x] `ps -Eww -p "$(pgrep -f 'python -m tutor_bot')" | grep -c AIza` → 0 (no key in the bot's arguments or environment) → AC-2 _(agent, 2026-12-12: test bot: 0)_
- [x] `grep -E "Gemini turn:|Gemini barge in:|Gemini session resumed" ~/Library/Logs/english-skills/bot.log | tail -20` → one turn line per reply with latency, activity_end, first_audio, context, heard, said; `grep -c "Turn timing" ` on a new log → 0 → AC-10 _(agent, 2026-12-12: test bot log; the line has no `first_audio` field, which AC-10 does not ask for)_
- [ ] Real talk latency: from at least 10 `Gemini turn:` lines (latency is last loud chunk inside the turn to the first reply audio frame), median at most 1.5 s and max at most 2.0 s → AC-9
- [ ] In Web Inspector, log the RTVI events during one turn → exactly one `user-started-speaking` and one `user-stopped-speaking` per turn → AC-8
- [ ] App closed: `scripts/probe/run` → turns made with `say`, summary passes (median at most 1.5 s, max at most 2.0 s) → AC-9, AC-13 _(agent, 2026-12-12, open: not stable: 2 passes and 1 fail in 3 runs, see Results)_
- [ ] `grep -rniE "ollama|parakeet|whisper|kokoro|phonon|silero|smart.?turn" bot/src bot/pyproject.toml scripts app/src app/src-tauri/src` → no hits outside comments that cite spec 0001 history → AC-12 _(agent, 2026-12-12, open: hits only in two comments and in setup's list of old models to delete)_
- [x] `(cd bot && .venv/bin/pytest)` and `uvx pre-commit run --all-files` → pass (classifiers, activity frames, config ranges, key not in `repr`) → AC-2, AC-4, AC-5, AC-6, AC-8, AC-10 _(agent, 2026-12-12)_

## Results, 2026-12-12

How the agent checked, on main at 81408b2: the test bot is the real bot with real Gemini on a throwaway history file; test talks use the synthetic `say` voice; the window check is the built window in an off screen WebKit view with the app shell and the microphone faked (setup screens from faked states). None of it is the installed app or a real voice. The agent stopped when the user asked to close the checks, so unticked steps have either failed, partly passed as noted, or not been run.

Pause (AC-8) failed: six sentences with a pause in the middle. At about 1.5 s of silence Sam started to answer during the pause in 3 of 3 (and in 1 of 1 at 1.9 s in another talk); at about 1.2 s it waited in 2 of 3. The spike had no cut in at 1.5 and 2.0 s. Not yet tried with a real voice. Nothing was changed; a fix would set the server VAD silence, which spec 0004 leaves at Google's default.

Latency: medians of 1.09 to 1.22 s in the longer test talks, inside the 1.5 s target (four one question talks on picked voices took 1.21 to 5.73 s), but with single turns of 4.92, 5.73, and 6.30 s, above the 2.0 s maximum. `scripts/probe/run` passed, failed (6.30 s), then passed; two of the three runs timed only two of its three turns.

The known audio send stall (10 s, then reconnect) happened twice in the first scenario talks and cut two of them short.
