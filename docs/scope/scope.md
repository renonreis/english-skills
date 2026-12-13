# Scope: English Skills (live voice tutor)

A small macOS app, for you only, where you talk out loud with an English tutor that answers by voice in real time. The conversation runs on Google's Gemini Live in the cloud, so it needs the internet. It corrects you by recasting your sentence the right way inside its reply, so the conversation keeps flowing.

**Build approach:** Skateboard (ship the smallest usable tutor first, then grow it release by release).
**Workflow:** Alpha (after `/develop`, run `/check verify` on the real app: live audio only proves itself when you talk to it). `/architect` is the recommended first stop for a feature with a real decision, but skippable when you already know the build. Any feature can carry its own tag (e.g. `· Beta`) to do more or less.
**Repository:** public, in this folder.

_These are recommendations to keep your build orderly, not requirements. Skip anything that does not fit: if you already know how to build a feature, use `/develop` and skip `/architect`. You decide when a feature is `done`._

**Direction (pivot, 2026-12-08):** the tutor's conversation moves to Google's Gemini Live API (`gemini-4-live`): one cloud model hears you, answers, and speaks. It sits behind the same thin desktop window, whose web view owns the microphone and speaker, so echo cancellation comes for free. You chose it after a spike and after talking to it in the app ([#17](https://github.com/renonreis/english-skills/pull/17), [#19](https://github.com/renonreis/english-skills/pull/19)). The decisions:
- **Gemini only**: the local pipeline (Parakeet, Qwen, Phonon on a private Ollama) is removed, and the app does not work offline.
- **Free tier for now**:
  - Google may use what you say to improve its products, and human reviewers may read it.
  - Long sessions hit the free tier limits after about 10 to 16 minutes.
  - A paid tier is deferred.

Spec 0001 records the local stack this replaces.

**Build order (confirmed 2026-12-09):** finish feature 5 first (build spec 0005), then 6 (live transcript), then 11 and 12 (onboarding, voice and accent picker). After those, build 7 (scenarios), 8, and 9. The data model (3) was pulled forward and is built (spec 0006, 2026-12-09), so only its verify is open. The sections below follow this order, except feature 3, which stays under Foundations.

## At a glance

| # | Feature | Phase | Status |
|---|---------|-------|--------|
| 1 | Stack & architecture | Foundation | in-progress |
| 10 | Gemini Live engine | Foundation | in-progress |
| 2 | Coding standards & tooling | Foundation | done |
| 3 | Data model | Foundation | in-progress |
| 4 | Design system & UI foundation | Foundation | in-progress |
| 5 | Live tutor conversation | Release 1 | done |
| 6 | Live transcript | Release 2 | in-progress |
| 11 | Onboarding | Release 3 | in-progress |
| 12 | Voice and accent picker | Release 3 | in-progress |
| 7 | Practice scenarios | Release 4 | in-progress |
| 8 | End of session feedback | Release 5 | in-progress |
| 9 | Session history | Release 6 | in-progress |

## Foundations

### 1. Stack & architecture · in-progress
Decide the local voice pipeline, the window shell, how the two talk, which local models run speech and chat, and how the app starts and stops the pipeline process. Scaffold a runnable project from it.
**Done when:** the stack is recorded in a spec (with a latency target from end of speech to first spoken word), and the empty window opens on your Mac and reaches a running pipeline process that reports healthy.
- [x] Decide the stack (spec): `/architect stack & architecture`
- [x] Scaffold from the decision: `/develop stack & architecture`
- [x] Build the Smart Turn wait revision (spec 0001, 2026-12-03): `/develop stack & architecture`
  - [x] 2.0 s wait and the resumed pause field on the timing line, with its check cases
  - [x] Summary: the pauses line and the 1.5 s / 2.0 s targets, 2.0 s / 2.5 s for the fallback engines
- [x] Build the Smart Turn wait raise (spec 0001, 2026-12-03): `/develop stack & architecture`
  - [x] 2.5 s wait in the config, `.env.example`, the summary docstring, and check case 1
- [ ] Verify it: `/check verify stack & architecture`
Spec [0001](../specs/0001-stack-architecture/index.md) · code in `bot/`, `app/`, `scripts/`

The Gemini pivot (2026-12-08) replaces this feature's local speech and chat models; feature 10 owns that change. The window, the bot process, its health check, and the WebRTC link stay. The local latency and memory checks in this verify no longer apply.

### 10. Gemini Live engine · in-progress · Beta
Replace the local voice pipeline with Gemini Live (`gemini-4-live`), behind the same window, microphone, and echo cancellation. It covers:
- the API key you provide;
- plain errors when Google is unreachable or a free tier limit is hit;
- removing the local models from setup.

It runs at Beta because it brings a secret, an outside service, and limits that can end a session.
**Done when:** Start talks to Gemini Live with your key, read from a place you set and never logged. Without a key, without the internet, or at a free tier limit, the window says so plainly with the fix. Setup no longer downloads local models, and the app keeps no local speech or chat model.
- [x] Design it (spec): `/architect gemini live engine`
- [x] Build it: `/develop gemini live engine`
  - [x] A talk on Gemini, keyed from the Keychain (AC-1, AC-2, AC-7, AC-8)
  - [x] Setup and the app shell: Keychain step, config.toml, Rust spawn (AC-2, AC-12)
  - [x] Health and failures: model check, error codes, Disconnected reason, echo notice, window copy (AC-3, AC-4, AC-5, AC-6, AC-11, AC-14)
  - [x] Remove the local engine: Ollama, Parakeet, Phonon, Smart Turn, their deps (AC-12)
  - [x] Turn log and the `say` probe (AC-9, AC-10, AC-13)
- [ ] Verify it: `/check verify gemini live engine`
- [ ] Test it: `/test gemini live engine`
Spec [0004](../specs/0004-gemini-live-engine/index.md) · code in `bot/`, `app/`, `scripts/`

### 2. Coding standards & tooling · done
Capture conventions from the real scaffolded project, then install lint, format, and pre-commit for both the pipeline code and the window code.
**Done when:** root `AGENTS.md` reflects the real stack, and lint, format, and pre-commit run clean.
- [x] Capture conventions + tooling choices: `/audit` (root `AGENTS.md`, `## Rules` and `## Tooling`)
- [x] Install the tooling: `/develop tooling` (`ruff.toml`, `pyrightconfig.json`, `bot/tests/`, `app/biome.json`, `.pre-commit-config.yaml`, `.github/workflows/ci.yml`)

### 3. Data model · in-progress
The few things the app keeps on disk: sessions, their turns (who said what, when), the scenario used, and the feedback produced. Release 1 keeps nothing; this shape must still fit history and feedback later without a rewrite.
**Done when:** sessions, turns, scenarios, and feedback are defined with how they are stored locally, and later releases (transcript, feedback, history) fit without a breaking change.
- [x] Design it (spec): `/architect data model`
- [x] Build it: `/develop data model`
  - [x] The store, schema 1, and its tests (AC-7, AC-9, AC-10)
  - [x] Config, health, and the probe: `HISTORY_PATH`, `/health` history, recovery at start (AC-6, AC-7, AC-8)
  - [x] Record each talk: `SessionRecorder` in the pipeline (AC-1 to AC-6)
- [ ] Verify it: `/check verify data model`
Spec [0006](../specs/0006-data-model/index.md) · code in `bot/src/tutor_bot/history.py`, `bot/`, `scripts/probe/run`

### 4. Design system & UI foundation · in-progress
A compact window look: type, color, spacing, the start and stop control, a clear listening, thinking, and speaking state, and the transcript bubble. Designed in Paper.
**Done when:** `design.md` covers type, color, spacing, and the base components, and the talk control is usable by keyboard with a visible state for listening, thinking, and speaking.
- [x] Design it (spec): `/architect design system & UI foundation`
- [ ] Build it: `/develop design system & UI foundation`
  - [x] Tokens and bundled fonts (AC-2, AC-3)
  - [x] Window shell, TalkButton, StatusPill, keyboard and focus (AC-1, AC-4, AC-12)
  - [x] VoiceWave, mic level, live states, and the reset (AC-5, AC-6, AC-11)
  - [x] Caption, notices, setup, microphone, failure, and echo states (AC-7, AC-8, AC-9)
  - [ ] Accessibility and the full verify walk (AC-10, AC-1)
- [ ] Verify it: `/check verify design system & UI foundation`
Spec [0003](../specs/0003-design-system-ui-foundation/index.md) · design in Paper (English Skills · App UI) · [design.md](../design.md) · code in `app/src/ui/`, `app/src/styles/`, `app/src/live.ts`

## Release 1: Smallest usable tutor

### 5. Live tutor conversation · done
Press start, talk in English, and the tutor answers by voice. You can cut in while it speaks and it stops. It keeps the conversation going and recasts your mistakes naturally inside its reply. This slice is the walking skeleton, now on Gemini Live (feature 10).
**Done when:**
- You hold a spoken conversation of at least 10 turns.
- The tutor starts speaking within the spec's latency target.
- Speaking over it stops it within a moment, and a pause in the middle of your sentence does not cut you off.
- It does not hear its own voice through the speakers.
- At least one of your mistakes per few turns comes back recast correctly.
- Its speech is clear enough for you to follow, at Gemini's own pace (you chose not to slow it, spec 0005).
- The app tells you plainly when Gemini is not reachable or a session limit is near.
- [x] Design it (spec): `/architect live tutor conversation`
- [x] Build it: `/develop live tutor conversation`
  - [x] Sam's prompt on Gemini: `PERSONA_V5` (AC-1 to AC-6)
  - [x] No held state in the window (AC-7)
  - [x] Echo watch from the end of your turn (AC-8)
- [x] Verify it: `/check verify live tutor conversation`
Spec [0005](../specs/0005-live-tutor-conversation-gemini/index.md) · code in `bot/`, `app/src/`

Redesign for Gemini Live (pivot, 2026-12-08): spec [0002](../specs/0002-live-tutor-conversation/index.md) was designed for the local pipeline and none of it was built. Spec 0005 (2026-12-09) is the Gemini design: voice `Kore` at Gemini's own pace, `persona_v4` carried over as `PERSONA_V5`, the held state removed.

## Release 2: See what was said

### 6. Live transcript · in-progress
Show what you said and what the tutor said, turn by turn, as it happens, so you can spot your own mistakes.
**Done when:** each of your turns appears once it is transcribed, the tutor's text appears as it speaks, an interrupted reply shows only what was actually said, and the view scrolls to the latest turn.
- [x] Design it (spec): `/architect live transcript`
- [ ] Build it: `/develop live transcript`
  - [x] The turn rule shared: `TurnTracker`, with the recorder moved onto it (AC-2, AC-3, AC-4, AC-8)
  - [x] The bot sends turns: `TurnFeed` and the `turn` message (AC-1, AC-8, AC-11)
  - [x] The design in Paper: compact live view, pending, cut off, Latest, after Stop (AC-6, AC-7)
  - [x] The window keeps and draws turns: `live.ts`, `Transcript`, compact layout, follow the latest (AC-1, AC-2, AC-5, AC-6, AC-7, AC-9)
  - [ ] Accessibility and the verify walk (AC-10, AC-6)
- [ ] Verify it: `/check verify live transcript`
Spec [0007](../specs/0007-live-transcript/index.md) · code in `bot/`, `app/src/`

Spec 0007 (2026-12-09): the bot builds the turns with one rule shared with the history and sends them to the window; the live view gets compact and the stack stays after Stop until the next Start.

## Release 3: First run and your voice

### 11. Onboarding · in-progress · Beta
A first run screen that gets the app ready to talk. It asks for the microphone and remembers your answer, so you are not asked again, and it helps you save your Gemini API key in the Keychain without the terminal (today that is `scripts/setup`). It runs at Beta because it handles a secret and an operating system permission. The spec decides whether the key step moves into the window, and whether a rebuilt debug app is asked for the microphone again.
**Done when:**
- On a first start the window explains why it needs the microphone and asks for it.
- After you allow it, later starts never ask again.
- If you deny it, the window says plainly how to turn it on in System Settings.
- With no key stored, the window takes your key, stores it in the Keychain, and never logs it or shows it back.
- With the microphone and the key ready, Start works right away, and the window goes straight to the talk on later starts.
- [x] Design it (spec): `/architect onboarding`
- [x] Build it: `/develop onboarding`
  - [x] The key from the window: the Keychain command, the recheck, the key screens (AC-4 to AC-7, AC-9)
  - [x] The microphone step: the permission read, explain and ask, blocked (AC-1, AC-3, AC-8)
  - [x] A rebuild keeps the permission; setup stops asking for the key (AC-2, AC-10)
- [ ] Verify it: `/check verify onboarding`
- [ ] Test it: `/test onboarding`
Spec [0008](../specs/0008-onboarding/index.md) · code in `app/src/`, `app/src-tauri/src/`, `bot/`, `scripts/build-app`

### 12. Voice and accent picker · in-progress
List Gemini's preset voices and let you choose Sam's voice and accent, then remember the choice. `Kore` stays the default until you pick another. This takes over the Deferred item "Voice picker at onboarding" (spec 0005).
**Done when:** the window lists the preset voices, you pick one, the next talk uses it, and the choice is still there after a restart.
- [x] Design it (spec): `/architect voice and accent picker`
- [ ] Build it: `/develop voice and accent picker`
  - [x] The chosen voice and accent reach Gemini, with Sam's home to match (AC-2, AC-4, AC-5, AC-8, AC-9)
  - [x] The bot lists Google's voices and saves your pick (AC-1, AC-3, AC-7, AC-11)
  - [x] The design in Paper: the voice button and the voice screen (AC-1, AC-10)
  - [x] The window picker (AC-1, AC-2, AC-6, AC-7, AC-10)
- [ ] Verify it: `/check verify voice and accent picker`
Spec [0009](../specs/0009-voice-and-accent-picker/index.md) · code in `bot/`, `app/src/`

Spec 0009 (2026-12-12): voices are listed by accent (American, British, Australian, Indian) from Google's catalog, and the pick is kept in a file of the bot's own, not in `config.toml`. Build it after feature 11.

## Release 4: Practice with a purpose

### 7. Practice scenarios · in-progress
Before starting, pick a scenario (job interview, work meeting, small talk, ordering at a café, free talk) that sets the tutor's role and opening line.
**Done when:** you pick a scenario before starting, the tutor opens in that role and stays in it, and free talk remains the default.
- [x] Design it (spec): `/architect practice scenarios`
- [ ] Build it: `/develop practice scenarios`
  - [x] Scenarios in the bot: the list, each part's prompt and opening, the choice on the offer, saved with the talk (AC-3, AC-7, AC-9)
  - [x] The picker above Start, the header tag, and the state label (AC-1, AC-2, AC-8)
  - [ ] The picker in Paper, the smallest window, keyboard, and `design.md` (AC-10)
  - [ ] One verify talk per scenario (AC-4, AC-5, AC-6)
- [ ] Verify it: `/check verify practice scenarios`
Spec [0010](../specs/0010-practice-scenarios/index.md) · code in `bot/`, `app/src/`

Spec 0010 (2026-12-12): the bot owns the five scenarios; you pick one in a dropdown above Start, Sam opens and stays in that part, and Free talk is selected every time the app opens.

## Release 5: Learn from each session

### 8. End of session feedback · in-progress
When you stop, the app produces a short review of the session: your mistakes with better versions, useful phrases, and new vocabulary.
**Done when:** stopping a session shows a feedback review within a short wait; each item quotes what you said and a better version; a session too short to judge says so instead of inventing feedback.
- [x] Design it (spec): `/architect end of session feedback`
- [x] Build it: `/develop end of session feedback`
  - [x] The review rules: word count, request, quote check, failures (AC-2, AC-3, AC-4)
  - [x] The bot writes, serves, and saves the review (AC-1, AC-5, AC-6, AC-7, AC-10, AC-12)
  - [x] The window: Review and Transcript tabs, from the Paper "Review" row (AC-1, AC-8, AC-9, AC-11)
- [ ] Verify it: `/check verify end of session feedback`
Spec [0011](../specs/0011-end-of-session-feedback/index.md) · design in Paper (English Skills · App UI) · code in `bot/`, `app/src/`

## Release 6: Look back

### 9. Session history · in-progress
Past sessions saved on your Mac, listed by date and scenario, each opening its transcript and feedback.
**Done when:** every finished session is saved locally, the list shows date, scenario, and length, opening one shows its transcript and feedback, and you can delete a session.
- [x] Design it (spec): `/architect session history`
- [x] Build it: `/develop session history`
- [ ] Verify it: `/check verify session history`
Spec [0012](../specs/0012-session-history/index.md) · design in Paper (English Skills · App UI) · code in `bot/src/tutor_bot/past.py`, `app/src/`

## Deferred
Out of scope for the current build pass, kept so the plan stays honest.
- **Menu bar or floating window**: open the tutor from the menu bar or keep it above other apps
- **Push to talk**: hold a key to speak instead of hands free turn detection
- **Progress over time**: track recurring mistakes and level across sessions · needs a decision
- **Pronunciation feedback**: score or comment on how you pronounce words · needs a decision
- **Paid Gemini tier**: billing with a monthly cap, so your voice is not used to train Google's models and sessions can run longer with context compression (modeled at USD 5 to 13 an hour, not confirmed on an invoice) · needs a decision
- **Offline mode**: the local pipeline (Parakeet, Qwen, Phonon) removed in the Gemini pivot; spec 0001 and the spikes keep how it worked
- **Light theme**: a light window from Triquetra's light tokens (from spec 0003)
- **Packaged app for others**: a signed, installable app bundle, where each person brings their own Gemini key · needs a decision

## Legend

**The decision box.** Every feature carries exactly one, the sub task whose label ends with `(spec)`. Its wording varies (`Design it (spec)` normally, `Decide the stack (spec)` on Stack & architecture), so skills locate it by that `(spec)` suffix, never by an exact label. Every other box is an execution box and `/architect` never ticks one.

**Feature lifecycle**: the scope updates as a feature moves; each row is what it shows and who sets it:

| State | Set by | The feature shows |
|---|---|---|
| `planned` · needs a decision | `/scope` | one box: `Design it (spec): /architect <feature>` |
| `in-progress` (designed) | **`/architect` at spec capture** | `Design it` ticked; spec linked; `Build it: /develop <feature>` + **2 to 5 milestones**; the tier's closing boxes (`Verify it` Alpha+, `Test it` Beta+, `Review it` + `Document it` GA); any surfaced follow up enrolled |
| `in-progress` (building) | `/develop` | milestone sub boxes tick one by one; code pointer filled |
| `in-progress` (verified) | `/check verify` | `Build it` + milestones ticked; `Verify it` ticked |
| `done` | **you, when you decide it is** (any skill sets it when you say so); `/sync` reconciles | boxes you ran ticked, skipped ones marked skipped; the tier's last stage (`Prototype` → after `/develop`; `Alpha` → after `/check verify`; `Beta`/`GA` → after `/test`) is the suggested point to call it done; `/sync` captures conventions |

- **Next step** = the first unticked box (always a command or a tracked milestone).
- **needs a decision** = run `/architect` first; otherwise straight to `/develop` (or `/audit` for standards & tooling). The tag drops once the spec is captured.
- **Atomic build tasks live in the spec's `## Build plan`, not here**: the scope carries only the milestone rollup.
- **Status** `planned` → `in-progress` → `done`, plus `existing` (pre workflow) and `dropped` (de scoped, kept for history).
- **Approach tag** beside a heading overrides the project default for that feature; no tag inherits it.
- **Workflow tier tag** beside a heading (e.g. `· Beta`, `· Prototype`) sets that one feature's rigor above or below the project default; no tag inherits the default.
- **Workflow** (header line) is the project default, what runs after `/develop`: **Prototype** = nothing (trust develop's own build time self check); **Alpha** = `/check verify`; **Beta** = `/check verify` then `/test`; **GA** = adds a fresh model `/check review` then `/document`. A feature built on an unratified decision (an `Assumed` spec) stays flagged, but that never blocks `done`.
- **Pointer line** (`spec <n> · code in <path>`): the spec link added by `/architect`, the code path by `/develop`.
