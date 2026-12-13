# Verify: end of session feedback · spec 0011 · updated 2026-12-12
_Steps derived from spec 0011 acceptance criteria. `/check verify` runs these; `/test` locks the durable ones._

Build and open the debug app first: `cd app && pnpm tauri build --debug && open "src-tauri/target/debug/bundle/macos/English Skills.app"`, with your Gemini key in the Keychain.

## UI / manual
- [x] Talk for a few turns and make some mistakes on purpose ("Yesterday I go to the beach", "I am very interesting in music", "My sister have three kids"), then press Stop → the Review tab shows "Writing your review…", then items within 30 s → AC-1
- [x] Read each item against the Transcript tab → "You said" holds words that are in one of your bubbles, the better version differs, groups are Mistakes, Useful phrases, New words → AC-2 _(agent, 2026-12-12: window check)_
- [ ] Count the mistakes you made on purpose that the transcript already shows fixed → note the number here; this is the limit in AC-9, and the input for the audio review follow up → AC-9 _(agent, 2026-12-12, open: with the synthetic voice the transcript fixed some ("I finish" came out "I finished", "I work" came out "I worked"); count it with your own voice)_
- [x] Scroll to the end of the review → the line about Gemini's transcript → AC-9 _(agent, 2026-12-12: window check)_
- [x] Press Transcript, then Review → the stack as before, then the same review → AC-8
- [x] Press Start, say only "Hi, I'm fine", press Stop → "This talk was too short to review." at once → AC-3
- [ ] Talk, turn the Mac's internet off, press Stop → the failure line about the internet with Try again; turn it on, press Try again → the review → AC-5
- [ ] Press Stop, then Start at once while the review is being written → the new talk connects and the old review is gone → AC-7 _(agent, 2026-12-12, open: partly: the new talk connected with the old review gone, but that review had already failed on the free tier limit)_
- [ ] Talk, turn the internet off until the window shows Disconnected, turn it back on → the Review tab is there (with items, or a failure and Try again) → AC-10
- [x] Resize to 360 × 480 with a long review on screen → header, tabs, and Start stay in place, the review scrolls and is at least 160 px tall → AC-11 _(agent, 2026-12-12: window check: the review was 171 px. Spec 0010 and design.md allow 96 px outside a talk, below the 160 px written here)_
- [ ] With the keyboard only: Tab to Transcript and Review and press each, Tab into the review and use Arrow and Page keys, then Space → a new talk starts → AC-11
- [ ] With VoiceOver on, press Stop → "Writing your review" and then the result are each announced once → AC-11

## Commands
- [x] `(cd bot && .venv/bin/pytest)` → all pass, including `tests/test_review.py` (too short with no request, the quote check, caps, failures and retry, the saved rows, the routes, no text in the review's log lines) → AC-2, AC-3, AC-4, AC-5, AC-6, AC-12
- [x] `sqlite3 ~/Library/Application\ Support/english-skills/history.sqlite3 "SELECT f.session_id, f.status, f.model, i.kind, i.turn_id FROM feedback f LEFT JOIN feedback_item i USING (session_id) ORDER BY f.session_id DESC, i.seq LIMIT 12"` after a talk → one feedback per talk you spoke in, items with a `turn_id` → AC-6
- [x] `grep -n "Review" ~/Library/Logs/english-skills/bot.log` after a talk → lines with a status, counts, and seconds, never words (the `Gemini turn:` lines of spec 0004 are separate) → AC-12
- [x] `scripts/check-key-not-logged` → 0 matches → AC-12

## Acceptance-criteria coverage
- AC-1 … the first manual step · AC-2 … the reading step and `test_review.py` · AC-3 … the short talk step and `test_review.py` · AC-4 … `test_review.py` · AC-5 … the internet step and `test_review.py` · AC-6 … the sqlite command and `test_review.py` · AC-7 … the Start at once step · AC-8 … the tabs step · AC-9 … the scroll and counting steps · AC-10 … the Disconnected step · AC-11 … the size, keyboard, and VoiceOver steps · AC-12 … the log commands and `test_review.py`

## Value sourcing
- [ ] The reviewed text is the turns the window showed → the reading step (vary: a talk where you cut Sam off)
- [ ] Which review is on screen comes from the last talk id → the Start at once step (vary: two short talks in a row, each showing its own)
- [x] The 30 word rule → the short talk step (vary: one long sentence of 35 words, and expect a review) _(agent, 2026-12-12: test bot: one sentence of 34 words got a review)_
- [ ] The failure line comes from the bot's reason → the internet step

## Results, 2026-12-12

Ticked steps passed: the manual ones by the user in the debug app, the commands by the agent (the history query without reading any text). The other steps have not been run. The user saw that "You said" matched their bubbles; the rest of that reading step was not checked.

How the agent checked, on main at 81408b2: the test bot is the real bot with real Gemini on a throwaway history file; test talks use the synthetic `say` voice; the window check is the built window in an off screen WebKit view with the app shell and the microphone faked (setup screens from faked states). None of it is the installed app or a real voice. The agent stopped when the user asked to close the checks, so unticked steps have either failed, partly passed as noted, or not been run.
