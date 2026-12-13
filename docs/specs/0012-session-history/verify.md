# Verify: session history · spec 0012 · updated 2026-12-12
_Steps derived from spec 0012 acceptance criteria. `/check verify` runs these; `/test` locks the durable ones._

Build and open the app first: `scripts/build-app && open "/Applications/English Skills.app"`.

## UI / manual
- [x] In Ready and Disconnected, History is left of Start; while connecting, live, and on setup screens it is not there → AC-1 _(agent, 2026-12-12: window check)_
- [x] Press History → your talks, newest first, each with scenario, date, time, and length → AC-2 _(agent, 2026-12-12: window check, made up talks)_
- [ ] Do a talk, Stop, wait a few seconds, open History → it is the first row, dated Today → AC-2
- [x] Open a talk → Review and Transcript tabs; Transcript starts at the first turn → AC-4 _(agent, 2026-12-12: window check)_
- [ ] Open a talk with no review → "Write the review" → dots, then items, without leaving → AC-5 _(agent, 2026-12-12, open: not passed this run: the free tier limit was reached, so it showed the failure line and Try again)_
- [ ] Delete, then Keep it → nothing changes; Delete, then Delete talk → the row is gone, and stays gone after reopening the app → AC-6 _(agent, 2026-12-12, open: partly: Esc kept the talk and Delete talk removed it; Keep it was not clicked and the app was not reopened)_
- [x] With the app closed, start the bot with `HISTORY_PATH=off` → History says saving is turned off → AC-3 _(agent, 2026-12-12: window check)_
- [ ] Use only the keyboard: open, tab, go back with Esc, delete; Space starts no talk; VoiceOver reads each row and the question → AC-7
- [x] At 360 × 480, in the list and in a talk → header and bottom buttons stay, the middle scrolls → AC-8 _(agent, 2026-12-12: window check)_

## Commands
- [x] `(cd bot && .venv/bin/pytest)` → all pass, including the route tests → AC-2, AC-3, AC-5, AC-6, AC-9 _(agent, 2026-12-12)_
- [x] `uvx pre-commit run --all-files` → all pass _(agent, 2026-12-12)_
- [x] After opening, deleting, and writing a review, `bot.log` shows ids and counts for them and no words → AC-9 _(agent, 2026-12-12: test bot log)_

## Results, 2026-12-12

How the agent checked, on main at 81408b2: the test bot is the real bot with real Gemini on a throwaway history file; test talks use the synthetic `say` voice; the window check is the built window in an off screen WebKit view with the app shell and the microphone faked (setup screens from faked states). None of it is the installed app or a real voice. The agent stopped when the user asked to close the checks, so unticked steps have either failed, partly passed as noted, or not been run.
