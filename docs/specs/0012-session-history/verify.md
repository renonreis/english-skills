# Verify: session history · spec 0012 · updated 2026-12-12
_Steps derived from spec 0012 acceptance criteria. `/check verify` runs these; `/test` locks the durable ones._

Build and open the app first: `scripts/build-app && open "/Applications/English Skills.app"`.

## UI / manual
- [ ] In Ready and Disconnected, History is left of Start; while connecting, live, and on setup screens it is not there → AC-1
- [ ] Press History → your talks, newest first, each with scenario, date, time, and length → AC-2
- [ ] Do a talk, Stop, wait a few seconds, open History → it is the first row, dated Today → AC-2
- [ ] Open a talk → Review and Transcript tabs; Transcript starts at the first turn → AC-4
- [ ] Open a talk with no review → "Write the review" → dots, then items, without leaving → AC-5
- [ ] Delete, then Keep it → nothing changes; Delete, then Delete talk → the row is gone, and stays gone after reopening the app → AC-6
- [ ] With the app closed, start the bot with `HISTORY_PATH=off` → History says saving is turned off → AC-3
- [ ] Use only the keyboard: open, tab, go back with Esc, delete; Space starts no talk; VoiceOver reads each row and the question → AC-7
- [ ] At 360 × 480, in the list and in a talk → header and bottom buttons stay, the middle scrolls → AC-8

## Commands
- [ ] `(cd bot && .venv/bin/pytest)` → all pass, including the route tests → AC-2, AC-3, AC-5, AC-6, AC-9
- [ ] `uvx pre-commit run --all-files` → all pass
- [ ] After opening, deleting, and writing a review, `bot.log` shows ids and counts for them and no words → AC-9
