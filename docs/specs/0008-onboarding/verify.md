# Verify: onboarding · spec 0008 · 2026-12-12
_Steps derived from spec 0008 acceptance criteria. `/check verify` runs these; `/test` locks the durable ones._

Build with `scripts/build-app`, then `open "app/src-tauri/target/debug/bundle/macos/English Skills.app"`. Have your API key at hand before you start: some steps delete the stored one. Never paste it anywhere but the window's key field or `scripts/setup --key`.

To get a fresh start: quit the app, then `tccutil reset Microphone com.renonreis.englishskills` and `security delete-generic-password -s english-skills -a gemini_api_key` (it prints no key).

## UI / manual
- [ ] Fresh start: open the app → "Let me hear you", the "Where your voice goes" notice, and Allow microphone with the focus; macOS has not asked yet → AC-1, AC-9
- [ ] Press Allow microphone → macOS asks once, with the text that names Google's Gemini; choose Allow → the key screen, with the focus in the field → AC-1, AC-9
- [ ] Press Space on the Microphone screen and on the key screen → no talk starts (on the first it presses the focused button; in the field it types a space) → AC-9
- [ ] Type `abc`, press Enter → "That does not look like an API key..." and the field is empty; nothing is stored (`security find-generic-password -s english-skills -a gemini_api_key` says not found) → AC-6, AC-7
- [ ] Paste 30 random letters, press Save key → Checking your key, then "That key did not work" with an empty field, within about 10 s → AC-5, AC-6
- [ ] Press Get a key → your browser opens Google AI Studio's API key page → AC-4
- [ ] Paste your real key (Cmd+V), press Enter → it shows as dots, the field empties, Checking your key, then Ready with Start focused, within about 10 s and with no restart → AC-4, AC-6
- [ ] Press Start (or Space) → Sam greets you; no second microphone question → AC-4, AC-8
- [ ] Quit and open the app → Getting ready, then Ready with Start focused; no onboarding screen and no macOS question → AC-2, AC-8
- [ ] Run `scripts/build-app` again (change any window text first so the binary differs), open → no microphone question → AC-2
- [ ] With the app closed, turn English Skills off under System Settings › Privacy & Security › Microphone, open → "I can't hear you" with Open and Try again; Open shows that pane → AC-3
- [ ] Turn it on again with the app open → the window moves on by itself or after Try again; if macOS asks to quit and reopen, do it → AC-3
- [ ] Reset the permission, open, press Allow microphone, choose Don't Allow → the blocked screen → AC-3
- [ ] Delete the key while the app is on Ready, wait 10 s, press Start → Connecting for a few seconds, then the key screen → AC-4
- [x] Resize to 360 × 480 on the Microphone and key screens → nothing is clipped; the stage scrolls and the button stays → AC-1 _(agent, 2026-12-12: window check, faked states; the content fit without scrolling)_

## Commands
- [ ] `scripts/check-key-not-logged` after the steps above → 0 matches in every `bot.log*` and `ui.log*` → AC-6
- [x] `ps -Eww -p "$(pgrep -f 'python -m tutor_bot')" | grep -c AIza` → 0 → AC-6 _(agent, 2026-12-12: test bot: 0)_
- [x] `codesign -d -r- "app/src-tauri/target/debug/bundle/macos/English Skills.app"` → `designated => identifier "com.renonreis.englishskills"` → AC-2
- [x] `cargo test --manifest-path app/src-tauri/Cargo.toml` → the command builder cases pass → AC-6, AC-7
- [x] `cargo test --manifest-path app/src-tauri/Cargo.toml -- --ignored` → the round trip under the service `english-skills-test` passes and removes its item; your real item is untouched → AC-4
- [x] `(cd bot && .venv/bin/pytest)` → pass, including the recheck cases → AC-4, AC-5
- [ ] `scripts/setup` with no stored key → it does not ask; it says the app will → AC-10

## Acceptance-criteria coverage
- AC-1 … fresh start and size steps · AC-2 … second start, rebuild, `codesign` · AC-3 … the three denied steps · AC-4 … paste, Get a key, ignored cargo test, pytest · AC-5 … random key step, pytest · AC-6 … empty field steps, both commands on logs and `ps` · AC-7 … the `abc` step and cargo test · AC-8 … quit and open · AC-9 … focus and Space steps · AC-10 … setup step

## Value sourcing
- [ ] The permission comes from macOS, not from a stored flag → covered by the System Settings toggle steps (vary: turn it off between two starts)
- [ ] Whether the key screen shows comes from `/health` `missing` → covered by the fresh start, random key, and Ready steps
- [ ] The key that is stored is the field's value, trimmed → covered by the paste step (vary: paste with a trailing space or newline)
- [ ] Checking ends on the first real `/health` answer after the recheck → covered by the random key and real key steps

## Results, 2026-12-12

Only the ticked commands have been run, and they passed. No manual step has been run in the app. The steps that delete the stored API key are not to be run on the user's Mac (their choice); the microphone steps do not touch the key.

How the agent checked, on main at 81408b2: the test bot is the real bot with real Gemini on a throwaway history file; test talks use the synthetic `say` voice; the window check is the built window in an off screen WebKit view with the app shell and the microphone faked (setup screens from faked states). None of it is the installed app or a real voice. The agent stopped when the user asked to close the checks, so unticked steps have either failed, partly passed as noted, or not been run.
