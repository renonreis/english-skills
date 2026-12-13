# Verify: Design system & UI foundation · spec 0003 · 2026-12-07
_Steps derived from spec 0003 acceptance criteria. `/check verify` runs these in the built debug app (`cd app && pnpm tauri build --debug`); compare each screen with its artboard in the Paper file (page Window states)._

## UI / manual
- [x] Open the app on a warm machine → Starting, then Ready, each matching its artboard (wave at rest, title, one wide button with the Space chip, no model checklist) → AC-1
- [ ] Set macOS to Light appearance → the window stays dark → AC-1
- [ ] Turn the network off, quit and open the app → text renders in Geist and mono labels in JetBrains Mono; Web Inspector's Network tab shows no request outside `127.0.0.1` and the app's origin → AC-3
- [x] At Ready press Space without clicking anything → Connecting, then live; press Esc → Ready; hold Space down for 2 s at Ready → exactly one start → AC-4
- [ ] Tab through every state with buttons → each button gets the 2 px focus ring 3 px outside it, in reading order; while Starting press Space → nothing starts → AC-4
- [ ] Talk: at your turn the wave rests in gray; speak → the wave turns white and gray and grows with your voice (louder voice, taller wave); stop talking → Thinking (dim blue, low and slow, TUTOR · Thinking); the tutor answers → the wave turns blue and moves with its voice, the label reads TUTOR → AC-5
- [ ] Ask the tutor something that needs a long answer and watch the wave while it speaks → it grows on loud words and falls to its floor in the pauses between sentences, never a flat line at the floor for the whole reply; turn the Mac's output volume to 0 during a reply → the wave keeps moving (it measures the received track, not the speakers); press Stop, then Start and talk again → the wave still follows the tutor on the second talk → AC-5
- [ ] Say "I want to go to the" and pause → the window stays in listening (YOU), never Still listening; go on and finish → listening, then Thinking after you stop; talk over the tutor → listening at once, no interrupted screen, and the caption stops growing → AC-5, AC-7
- [ ] While the tutor speaks → its caption grows at 20 px; when it stops and you speak → the same caption stays, muted; the next reply replaces it; Stop → the caption is gone → AC-7
- [ ] System Settings › Accessibility › Display › Reduce motion on, then talk → the wave changes color with each state but never moves; turn Reduce motion off while live → the wave starts moving without a restart → AC-6
- [ ] Start the bot with no Gemini key (`security delete-generic-password -s english-skills -a gemini_api_key`) → Setup needed lists one row and shows `scripts/setup --key`; Copy → the button reads "Copied" for about 2 s, and pasting in Terminal gives that exact command; click Copy twice quickly → one "Copied" that lasts about 2 s from the last click; in Tutor stopped, Copy puts the log path on the clipboard; if the clipboard write fails (Web Inspector: override `navigator.clipboard.writeText` to reject) → "Copy failed" for about 2 s and the command stays selectable → AC-8
- [ ] Deny the microphone in a fresh bundle, press Start → Microphone blocked matches its artboard; the notice's Open button opens Privacy & Security → AC-1
- [ ] Kill the bot process while Ready → Tutor stopped with the log path and Copy, matching its artboard; Restart the tutor has keyboard focus when it appears → AC-1, AC-4
- [x] Starting reads "Checking your Gemini key and connection." and Ready reads "Press Start and say hello. Free tier: Google may use what you say to improve its products."; the header tag reads `free talk`, never `offline` → AC-1 _(agent, 2026-12-12: window check)_
- [ ] End a talk from Gemini's side (Wi-Fi off mid talk, per spec 0004) → Disconnected shows the warning reason line; the next Start clears it; no Echo test button appears in any state → AC-1, AC-9
- [ ] With speakers loud and no headphones, talk over the tutor until `echo_suspected` arrives → the informative headphones notice shows; the next Start clears it → AC-9
- [ ] Tab to Copy in Setup needed and press Space → it copies, and no talk starts → AC-4
- [ ] While the tutor speaks, press Stop → Ready shows the wave at rest, no caption, and no clock; the late `BotStoppedSpeaking` changes nothing; then kill the bot process during a talk → Tutor stopped with no caption and no clock; restart, talk, and sleep the Mac for 1 minute → Disconnected with a dimmed wave and no caption → AC-11
- [ ] Resize the window to 360 × 480 in Setup needed with a long `fix` and in live with a long caption → the command wraps, the stage scrolls, the buttons stay at the bottom, the wave fills the narrower width and stays sharp → AC-12
- [x] In the debug build's Web Inspector, run `document.querySelectorAll("canvas").length` while live → `1` (StrictMode did not leave a second siriwave) → invariant: one siriwave instance
- [ ] VoiceOver on: move through live states → it announces each new state title once, reads the button as "Start talking" or "Stop", and does not read the caption as it grows → AC-10

## Commands
- [x] `grep -rnE "#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\(|oklch\(|color-mix\(" app/src --include=*.css --include=*.ts --include=*.tsx` → hits only in `app/src/styles/tokens.css` → AC-2
- [x] After `pnpm tauri build --debug`, `ls app/dist/assets/*.woff2` → both font files are there, and `grep -c "data:font" app/dist/assets/*.css` → 0 → AC-3
- [x] `grep -rn "ClientBotAudioLevel" app/src` → no hits (the tutor's level comes from `LocalMicManager.botLevel()`) → AC-5
- [x] `grep '"siriwave"' app/package.json` → `"siriwave": "2.4.0"` (exact, no caret) → Configuration required
- [x] `uvx pre-commit run --all-files` → passes (Biome and `tsc --noEmit` clean) → AC-2

## Results, 2026-12-12

How the agent checked, on main at 81408b2: the test bot is the real bot with real Gemini on a throwaway history file; test talks use the synthetic `say` voice; the window check is the built window in an off screen WebKit view with the app shell and the microphone faked (setup screens from faked states). None of it is the installed app or a real voice. The agent stopped when the user asked to close the checks, so unticked steps have either failed, partly passed as noted, or not been run.
