# 0008. First run in the window: the microphone and the API key

**Date**: 2026-12-12
**Status**: In Progress

## Summary

The first time you open the app, the window gets itself ready to talk without the terminal: it says why it needs the microphone and asks for it, then takes your Gemini API key and stores it in the macOS Keychain (the system's password store). macOS remembers the microphone answer and the Keychain keeps the key, so later starts go straight to Ready. The Rust shell does both system jobs; the bot only learns that it should check the key again. A debug build is signed in a way that lets a rebuild keep the microphone permission.

## Requirements

**User stories**:
- As the learner, I want to know why the app wants my microphone before macOS asks me.
- As the learner, I want to allow the microphone once and never be asked again.
- As the learner, when I blocked the microphone, I want the window to tell me where to turn it on.
- As the learner, I want to paste my API key into the window once, without a terminal, and know it is stored safely.
- As the learner, on later starts I want to see the talk screen right away, with Start ready.

**Acceptance criteria** (checked in the built debug app and with the commands in [verify.md](verify.md)):
- **AC-1 (explain, then ask)**: When macOS has not decided about the microphone, the window shows why it needs it and where your voice goes, with an "Allow microphone" button. macOS asks only after you press it.
- **AC-2 (asked once)**: After you allow it, later starts of the same build never show that screen and macOS does not ask again. An app rebuilt with `scripts/build-app` is not asked again either.
- **AC-3 (denied)**: When the microphone is blocked, at start or after you deny it, the window says so with the path "Privacy & Security › Microphone", a button that opens that pane, and Try again. Once macOS reports the permission as granted, the window moves on by itself.
- **AC-4 (the key)**: With no key stored, the window shows a key field and Save key. A saved key is in the login Keychain (service `english-skills`, account `gemini_api_key`), the bot checks it at once, and the window reaches Ready without a restart.
- **AC-5 (a rejected key)**: When Google rejects the stored key, the window says so on the same screen, and a new key replaces the old one. A talk that ends because Google rejected the key leads back to this screen.
- **AC-6 (the key stays secret)**: The key is never written to a log, a file, an environment variable, or a process argument. The field is masked, is emptied as soon as you press Save, and the key is never shown back. `scripts/check-key-not-logged` covers `bot.log` and `ui.log`.
- **AC-7 (bad input and failures)**: Text that cannot be a key (empty, spaces, quotes, too short) stores nothing and the screen says what to paste. If the Keychain refuses, the screen says so and nothing is lost.
- **AC-8 (later starts)**: With the microphone allowed and a working key, the window goes from Getting ready to Ready, Start has the keyboard focus, and no onboarding screen appears.
- **AC-9 (keyboard)**: Each onboarding screen puts the focus on its button or field, Enter in the field saves, and Space never starts a talk before onboarding is done.
- **AC-10 (setup)**: `scripts/setup` no longer asks for the key; `scripts/setup --key` still replaces it from the terminal.

## Decision

**Chosen option**: Option 1: The Rust shell reads the microphone permission and stores the key; the window draws the steps; the bot only rechecks.

The shell gains three commands (`mic_permission`, `save_api_key`, `open_key_page`), the window gates the talk behind a microphone step and a key step, and the bot gains `POST /api/recheck`.

**Decided for you** (change any of these at review):
- The key step → in the window; `scripts/setup` stops asking for it and `scripts/setup --key` stays as the terminal way to replace it; why: the scope asks for no terminal, and two prompts for one key would confuse. Runner up: keep setup asking too.
- Who writes the Keychain → the Rust shell runs `/usr/bin/security -i` and writes the command, key included, to its input; why: the key never crosses HTTP, never enters an argument list, and the item is owned by `security`, so the bot reads it without a macOS prompt. Runner up: a bot route that stores it.
- What counts as a key → 20 to 512 characters, only letters, digits, `_`, `-`, and `.`; why: it keeps a pasted line from changing the `security` command, and Google judges whether the key is real. Runner up: require the `AIza` shape, which newer keys do not have.
- A wrong key → it is stored, then Google's answer brings the form back; why: one judge of a key (the bot's model check), no second call to Google. The form only appears when there is no working key, so nothing good is overwritten. Runner up: check with Google before storing.
- Rechecking after Save → `POST /api/recheck` drops the bot's cached answer; why: without it the window could show the old "rejected" answer for up to 5 s after a good key. Runner up: wait out the cache.
- Order → microphone first, then the key; why: the microphone step needs no network and explains what the app is. Runner up: the key first.
- "Remembers your answer" → macOS remembers it; the app stores no flag and reads the real permission at every start; why: a flag of ours would be wrong after you change System Settings. Runner up: a flag in the web view's storage.
- "Goes straight to the talk" → straight to the Ready screen with Start focused; the talk does not start by itself; why: opening the app must not send your voice to Google or spend quota. Runner up: connect on open.
- A rebuilt debug app → `scripts/build-app` signs it ad hoc with a fixed designated requirement (the rule macOS uses to decide it is the same app), so a rebuild keeps the permission; why: this Mac has no signing certificate, and without this every rebuild asks again. The cost: any app on this Mac signed with the same identifier would count as this one for the microphone. Runner up: accept the question after each build.
- A plain `pnpm tauri build --debug` → still works, but macOS asks again for it; `scripts/build-app` is the way to build.
- "Get a key" → a button that opens Google AI Studio's key page in your browser; why: you should not have to type the address. Runner up: show the address with Copy.
- Replacing a working key → not in the window (only missing or rejected keys show the field); why: the scope asks for the first key, and a settings screen is more than this feature. Runner up: a "Change key" link on Ready.
- The microphone text macOS shows → now says your voice goes to Google's Gemini; why: the old text said audio stays on this Mac, which stopped being true with Gemini.

**Implementation skills**: `tauri-v2` (`nodnarbnitram/claude-code-extensions`, `.claude/skills/tauri-v2/`)

## Rationale

See [rationale.md](rationale.md).

## Feature design

**Data model sketch**: nothing new is stored by the app. The Keychain item is the one of spec 0004. The microphone answer is macOS's own.

**Which screen** (pure, `app/src/onboarding.ts`), first match wins:

| When | Screen |
|---|---|
| the tutor stopped (`failed`) | Tutor stopped, as today |
| the permission is not read yet | Getting ready |
| permission `undetermined` | Microphone: explain and ask |
| permission `denied` | Microphone blocked |
| `/health` `missing` names `gemini_key` or `gemini_key_invalid` | Gemini key |
| anything else | the window of specs 0003 and 0007 |

A talk that is connecting or live is never interrupted by a step. A Start the bot refuses because the key was removed or rejected since Ready ends as Disconnected once the client stops retrying (a few seconds); the window then asks `/health` once and shows the key screen.

**Screens** (Paper, "English Skills · App UI", the "Onboarding ·" row):

| Screen | Pill | Label · title · line | Body | Button |
|---|---|---|---|---|
| Microphone, first start | Setup needed | Microphone · Let me hear you · Sam listens while a talk is on. macOS asks you once. | notice "Where your voice goes" | Allow microphone (Waiting for macOS… while asking) |
| Microphone denied | Mic blocked | Microphone · I can't hear you · macOS is blocking the microphone for English Skills. | the System Settings notice with Open | Try again |
| Gemini key | Setup needed | Gemini key · Paste your API key · It is kept in your Mac's Keychain and never shown again. | masked field, "Get a key" | Save key (disabled while empty) |
| Key rejected | Setup needed | Gemini key · That key did not work · Google rejected it. Copy all of it and paste it again. | the same | Save key |
| Checking the key | Starting | Gemini key · Checking your key · Asking Google whether it works. This takes a few seconds. | none | Start talking (disabled) |

**API surface**:

| Item | Where | Key inputs | Key outputs | Called by | Key errors |
|---|---|---|---|---|---|
| `mic_permission` | Tauri command, `app/src-tauri/src/mic.rs` | none | `undetermined`, `granted`, or `denied` | the window, at start and every 500 ms until granted | none; restricted reads as `denied` |
| `save_api_key` | Tauri command, `app/src-tauri/src/keychain.rs` | `key` | `()` | the key form | a plain line: not a key, or the Keychain refused (with `security`'s exit code); never the key |
| `open_key_page` | Tauri command, `app/src-tauri/src/lib.rs` | none | `()` | "Get a key" | the OS error text |
| `POST /api/recheck` | `bot/src/tutor_bot/server.py` | none (bearer spawn token) | `{status: "ok"}` | the window after a save | 401 bad token |
| `Readiness.forget()` | `bot/src/tutor_bot/readiness.py` | none | the next `/health` checks again; a check already running is not cached | `/api/recheck` | none |

**Value sourcing**:

| Action | Value produced / displayed | Source |
|---|---|---|
| Show a microphone screen | the permission | `AVCaptureDevice.authorizationStatus(for: .audio)`, read by the shell; it never prompts |
| Allow microphone | the macOS question | the web view's `getUserMedia`, the same call a talk makes |
| Allow microphone, no answer | "macOS did not open the microphone..." | `getUserMedia` failed while the permission is still `undetermined` |
| Show the key screen | whether there is a working key | `/health` `missing` (`gemini_key`, `gemini_key_invalid`) |
| Save key | the key | the password field's value, read once and cleared; trimmed by the shell |
| Save key | the stored item | `security -i`: `add-generic-password -U -s english-skills -a gemini_api_key -l "English Skills Gemini API key" -w <key>` on its input |
| Checking the key | when it ends | the first `/health` answer that is `ready`, `missing`, or `failed` after `/api/recheck` |
| Get a key | the address | the constant `https://aistudio.google.com/apikey` in the shell |
| Build | the signature | `codesign --sign - --identifier <CFBundleIdentifier> --requirements '=designated => identifier "<CFBundleIdentifier>"'` |

**Key invariants**:
- The key exists only in the password field until Save, the Tauri call, the shell's memory, the pipe to `security`, the Keychain, and then as spec 0004 says. No log line, error text, argument list, environment variable, or file holds it.
- `security`'s output is discarded, so no error text can carry the command it was given.
- The window never calls `getUserMedia` on a start where the permission is already granted until you press Start.
- No talk can start while an onboarding screen is shown.

**Security model**: the key field accepts only the characters above, so pasted text cannot add a second `security` command. The new bot route sits behind the same spawn token, Host, and Origin checks as the others and takes no input. The one new risk is the signature rule: it names only the bundle identifier, so another app you run that claims that identifier would get the microphone without asking. That is accepted for a personal tool built on the Mac it runs on.

**Configuration required**: none. `Info.plist` gets a truthful `NSMicrophoneUsageDescription`.

**Critical test scenarios**:
- Fresh start: permission reset, no key: explain, ask, allow, paste, Ready, a talk, verifies AC-1, AC-4
- Second start: quit and open: Ready with Start focused, verifies AC-2, AC-8
- Rebuild: `scripts/build-app` again, open: no question, verifies AC-2
- Deny: the blocked screen, turn it on in System Settings, the window moves on, verifies AC-3
- Wrong key: the rejected screen, then a good key, verifies AC-5
- Secrecy: after the above, `scripts/check-key-not-logged` prints 0, verifies AC-6

## Build plan

Skateboard: the key first (it removes the terminal), then the microphone step, then the build script.

1. `keychain.rs` with the pure command builder and its tests, the `save_api_key` and `open_key_page` commands; a real round trip under the service `english-skills-test` with a fake key, satisfies **AC-4**, **AC-6**, **AC-7**
2. `Readiness.forget()` and `POST /api/recheck`, with pytest for the next check and the check already running, satisfies **AC-4**, **AC-5**
3. `onboarding.ts`, `KeyForm`, the key screens in `App.tsx`, and the way back from a rejected key mid talk, satisfies **AC-4**, **AC-5**, **AC-7**, **AC-9**
4. `mic.rs`, the microphone screens, and the `Info.plist` text, satisfies **AC-1**, **AC-3**, **AC-8**
5. `scripts/build-app`, `scripts/setup` without the key question, `scripts/check-key-not-logged` over `ui.log`, `docs/design.md`, `cargo test` in CI, satisfies **AC-2**, **AC-6**, **AC-10**

## Consequences

**Positive**:
- A first run needs no Keychain command, and a rejected or deleted key is fixed in the window.
- The window knows the microphone state before you press Start.

**Negative / tradeoffs**:
- `scripts/setup` is still needed once: it makes the bot's Python environment and `config.toml`.
- The shell now has macOS only code (the permission read), which CI on Linux does not compile.
- macOS may ask once more the first time you open a `scripts/build-app` build, since its signature differs from the one you allowed before.
- A rebuild keeping the permission is how macOS works with a fixed requirement, but only the real app can prove it (verify).

**Neutral**:
- `/health` keeps `fix: scripts/setup --key` for the key codes; the window shows its form instead.

## Stale specs and rules

- **Spec 0004**: AC-2 (setup stores the key) and AC-3, AC-4 (the Setup needed row with `scripts/setup --key`) are replaced for the window by this spec. The rest of the key's handling stands.
- **Spec 0003 and `docs/design.md`**: new screens; `docs/design.md` is updated with this build.
- **AGENTS.md** (for `/sync`): the build command becomes `scripts/build-app`, the install line no longer says setup asks for the key.

## Follow-up

- [ ] `/sync` after merge: the AGENTS.md edits above.
- [ ] A way to replace a working key from the window, if `scripts/setup --key` turns out to be a nuisance.
- [ ] A packaged app for others (deferred in the scope) needs a real signing identity, which makes the signature rule here unnecessary.
