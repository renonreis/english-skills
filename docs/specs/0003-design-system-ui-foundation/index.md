# 0003. Dark window design system on Triquetra tokens, with a live voice wave

**Date**: 2026-12-07 (live states aligned with spec 0002 on 2026-12-08; the tutor's level now measured from its remote track, 2026-12-08; engine update 2026-12-08 for spec 0004: Gemini's `/health` codes, the Disconnected reason, the echo test removed, no `offline` tag, the Starting and Ready lines, Notices under the caption, Restart takes focus)
**Status**: In Progress

## Summary

This spec gives the tutor window its look: type, color, spacing, and a few base components (the talk button, a status pill, a notice box, a transcript bubble, and a voice wave). The design lives in Paper, builds on your Triquetra design system, and stays dark only for now. A wave in the middle of the window (the siriwave library, in the Siri style) moves with the real voice level, so you can see at a glance who has the floor. Building it means a token stylesheet, the bundled Geist fonts, five small React components, and every window state the app has today redrawn with them.

## Requirements

**User stories**:
- As the learner, I want to see at a glance whether the tutor is listening, thinking, or speaking, so I know when to talk.
- As the learner, I want to start and stop the conversation with one key, without reaching for the mouse.
- As the learner, I want to read what the tutor is saying while it speaks, since the voice can be hard to follow.
- As the learner, when something is missing or broken, I want the window to tell me plainly what to do, with the command ready to copy.

**Acceptance criteria** (checked in the built debug app, `pnpm tauri build --debug`, against the Paper file named in Decision):
- **AC-1**: Every window state the app has today matches its Paper artboard in layout, copy, and tokens: Starting, Connecting, Ready, Setup needed (missing), Microphone blocked, Tutor stopped (failed), Disconnected, Live your turn, Live listening, Live speaking, Echo suspected, and Disconnected with a reason (spec 0004's `engine_error`). The window stays dark whatever the macOS appearance is.
- **AC-2**: Components take every color, font, size, space, and radius from `app/src/styles/tokens.css`; no other file holds a raw color value (`grep -rnE "#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\(|oklch\(|color-mix\(" app/src --include=*.css --include=*.ts --include=*.tsx` finds hits only in `tokens.css`). Siriwave gets its colors from the `--es-voice-*-rgb` tokens at run time.
- **AC-3**: Geist and JetBrains Mono load from `woff2` files inside the app bundle (not inlined as `data:` URLs, which the CSP blocks); with the network off, the window renders in Geist (not the system font), and no request leaves `127.0.0.1` or the app's own origin.
- **AC-4**: Keyboard. Space, on `keydown`, with no Cmd, Ctrl, or Option held and not a repeat, starts the talk from Ready or Disconnected and stops it from Live, from anywhere in the window, exactly once per press. When focus is on any other button (Copy, Open, Try again, Restart) Space acts on that button the native way and the window handler does nothing. Esc stops the talk from Live and does nothing in every other state. In Starting, Connecting, Setup needed, Microphone blocked, and Tutor stopped the window handler ignores Space. The TalkButton takes focus when it appears or becomes enabled (not on every render), and so does Tutor stopped's Restart button when it appears. Tab reaches every button in reading order, and keyboard focus (`:focus-visible`) shows a 2 px `--tq-color-border-focus` ring 3 px outside the control.
- **AC-5**: While live, the VoiceWave and the state block show who has the floor, following the voice state machine in Feature design: your turn (idle wave, label YOU), listening (neutral curves, amplitude following your microphone level, YOU), still listening (a held turn: the listening wave dimmed and still following your microphone, YOU · Still listening), thinking (dim blue curves, low and slow, no level, TUTOR · Thinking), and speaking (blue curves, amplitude following the tutor's voice level, TUTOR). Talking over the tutor goes straight back to listening; there is no interrupted state (spec 0002). When events overlap, the last event wins. The screen follows each client event with no added delay (no debounce, no transition longer than 150 ms on the state block).
- **AC-6**: With macOS Reduce motion on (`prefers-reduced-motion: reduce`), the VoiceWave never animates: on every mode change it draws one still frame (amplitude 0.5 for listening and speaking, its rest value otherwise) in that mode's colors. Turning Reduce motion on or off during a talk takes effect at the next mode change without a restart.
- **AC-7**: While the tutor speaks, its caption (TranscriptBubble, tutor variant, 20/28) shows the text of its current reply: the `text` of each `BotOutput` with `spoken: true`, trimmed and joined with one space, growing as it goes. A new caption starts with the first spoken `BotOutput` after you started speaking; until then each new spoken `BotOutput` adds to the same caption, even across a pause in the tutor's audio. During your turn and while you speak, the last caption stays, muted. Stop, Disconnected, and Tutor stopped clear it. A caption is never marked cut off: spec 0002 adds no interrupted state, so a reply you cut in on simply stops growing.
- **AC-8**: Setup needed lists one row per `/health` `missing` code, in the order `/health` gives them, with its line from `MISSING_TEXT` as spec 0004 lists them (an unknown code shows `Missing: <code>.`), and shows `/health` `fix` (one command; the bot already joins several with ` && `) in a command row with a Copy button. With `fix` null there is no command row. Copy writes the exact text with `navigator.clipboard.writeText`; on success the button reads "Copied" for 2 s (a new click restarts the 2 s); on failure it reads "Copy failed" for 2 s and the command text stays selectable (`user-select: all`). Tutor stopped's Copy copies the log path the same way. For `gemini_model` and `keychain` (spec 0004) the notice says to quit and open the app again instead of "recovers by itself".
- **AC-9**: `echo_suspected` (spec 0004: an `InterruptionFrame` cut the tutor off and none of your words followed within spec 0004's `ECHO_GRACE_SECS`) shows the informative "The tutor may be hearing itself" notice; it stays until the next Start, Stop, or Disconnected. A talk ended by spec 0004's `engine_error` shows Disconnected with the reason line for its code as a warning Notice; the next Start clears it. There is no echo test (spec 0004 removed it).
- **AC-10**: VoiceOver announces the state title once when it changes (the title element is a polite live region that is always mounted; the pill and the clock are outside it), reads the TalkButton as "Start talking", "Stop", or "Connecting" (the key chip is `aria-hidden`), and never announces the caption (`aria-live="off"`; it stays readable with the VoiceOver cursor).
- **AC-11**: On Stop, Disconnected, or Tutor stopped the window resets the live view: the wave returns to idle (dimmed in Disconnected), the caption clears, the session clock stops, the voice state returns to your turn, both levels return to 0, and client events that arrive after Stop change nothing.
- **AC-12**: At the minimum window size (360 × 480) nothing is clipped: the wave narrows with the window, long commands and log paths wrap (`overflow-wrap: anywhere`), the stage scrolls if a notice and the caption do not fit, and the actions row stays pinned at the bottom. The session clock reads `mm:ss` up to 59:59, then `h:mm:ss`.

## Decision

**Chosen option**: Option 1: Evolve the Paper draft on Triquetra tokens, dark only, with a siriwave VoiceWave.

The window keeps the draft's layout (header, a stage in the middle, a caption, one wide button), takes its tokens from Triquetra with a small `es-` layer for the voice states, replaces the orb with a full width siriwave `ios9` wave colored from those tokens, and ships dark only.

**Design source**: Paper file **English Skills · App UI** (`https://app.paper.design/file/01M8WFS2A8PWPG4TADG4PSRVY8`). Page **Design system** (`p-2-0`): artboards Foundations, VoiceWave, TalkButton & buttons, StatusPill & Notice, TranscriptBubble. Page **Window states** (`p-1-0`): one 420 × 620 artboard per state in AC-1, including Live · Tutor thinking and Live · Held turn (Still listening). The Live · Interrupted artboard is kept only as a record; spec 0002 needs no interrupted state, so it is not built. Read exact values with Paper's `get_jsx` and `get_computed_styles`, never from screenshots. The written guide is [`docs/design.md`](../../design.md).

**Implementation skills**: `vite` (`antfu/skills`, `.claude/skills/vite/`) · `tauri-v2` (`nodnarbnitram/claude-code-extensions`, `.claude/skills/tauri-v2/`)

## Feature design

**Data model sketch**: none. The window keeps no data; every value comes from the bot's `/health`, the Pipecat client events, or the window's own clock.

**State transitions** (what the window shows; the `Phase` union in `App.tsx` stays as it is):

```
starting ─▶ ready ─(Start)─▶ connecting ─▶ live ─(Stop / Esc)─▶ ready
   │          ▲                   │          │
   ▼          │                   ▼          ▼
missing ──────┘              failed      disconnected ─(Start)─▶ connecting
(mic denied on Start) ─▶ mic-blocked ─(Try again)─▶ connecting
```

Inside `live`, the voice state (spec 0002 decides the tutor's behavior and sends `turn_held` and `turn_resumed`; this spec decides how the window reads the events):

```
your-turn ─(UserStartedSpeaking)─▶ listening ─(turn_held)─▶ held
held ─(turn_resumed)─▶ listening
listening, held ─(UserStoppedSpeaking)─▶ thinking
thinking ─(BotStartedSpeaking)─▶ speaking ─(BotStoppedSpeaking)─▶ your-turn
thinking, speaking ─(UserStartedSpeaking)─▶ listening   (you cut in: the tutor stops, per spec 0001 barge in)
any ─(BotStartedSpeaking)─▶ speaking
```

`UserStoppedSpeaking` is the end of your turn (after Smart Turn and any hold), so it starts `thinking`. `turn_held` is the RTVI server message `{"type": "turn_held", "reason": "smart_turn" | "open_ending"}`; the window shows the same cue for both reasons and ignores the reason. `{"type": "turn_resumed"}` comes at your first voice start inside that hold (once per hold; a new hold in the same turn sends `turn_held` again), because Pipecat sends `UserStartedSpeaking` only once per turn. A hold that ends on the wait sends nothing more: `UserStoppedSpeaking` ends it. If `turn_resumed` never arrives, `held` lasts until the turn ends, and the dimmed wave still moves with your voice, so it never looks frozen. `thinking` that gets no `BotStartedSpeaking` stays until you speak or Stop. The last event wins on overlap.

Spec 0004 (2026-12-08): on Gemini, `UserStartedSpeaking` and `UserStoppedSpeaking` come from Gemini's voice activity signals (`ACTIVITY_START`, `ACTIVITY_END`), and `ACTIVITY_END` arrives with the first reply audio, so `thinking` is brief. Nothing sends `turn_held` or `turn_resumed` any more, so `held` is unreachable until feature 5 decides.

**Components** (in `app/src/ui/`, one file each, props typed, no state outside React):

| Component | Props | Notes |
|---|---|---|
| `VoiceWave` | `mode: "idle" \| "listening" \| "thinking" \| "speaking"`, `dim?: boolean`, `levelRef: { current: () => number }` (a getter returning 0 to 1) | Wraps siriwave 2.4.0 (`style: "ios9"`, `autostart: false`). The effect creates one instance on the container ref and its cleanup calls `stop()` and `dispose()`, nulls the ref, and empties the container, so React StrictMode's create, clean, create leaves exactly one canvas and one loop. A `ResizeObserver` recreates the instance when the container width changes (150 ms settle), so it stays sharp at any width and device pixel ratio. Mode sets `curveDefinition` colors from the `--es-voice-*-rgb` tokens (read once with `getComputedStyle`) and the speed (idle 0.02, listening and speaking 0.08). Each animation frame it reads `levelRef.current()` and calls `setAmplitude(clamp(max(0.05, level × 1.4), 0, 1))`; levels never pass through React state. `thinking` uses a fixed amplitude 0.15 and speed 0.03 and reads no level. The held turn is `mode="listening"` with `dim`. Reduce motion (watched with `matchMedia(...).addEventListener("change")`): on each mode change it calls `start()`, sets the still amplitude (AC-6), and calls `stop()` on the next frame. `dim` sets opacity 0.4. Full content width, `--es-wave-height` tall, `aria-hidden`. |
| `TalkButton` | `action: "start" \| "stop"`, `disabled`, `label?` ("Connecting…" while connecting), `onPress` | Native `<button>`, `--es-control-height` tall, full width, primary colors, disabled colors while Starting, Connecting, and Setup needed; key hint chip (Space for start, Esc for stop, none when disabled), `aria-hidden`; takes focus in an effect keyed on `disabled` and `action`, never on plain re-render. |
| `StatusPill` | `tone: "informative" \| "neutral" \| "positive" \| "warning" \| "negative"`, `label` | Dot plus label, `--tq-radius-full`. Live label is `Live · mm:ss`. |
| `Notice` | `tone`, `title`, `body?`, `command?`, `progress?` (0 to 1), `clock?` | Boxed message; `command` renders the mono command row with a Copy button (`navigator.clipboard.writeText`). |
| `TranscriptBubble` | `speaker: "you" \| "tutor"`, `text`, `muted?`, `cutOff?`, `pending?`, `highlight?: [start, end]` | Tutor: plain text 20/28; you: filled bubble right aligned, 16/22, max width 300 px. `cutOff` adds the CUT OFF label (unused until a later feature needs it, since spec 0002 has no interrupted state); `pending` shows three dots; `highlight` colors a span in `--tq-color-fg-link` (unused until a later feature supplies spans). |

**Screen layout** (every state): header (app name, mode tag in mono, StatusPill) · stage, centered vertically (VoiceWave or nothing, then the state block: mono label, 30/34 title, 14/20 line) · caption area with a top border (live only) · any Notice, under the caption and above the actions, where the Paper artboards and the build place it · actions (TalkButton). Window padding `--es-window-padding`, 20 px on top.

**API surface** (what the window reads; nothing new on the bot):

| Source | Event or call | Used for |
|---|---|---|
| Bot `GET /health` | `status`, `missing`, `fix` | Starting, Ready, Setup needed rows and command |
| Pipecat client | `UserStartedSpeaking`, `UserStoppedSpeaking`, `BotStartedSpeaking`, `BotStoppedSpeaking` | voice state |
| Pipecat client | `TrackStarted` (an audio track whose participant is not local: the bot's remote track) | handed to `LocalMicManager.meterBotTrack(track)` for the tutor's level (see Value sourcing); `ClientBotAudioLevel` is not used |
| Pipecat client | `BotOutput` (`text`, `spoken`) | tutor caption |
| Pipecat client | `ServerMessage` `echo_suspected` | the echo notice |
| Pipecat client | `ServerMessage` `engine_error` (spec 0004) | the Disconnected reason |
| Pipecat client | `ServerMessage` `turn_held` and `turn_resumed` (spec 0002) | entering and leaving the still listening state |
| `LocalMicManager` | new: `micLevel(): number`, `meterBotTrack(track: MediaStreamTrack): void`, `botLevel(): number`; `tracks()` also returns the metered track as `bot.audio` | your microphone level and the tutor's voice level, both 0 to 1 (see Value sourcing) |

**Value sourcing**:

| Action | Value produced / displayed | Source |
|---|---|---|
| Live | your mic level for the wave | `LocalMicManager.micLevel()`: an `AudioContext` with an `AnalyserNode` (fftSize 1024) fed by a `MediaStreamAudioSourceNode` on the stream the manager already holds (no second `getUserMedia`). Each call takes the RMS of the time domain samples, converts it to dB, and maps −60 dB..0 dB to 0..1, clamped. The context is created and `resume()`d inside the Start click's call chain (WKWebView starts it suspended) and closed when the manager releases its stream; a second connect reuses or recreates it, never stacks two. `ClientUserAudioLevel` is not used: the transport only forwards the level Daily's media manager reports, and the offline manager replaced Daily's. |
| Live | the tutor's voice level | `LocalMicManager.botLevel()`: the same measure as `micLevel()` (an `AnalyserNode`, fftSize 1024, RMS to dB through the shared `levelFromSamples`, −60 dB..0 dB mapped to 0..1, clamped), on a second `MediaStreamAudioSourceNode` in the same `AudioContext`, fed by `new MediaStream([track])` of the bot's remote audio track. **Where the track comes from**: the client's `RTVIEvent.TrackStarted`, for a track with `kind === "audio"` whose `participant?.local` is not true (SmallWebRTC passes the remote track with no participant; this is the same rule `PipecatClientAudio` uses to find the bot's audio). The window's handler, inside the session guard, calls `manager.meterBotTrack(track)`. `pc.tracks().bot` is not a source: `SmallWebRTCTransport.tracks()` returns its media manager's tracks, and only Daily's manager fills `bot`. **When the graph lives**: `meterBotTrack` builds the source node on the first such event, in the context the Start click already created and resumed. `TrackStarted` fires again on every unmute of the same track, so a call with the track already metered does nothing; a different track (a reconnect) disconnects the old source and meters the new one. `TrackStopped` (the track mutes between replies) changes nothing; the level simply reads silence. The analyser is never connected to `destination`, since `PipecatClientAudio` already plays the voice. `disconnect()` disconnects the node, drops the track, and closes the context along with the mic graph, so `botLevel()` reads 0 after Stop, Disconnected, or Tutor stopped, and also before the track arrives. `ClientBotAudioLevel` is not used: in `@pipecat-ai/small-webrtc-transport` 1.11.4 only Daily's media manager reports it, and the offline manager replaced Daily's. |
| Live | which level the wave reads | listening and held read `micLevel()`, speaking reads `botLevel()`, your turn and thinking read 0; neither level passes through React state |
| Live | the voice state | the client events plus `turn_held` and `turn_resumed`, per the voice state machine in Feature design |
| Live | the caption text | `BotOutput` events with `spoken: true` (sentence aggregates; the bot's RTVI observer sends them by default), trimmed and joined with one space; reset rule in AC-7 |
| Live | the session clock | window clock since `connect()` resolved, ticking once a second, `mm:ss` then `h:mm:ss` past 59:59, stopped by AC-11 |
| Copy | the copied text | `/health.fix` (Setup needed) or `BotInfo.log_path` (Tutor stopped) |
| Setup needed | one row per missing item and its text | `/health.missing` and the existing `MISSING_TEXT` map |
| Setup needed | the command to copy | `/health.fix` |
| Setup needed | recovers by itself, or quit and reopen | `missing` holds `gemini_model` or `keychain` (spec 0004) |
| Disconnected | the reason line | the last `engine_error.code` through `ENGINE_ERROR_TEXT` (spec 0004); cleared on the next Start |
| Tutor stopped | the log path | `BotInfo.log_path` |
| Header | mode tag | `free talk` in every state (the app is no longer offline, spec 0004; feature 7 replaces it with the scenario) |
| Every state | colors, type, space | `app/src/styles/tokens.css`, written by hand from the Paper file's CSS token export (`get_tokens`, format `css`); its header comment names the Paper file and the export date, and each `--es-voice-*-rgb` sits on the line after its color |
| Every state | the words on screen | the Paper artboards; the copy table in `docs/design.md` mirrors them, and Paper wins on a conflict, except the lines spec 0004 changes (below) until Paper is updated |
| Starting | the line | "Checking your Gemini key and connection." (spec 0004; replaces "Loading the models. The first start can take a minute.") |
| Ready | the line | "Press Start and say hello. Free tier: Google may use what you say to improve its products." (spec 0004; replaces "Everything runs on this Mac.") |
| Live | the caption source on Gemini | `GeminiLiveLLMService` turns Gemini's output transcription into `TTSTextFrame` sentences; the RTVI observer holds them until the bot speaks and sends them as `BotOutput` with `spoken: true`, so AC-7 holds; the text can run slightly ahead of the audio (spec 0004) |
| VoiceWave | curve colors | `--es-voice-*-rgb` triplets in `tokens.css`, read once with `getComputedStyle` |

**Tokens**: `tokens.css` declares on `:root` the Triquetra brand and semantic tokens the window uses, with their dark values (`--tq-color-bg-canvas` is `neutral-900`, and so on, as the Paper file holds them), plus the app layer:

| Token | Value | Use |
|---|---|---|
| `--es-voice-idle` / `-rgb` | `neutral-600` / `102, 108, 118` | wave at rest |
| `--es-voice-you-1..3` / `-rgb` | `neutral-0, 300, 500` / `255, 255, 255` · `197, 203, 212` · `131, 138, 148` | you speaking |
| `--es-voice-tutor-1..3` / `-rgb` | `secondary-200, 400, 600` / `202, 224, 255` · `110, 168, 255` · `11, 102, 214` | tutor speaking |
| `--es-voice-thinking-1..3` / `-rgb` | `secondary-500, 700, 800` / `44, 132, 255` · `0, 77, 170` · `0, 49, 114` | tutor thinking |
| `--es-bubble-you-bg` | `--tq-color-bg-surface` | your bubble |
| `--es-text-label`, `--es-text-caption`, `--es-text-state` | 12 px, 20 px, 30 px | label, caption, state title |
| `--es-window-padding`, `--es-control-height`, `--es-wave-height` | 24 px, 44 px, 120 px | layout |

Token names stay semantic so a light theme later only adds a `prefers-color-scheme: light` block with new values.

**Key invariants**:
- One accent: blue belongs to the tutor. Green, yellow, and red appear only in pills and notices.
- Exactly one primary control on screen at a time (TalkButton); everything else is quiet.
- State is never shown by color alone: every state has a label and a title.
- One siriwave instance per window, created once; mode changes never create a second one.

**Security model**: unchanged from spec 0001. The fonts and siriwave ship inside the bundle; no new outside call, no new Tauri permission. The clipboard write needs no capability in WKWebView (it runs on a click).

**Configuration required**: none (no env value). New package: `siriwave` pinned at exactly `2.4.0`. New files: one variable `woff2` each for Geist (weights 400 to 700) and JetBrains Mono (400 to 600), OFL, under `app/src/assets/fonts/`, declared with `@font-face` and `font-display: block`; `vite.config.ts` sets `build.assetsInlineLimit` so fonts are never inlined (a function returning `false` for `.woff2`), since the CSP's `default-src 'self'` blocks `data:` fonts.

**Critical test scenarios**:
- Happy path: Ready → Space → live; speak, the wave turns neutral and follows your voice; the tutor answers, the wave turns blue and the caption grows; Esc → Ready, verifies **AC-4**, **AC-5**, **AC-7**
- Failure case: start with no Gemini key → Setup needed shows one row and the `scripts/setup --key` command; Copy then paste in Terminal gives the exact command; run it and the window reaches Ready by itself, verifies **AC-8**
- Motion: Reduce motion on, then talk → the wave changes color by state but never moves, verifies **AC-6**
- Offline: network off, open the app → Geist renders and the network inspector shows no outside request, verifies **AC-3**
- Thinking and held: say "I want to go to the" and pause → still listening (dimmed wave); finish the sentence and pause → thinking (dim blue), then speaking; talk over the tutor → listening at once, verifies **AC-5**
- Reset: press Stop while the tutor speaks → Ready with the wave at rest, no caption, no clock, and the late `BotStoppedSpeaking` changes nothing, verifies **AC-11**

## Build plan

Skateboard: first the tokens and one screen people see every time (Ready), then the live loop, then the edges.

1. Add `app/src/styles/tokens.css` (Triquetra dark values plus the `es-` layer, from Paper's CSS token export), bundle the two variable fonts with `@font-face`, set the no inline rule for fonts in `vite.config.ts`, import the styles in `main.tsx`, and delete the skeleton rules in `App.css`, satisfies **AC-2**, **AC-3**
2. Build `TalkButton` and `StatusPill`, and the window shell (header, scrolling stage, pinned actions); redraw Starting, Ready, and Connecting with them; add the Space and Esc handler and the focus rule, satisfies **AC-1**, **AC-4**, **AC-12**
3. Add `siriwave@2.4.0` and `VoiceWave` (StrictMode safe cleanup, resize, Reduce motion); give `LocalMicManager` its `micLevel()`, `meterBotTrack()`, and `botLevel()` (the bot's remote track from `RTVIEvent.TrackStarted`, per Value sourcing); wire the live states (your turn, listening, still listening, thinking, speaking, with `turn_held` and `turn_resumed`), the speaking wave on `botLevel()`, the session clock, and the reset on Stop, satisfies **AC-1**, **AC-5**, **AC-6**, **AC-11**, **AC-12**
4. Build `TranscriptBubble` and wire the tutor caption from `BotOutput`; build `Notice` and wire Setup needed (rows, Copy), Microphone blocked, Tutor stopped (Copy of the log path), Disconnected with its `engine_error` reason, and the echo suspected notice, satisfies **AC-1**, **AC-7**, **AC-8**, **AC-9**, **AC-11**
5. Add the live region and accessible names, then run `uvx pre-commit run --all-files` and walk `verify.md` in the built debug app, satisfies **AC-10** and closes **AC-1**

## Consequences

**Positive**:
- The window finally shows who has the floor, which is the main thing a voice tutor needs to say.
- The window shows thinking and a held turn from the start, using spec 0002's `turn_held` signal, and features 6 and 9 get the bubble, so none of them invents a look.
- One token file and semantic names make the later light theme a values only change.

**Negative / tradeoffs**:
- siriwave has had no release since October 2023; a WKWebView or Vite change could break it. It sits behind `VoiceWave`, so a replacement touches one file.
- Dark only ignores the light macOS appearance until the follow up lands.
- The fonts add about 200 KB to the bundle.
- The app's tokens are a copy of Triquetra's in the Paper file and in `tokens.css`; a Triquetra change does not flow in by itself.
- `held` depends on a `turn_held` sender; spec 0002 is superseded and Gemini's server VAD (spec 0004) sends none, so the window never enters it until feature 5's next design decides.
- The caption shows the reply as the bot reports it spoken; if Phonon reports text ahead of the audio, the caption runs slightly early.
- The tutor's level is measured from the received stream, before the speakers: it follows the voice even with the volume at 0, and it runs a few milliseconds ahead of what you hear (the audio element's output latency), which the eye does not notice.
- If WKWebView ever fed silence to a `MediaStreamAudioSourceNode` on a remote WebRTC track, the speaking wave would sit at its floor again. The fallback is the runner up in `rationale.md` (the bot sends its own output level as a server message), which touches the bot.

**Neutral**:
- `LocalMicManager` gains a small Web Audio graph with two analysers (your microphone and the tutor's remote track) in one `AudioContext`; it closes both with the stream.
- `App.tsx` splits into the shell plus the five components; the `Phase` logic stays.

## Follow-up

- [ ] Remove the `ClientBotAudioLevel` listener and the `botLevel` ref from `App.tsx` when `/develop` wires `botLevel()` (built on 2026-12-08 against the old source, which never fires with `LocalMicManager`).
- [ ] Light theme: add the `prefers-color-scheme: light` values from Triquetra's light tokens and design each component in Paper's light mode (deferred by your choice, 2026-12-07).
- [ ] Feature 5's Gemini design (after spec 0004): keep or drop the held state, and update the voice state machine here to match.
- [ ] Paper (with this spec's build): add the Setup needed rows for spec 0004's codes and the Disconnected reason, archive the three echo test artboards, replace the `offline` mode tag, and take the new Starting and Ready lines.
- [ ] No "free tier limit near" state: Google gives no warning before the per minute limit and compression removes the 15 minute cap, so only a talk ended by a limit is shown (spec 0004, the engineer's choice 2026-12-08).
- [ ] Agent Skills and MCP for siriwave: searched on 2026-12-07, none found. Nothing to install or record.
- [ ] Keep the Paper file's Triquetra tokens in step with the Triquetra DS file when Triquetra changes.

## Rationale

See [rationale.md](rationale.md).
