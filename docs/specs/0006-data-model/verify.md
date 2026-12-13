# 0006. Session history: verify

Run these in the built debug app (`cd app && pnpm tauri build --debug`, then open it), with your Gemini key in the Keychain. `DB` below is `~/Library/Application Support/english-skills/history.sqlite3`. Quit the app before reading the file only when a step says so; reading it while the bot runs is safe.

```bash
DB="$HOME/Library/Application Support/english-skills/history.sqlite3"
```

1. **A talk is saved (AC-1).** Press Start, wait for Sam's greeting, say three short sentences one turn at a time, letting Sam answer each, then press Stop.
   ```bash
   sqlite3 "$DB" "select id, started_at, ended_at, end_reason, scenario_id, scenario_name, model, voice, prompt from session order by id desc limit 1;"
   sqlite3 "$DB" "select seq, speaker, interrupted, at, text from turn where session_id = (select max(id) from session) order by seq;"
   ```
   Expect one session ended `stopped`, `free_talk`, `Free talk`, `gemini-4-live`, `Kore`, `persona_v5`, and 7 turns: tutor, then learner and tutor three times, with your words and Sam's.
2. **A cut reply (AC-3).** Start, and while Sam is in the middle of a reply, say "Sorry, wait". Stop. The second query from step 1 shows that reply with `interrupted` 1 and its text ending where you cut in.
3. **Nothing said (AC-4).** Start, wait for the greeting, say nothing, Stop. `sqlite3 "$DB" "select count(*) from session;"` is the same as before.
4. **Gemini ends the talk (AC-5).** Start a talk, say one sentence, then turn the Mac's internet off and wait for the window's Disconnected reason. `select end_reason from session order by id desc limit 1;` shows `internet`.
5. **A crash (AC-6).** Start, say two sentences, then `pkill -9 -f tutor_bot` while Sam is not speaking. Quit and open the app again. The last session shows `end_reason` `lost`, `ended_at` equal to its last turn's `at`, and both of your turns.
6. **A newer file (AC-7).** Quit the app. `sqlite3 "$DB" "pragma user_version = 2;"`, then open the app and talk one turn. The talk works; `grep -a "History off" ~/Library/Logs/english-skills/bot.log | tail -1` names the file and version 2; the session count did not change. (`/health` reporting `"history": "failed"` is checked by pytest in `test_readiness.py`, since the spawn token is never logged.) Quit and set it back: `sqlite3 "$DB" "pragma user_version = 1;"`.
7. **History off (AC-8).** `scripts/probe/run` with the app closed: the session count is unchanged after it. `(cd bot && HISTORY_PATH=history.db BOT_TOKEN=x .venv/bin/python -m tutor_bot)` exits at once with a message naming `off` and an absolute `.sqlite3` path.
8. **Store functions (AC-9).** `(cd bot && .venv/bin/pytest tests/test_history.py)` passes.
9. **Private on disk (AC-10).** `stat -f "%Sp %N" "$HOME/Library/Application Support/english-skills" "$DB"` shows `drwx------` and `-rw-------`. `grep -c AIza "$DB"` prints 0.

## Results, 2026-12-12

- In the debug app, by the user's voice: steps 1 and 2 passed (checked in the file without reading any text).
- By the agent: steps 8 and 9 passed, and the bad path half of step 7.
- With synthetic voice against real Gemini on a throwaway history file, without the app's window: steps 3 to 6 passed, and the probe half of step 7. They have not been repeated in the app.

How the agent checked, on main at 81408b2: the test bot is the real bot with real Gemini on a throwaway history file; test talks use the synthetic `say` voice; the window check is the built window in an off screen WebKit view with the app shell and the microphone faked (setup screens from faked states). None of it is the installed app or a real voice. The agent stopped when the user asked to close the checks, so unticked steps have either failed, partly passed as noted, or not been run.

Run again on main: steps 8 and 9 passed, and the test talks saved sessions and turns with the expected fields.
