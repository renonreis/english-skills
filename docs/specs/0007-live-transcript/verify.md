# Verify: live transcript · spec 0007 · updated 2026-12-09
_Steps derived from spec 0007 acceptance criteria. `/check verify` runs these; `/test` locks the durable ones._

Build and open the debug app first: `cd app && pnpm tauri build --debug && open "src-tauri/target/debug/bundle/macos/English Skills.app"`, with your Gemini key in the Keychain. Use headphones, so the echo notice does not appear unless a step asks for it.

## UI / manual
- [x] Press Start, let Sam greet you, then say two sentences one turn at a time → each of your turns is a filled bubble on the right that grows as words come, each of Sam's replies is large text on the left that grows as Sam speaks, in the order they started, each once → AC-1
- [ ] Press Start and say nothing for a few seconds, then cough once → while you make noise your turn shows three dots; once Sam answers, a turn that got no words leaves nothing on screen → AC-2
- [ ] Say a sentence and keep talking a few words after a pause, watching the stack as Sam starts to answer → your last words appear in your own bubble, never in Sam's text and never in a new bubble → AC-3
- [x] Ask "Tell me a long story", then talk over Sam in the middle → the reply stops where the voice stopped (give or take a word), dimmed, with a CUT OFF label; a reply that ran to its end has neither → AC-4
- [x] Let Sam speak for 8 or more lines so the stack scrolls, then watch without touching it → the view stays at the bottom as text grows → AC-5 _(agent, 2026-12-12: window check)_
- [x] Scroll up with the trackpad while Sam is speaking → the view stops following, the next words do not move it, and a Latest button appears below the stack; press Latest → it jumps to the bottom, follows again, and the button goes away → AC-5
- [ ] Scroll up, press Stop, then Start again → the old turns are gone and the new talk follows from the first turn → AC-5, AC-7
- [x] While connecting and live, look at the window → the wave is compact, the state is one line (label and title, no sentence), the stack fills the rest and is the only part that scrolls → AC-6 _(agent, 2026-12-12: window check)_
- [ ] Resize the window to 360 × 480 and trigger the echo notice (speaker volume up, no headphones, talk over Sam) → nothing is clipped, the header and the Stop button stay in place, the stack is at least 160 px tall, the notice sits under it → AC-6
- [x] Talk for two turns, press Stop → the turns stay on screen in Ready with the compact layout and no Ready sentence; press Start → they clear → AC-7 _(agent, 2026-12-12: window check; since spec 0011 the turns sit behind the Transcript tab)_
- [ ] Talk, then turn the Mac's internet off until the window shows Disconnected → the turns stay; a bubble that was still waiting for words is gone → AC-7
- [ ] Quit the bot from Activity Monitor (or let it exit) so the window shows The tutor stopped → the stack is not shown; press Restart the tutor → after Ready and Start, the stack starts empty → AC-7
- [x] In Setup needed (no key) and Microphone blocked → the stack is not shown → AC-7 _(agent, 2026-12-12: window check, faked states)_
- [x] Run the talk with `HISTORY_PATH=off` in the bot's environment → the stack still fills as in the first step → AC-8 _(agent, 2026-12-12: window check)_
- [ ] Press Tab until the stack has a focus ring, then Arrow Up, Arrow Down, Page Up, Page Down → the stack scrolls; press Space → the talk stops; Start again and press Esc → the talk stops → AC-10
- [ ] Turn on VoiceOver, talk, and let Sam speak → the transcript is not read aloud as it grows; the stack is reachable as the "Conversation" region → AC-10
- [ ] Turn on Reduce motion in System Settings, then talk until the stack scrolls → following the latest turn jumps instead of gliding → AC-10

## Commands
- [x] `(cd bot && .venv/bin/pytest)` → all tests pass, including `tests/test_turns.py` (late words, a cut reply, a turn with no words, the message sequence of a talk, no turn text in the log) and spec 0006's `tests/test_history.py` unchanged → AC-2, AC-3, AC-4, AC-8, AC-11
- [x] `uvx pre-commit run --all-files` → ruff, pyright, biome, and tsc pass → AC-9
- [x] `grep -rnE "captionOn|captionMuted|EMPTY_CAPTION|RTVIEvent.BotOutput|interface Caption" app/src` → no match: the caption code is gone → AC-9
- [x] `grep -n "Could not send turn" ~/Library/Logs/english-skills/bot.log` after a talk → no line, or lines that name only a turn number and an error type, never words → AC-11
- [x] `grep -rn "http" bot/src/tutor_bot/turns.py` → no match: no new outside call → AC-11

## Acceptance-criteria coverage
- AC-1 … the first manual step · AC-2 … the noise step and `test_turns.py` · AC-3 … the late words step and `test_turns.py` · AC-4 … the cut step and `test_turns.py` · AC-5 … the follow, scroll up, and Latest steps, and the Start step · AC-6 … the compact step and the 360 × 480 step · AC-7 … the Stop, Disconnected, tutor stopped, and Setup steps · AC-8 … the `HISTORY_PATH=off` step and the pytest run · AC-9 … the pre-commit run and the grep · AC-10 … the keyboard, VoiceOver, and Reduce motion steps · AC-11 … the log and the outside call greps

## Value sourcing
- [ ] Your turn's text and which turn late words join → covered by the first and late words steps (vary: a long sentence with a pause in the middle)
- [ ] The pending dots, hiding an empty turn, and the order → covered by the noise step and the first step (vary: speak twice in a row without waiting for Sam)
- [ ] The CUT OFF label and the dimming come from the bot's `interrupted` flag → covered by the cut step (vary: cut Sam off right at the start, before any text, and expect no empty bubble)
- [ ] Follow or not comes from the stack's own scroll position, within 24 px → covered by the follow and Latest steps (vary: scroll up by a few pixels only, and expect it to keep following)
- [x] Compact or full comes from the phase and whether turns exist → covered by the compact, Stop, and Setup steps _(agent, 2026-12-12: window check)_
- [ ] When the stack clears comes only from Start and a restart → covered by the Stop, Start, and restart steps
- [ ] Smooth or instant scroll comes from the Reduce motion setting, the same source as the wave → covered by the Reduce motion step

## Results, 2026-12-12

Ticked steps passed: the manual ones by the user in the debug app, the commands by the agent. The other steps have not been run. Following the newest turn while Sam speaks, and clearing the turns on the next Start, were only partly exercised, so they stay open.

How the agent checked, on main at 81408b2: the test bot is the real bot with real Gemini on a throwaway history file; test talks use the synthetic `say` voice; the window check is the built window in an off screen WebKit view with the app shell and the microphone faked (setup screens from faked states). None of it is the installed app or a real voice. The agent stopped when the user asked to close the checks, so unticked steps have either failed, partly passed as noted, or not been run.
