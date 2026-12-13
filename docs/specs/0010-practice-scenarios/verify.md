# Verify: practice scenarios · spec 0010 · updated 2026-12-12
_Steps derived from spec 0010 acceptance criteria. `/check verify` runs these; `/test` locks the durable ones._

Build and open the debug app first: `cd app && pnpm tauri build --debug && open "src-tauri/target/debug/bundle/macos/English Skills.app"`, with your Gemini key in the Keychain. Use headphones. Each talk counts against the free tier: if a limit is hit, wait and go on with the next scenario.

Read what was said in the window, or from the history after Stop:
`sqlite3 "$HOME/Library/Application Support/english-skills/history.sqlite3" "select s.id, s.scenario_id, s.scenario_name, s.prompt, t.seq, t.speaker, t.text from session s join turn t on t.session_id = s.id where s.id = (select max(id) from session) order by t.seq"`

## UI / manual
- [x] Open the app → the Scenario control above Start shows Free talk; it lists Free talk, Job interview, Work meeting, Small talk, Ordering at a café → AC-1, AC-2 _(agent, 2026-12-12: window check)_
- [x] Press Start without touching it → Sam greets you and asks about your day, as before; the picker is gone while connecting and live; the header tag reads `free talk` → AC-1, AC-2, AC-3, AC-8 _(agent, 2026-12-12: window check and test talk)_
- [x] Pick each scenario in turn and look before pressing Start → the header tag reads `interview`, `meeting`, `small talk`, `café`, and the state label shows the full name → AC-8 _(agent, 2026-12-12: window check)_
- [x] Pick Job interview, press Start → Sam opens as a hiring manager and asks which job you are applying for → AC-4 _(agent, 2026-12-12: test talk)_
- [x] Do the same for Work meeting, Small talk, and Ordering at a café → Sam asks for your update; says hi and asks how you know the host; asks what you would like → AC-4 _(agent, 2026-12-12: test talks)_
- [x] In each scenario, talk at least 6 turns, make several mistakes on purpose ("I work there since 2019"), and once say something off the scene ("Did you see the game yesterday?") → every reply fits the part, the off scene remark gets a short answer in character and a step back, Sam never mentions practice or role play → AC-5 _(agent, 2026-12-12: test talks; interview and meeting repeated after an audio stall cut them)_
- [x] In the same talks → at least one in three mistaken turns is recast, no reply is over 40 words, none says "correct", "mistake", or "grammar" → AC-6 _(agent, 2026-12-12: test talks; longest reply 25 words)_
- [x] In one scene, ask "What does 'strength' mean?" → one short explanation, then the scene goes on → AC-5 _(agent, 2026-12-12: test talks)_
- [x] After a scenario talk, run the query above → `scenario_id` and `scenario_name` are the chosen ones, `prompt` is `persona_v5` → AC-7 _(agent, 2026-12-12: throwaway history file)_
- [x] Pick Small talk, press Start, talk, press Stop → the picker still reads Small talk; Start again runs small talk → AC-2 _(agent, 2026-12-12: window check, done with Ordering at a café)_
- [ ] Quit the bot from Activity Monitor, press Restart the tutor → Small talk is still selected; quit the app and open it → Free talk → AC-2 _(agent, 2026-12-12, open: partly: with a faked bot exit and a page reload both halves held)_
- [ ] Turn the internet off during a scenario talk until Disconnected → the picker is back with that scenario selected → AC-1, AC-2
- [x] In Setup needed (no key) and Microphone blocked → no picker → AC-1 _(agent, 2026-12-12: window check, faked states)_
- [ ] Press Shift+Tab from Start to the picker, open it with Space, choose with the arrows and Return → no talk starts while choosing; Tab back to Start and press Space → the chosen scene starts → AC-10
- [ ] Turn on VoiceOver and focus the picker → it is announced as Scenario with the selected name → AC-10
- [x] Resize to 360 × 480 in Ready with no turns, then after a talk, then in Disconnected with the engine error line → header, picker, and Start stay visible without scrolling; with turns on screen the stack is at least 96 px → AC-10 _(agent, 2026-12-12: window check)_

## Commands
- [x] `(cd bot && .venv/bin/pytest)` → all pass, including `tests/test_scenarios.py` (free talk prompt and opening unchanged, each scene's prompt, `scenario_for` for absent, known, unknown, and wrong shape, `session_meta`) → AC-3, AC-7, AC-9 _(agent, 2026-12-12)_
- [x] `uvx pre-commit run --all-files` → ruff, pyright, biome, and tsc pass → AC-1, AC-8 _(agent, 2026-12-12)_
- [ ] With the app closed, run `(cd bot && BOT_TOKEN=check BOT_PORT=7861 HISTORY_PATH=off .venv/bin/python -m tutor_bot)`, then `curl -s -X POST http://127.0.0.1:7861/api/offer -H "Authorization: Bearer check" -H "Content-Type: application/json" -d '{"sdp":"x","type":"offer","requestData":{"scenario":"nope"}}'` → 422 naming the five ids; the log shows no session started → AC-9 _(agent, 2026-12-12, open: partly: the 422 named the five ids; the log half was not checked)_
- [x] `grep "Session started" ~/Library/Logs/english-skills/bot.log` after the talks → each line names its scenario id → AC-9 _(agent, 2026-12-12: test bot log)_

## Acceptance-criteria coverage
- AC-1 … the first two steps, the Disconnected and Setup steps · AC-2 … the first two steps, the Stop and restart steps · AC-3 … the free talk step and pytest · AC-4 … the opening steps · AC-5 … the in scene and word meaning steps · AC-6 … the recast step · AC-7 … the query and pytest · AC-8 … the header and label steps · AC-9 … the curl, the log grep, and pytest · AC-10 … the keyboard, VoiceOver, and 360 × 480 steps

## Value sourcing
- [x] The options come from `/health` → covered by the first step; pytest checks `scenario_choices()` order _(agent, 2026-12-12: window check)_
- [ ] The selected scenario comes from the window's memory, `free_talk` at launch → covered by the restart and reopen step
- [x] The system instruction and opening come from the chosen scenario → covered by the opening steps and pytest (vary: switch scenario between two talks without reopening, and expect the new part with nothing from the old one) _(agent, 2026-12-12: test talks on one running bot)_
- [x] The saved name and id come from the same scenario → covered by the query step _(agent, 2026-12-12: throwaway history file)_
- [x] The tag and label come from the list entry of the selected id → covered by the header step _(agent, 2026-12-12: window check)_

## Results, 2026-12-12

How the agent checked, on main at 81408b2: the test bot is the real bot with real Gemini on a throwaway history file; test talks use the synthetic `say` voice; the window check is the built window in an off screen WebKit view with the app shell and the microphone faked (setup screens from faked states). None of it is the installed app or a real voice. The agent stopped when the user asked to close the checks, so unticked steps have either failed, partly passed as noted, or not been run.
