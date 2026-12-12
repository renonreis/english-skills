# Verify: voice and accent picker · spec 0009 · written 2026-12-12
_Steps derived from spec 0009 acceptance criteria. `/check verify` runs these; `/test` locks the durable ones._

Build and open the debug app first: `cd app && pnpm tauri build --debug && open "src-tauri/target/debug/bundle/macos/English Skills.app"`, with your Gemini key in the Keychain. Use headphones. Free tier: say nothing personal. `V="$HOME/Library/Application Support/english-skills/voice.json"`; start with no such file (`rm -f "$V"`).

## UI / manual
- [ ] In Ready, look above Start → a button names Kore and American → AC-1, AC-4
- [ ] Start a talk and ask "Where do you live?" → Sam's voice is Kore as before and Sam says Chicago → AC-4
- [ ] While connecting and live, look at the window → no voice button → AC-6
- [ ] Stop, press the voice button → the screen opens on American with Kore marked and in view, studio voices on top; each row shows name, accent, gender, pitch, and description; "Use this voice" is disabled → AC-1
- [ ] Switch to British, Australian, Indian, then Female and Male → each list holds only voices of that accent and gender → AC-1
- [ ] Choose a British voice, press "Use this voice" → the window returns, the button names it and British → AC-2
- [ ] Start and talk, ask "Where do you live?" → a new voice with a British accent, and Sam says London; no restart was needed → AC-2, AC-5
- [ ] Repeat with an Australian and an Indian voice → the accent is heard; Sydney, then Bengaluru → AC-5
- [ ] Quit the app, open it → the button still names your pick, and a talk uses it → AC-3
- [ ] Run `scripts/setup`, open the app → the pick is still there → AC-3
- [ ] Open the screen, choose another voice, press Back; open again, press Esc → the pick did not change → AC-10
- [ ] With the voice screen open, press Space → no talk starts → AC-10
- [ ] Keyboard only: Tab to the voice button, Enter, change accent, arrow through the list, Tab to "Use this voice", Enter → saved, and focus is back on the voice button → AC-10
- [ ] Resize to 360 × 480 on the voice screen → only the list scrolls; header, controls, and bottom button stay, nothing clipped → AC-10
- [ ] In Disconnected with a transcript on screen, at 360 × 480 → the voice button, the notice, and Start all fit and the transcript still scrolls → AC-1, AC-10
- [ ] Quit and open the app, turn the internet off once Ready, press the voice button → one plain line with Try again and Back; turn it on, press Try again → the list loads; the pick never changed → AC-7
- [ ] `echo '{"voice":"nosuchvoice","language":"en-US","name":"Gone"}' > "$V"`, press Start → Disconnected with "Google does not offer this voice any more"; choose a voice, Start → the talk works → AC-8
- [ ] `echo '{' > "$V"`, press Start → a normal talk with Kore → AC-9
- [ ] With a non `Kore` voice, hold a talk of 10 turns → it sounds right throughout, across pauses and one barge in → AC-2

## Commands
- [ ] `grep "Session started on" ~/Library/Logs/english-skills/bot.log | tail -5` → each talk names the voice id and locale you had picked → AC-2
- [ ] `sqlite3 "$HOME/Library/Application Support/english-skills/history.sqlite3" "select voice from session order by started_at desc limit 3"` → the voices of the last talks → AC-2
- [ ] `grep -c "voice.json" ~/Library/Logs/english-skills/bot.log` after the `{` step → one warning for it → AC-9
- [ ] `(cd bot && .venv/bin/pytest)` → all pass, including the choice, list parsing and order, `persona_for` (`en-US` equals `PERSONA_V5`), the widened voice check, and the 1007 sample → AC-4, AC-5, AC-8, AC-9
- [ ] `uvx pre-commit run --all-files` → pass → AC-1
- [ ] `scripts/check-key-not-logged` → 0 matches → AC-11
- [ ] `grep -rn "googleapis" app/src` → no match; `grep -rn "googleapis" bot/src` → only the model check and the voice list → AC-11
- [ ] With the voice from the 10 turn talk, `grep "Gemini turn:" ~/Library/Logs/english-skills/bot.log | tail -10` → median latency at most 1.5 s (spec 0004, AC-9) → AC-2

## Acceptance-criteria coverage
- AC-1 … the button, screen, and filter steps · AC-2 … the pick and talk steps, the log and history commands · AC-3 … the reopen and setup steps · AC-4 … the first two steps and pytest · AC-5 … the accent steps and pytest · AC-6 … the live step · AC-7 … the internet off step · AC-8 … the `nosuchvoice` step and pytest · AC-9 … the `{` step, the warning grep, and pytest · AC-10 … the Back, Space, keyboard, and size steps · AC-11 … the key and outside call commands

## Value sourcing
- [ ] The button's name and accent follow the saved choice, else `config.toml` → covered by the first step and the pick steps (vary: set `gemini_voice = "en-gb-tutor-1"` with no `voice.json`, reopen → British)
- [ ] The list's rows and order come from Google's list → covered by the screen steps (vary: the accent)
- [ ] The marked row matches without case → covered by the first screen step (`Kore` in config, `kore` in the list)
- [ ] The saved language comes from the list entry, not the window → `cat "$V"` after a pick shows the voice's own locale
- [ ] The voice line on Disconnected comes from the `gemini_voice` code → covered by the `nosuchvoice` step
