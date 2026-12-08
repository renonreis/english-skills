# 0003. Rationale: dark window design system on Triquetra tokens

## Context

The window today is the spec 0001 skeleton: system font, a few hard coded colors, a heading, one line of status text, and buttons. It works, but it does not say the one thing a voice tutor must say all the time: who has the floor right now. You talk to Sam out loud, so you glance at the window rather than read it; a plain line that says "Tutor is speaking" in a different color is easy to miss. You also find the voice hard to understand, which makes the text of what the tutor says more valuable than it would be in a typical voice app.

The window is small (420 × 620, at least 360 × 480), a WKWebView inside Tauri, and fully offline: no web fonts, no CDN, nothing outside `127.0.0.1`. It has many states that come from the bot's lifecycle (starting, missing with a fix command, microphone blocked, failed with a log, disconnected) and a few that come from the conversation (your turn, listening, thinking, speaking, plus the echo checks from spec 0001). Features 5, 6, and 9 all add screens on top of this window, so whatever look this spec sets becomes the look of everything after it.

Two things already exist. Your Triquetra design system in Paper holds a full token set (neutral, secondary blue, status colors, Geist and JetBrains Mono, a 4 px space scale, light and dark semantic roles) and a component library. And a Paper file, English Skills · App UI, already holds a dark draft of 11 window states built from a copy of those tokens, with a round orb as the state indicator. That draft also shows data the bot does not give (a per model loading checklist) and lacks the echo test states and the interrupted state.

Feature 5 (the live conversation, spec 0002) owns the tutor's behavior: when it holds a turn and what an interruption does. Its spec adds one signal for the window, the `turn_held` app message, says an interrupted reply needs no state of its own (the window goes back to listening), and leaves every other live state for this spec to read from Pipecat's client events. So this spec wires thinking and still listening, and drops the interrupted screen the draft had.

## Options considered

### Option 1: Evolve the Paper draft on Triquetra tokens, dark only, with a siriwave VoiceWave

Keep the draft's layout and tone, move it onto Triquetra tokens plus a small `es-` layer for voice colors, drop what the bot cannot feed, add the missing states, and replace the orb with a full width Siri style wave from the siriwave library that moves with the real voice level.

**Pros**:
- Least rework: the draft's layout already reads well in a small window.
- One design system across your projects; the app adds only what is specific to voice.
- The wave shows activity and level at once, which an orb with fixed rings cannot.

**Cons**:
- siriwave is unmaintained since 2023.
- Dark only leaves the light appearance for later.

### Option 2: Start over with a new visual direction

Treat the draft as reference only and propose a fresh brief (mood, palette, type) before drawing anything.

**Pros**:
- Room for a more distinctive personality.

**Cons**:
- Throws away a coherent draft and costs a full design pass for a single user app.
- A new palette would drift from Triquetra.

### Option 3: Accept the draft as is and only document it

Keep the 11 screens nearly unchanged; the work becomes tokens, components, and `design.md` on top of them.

**Pros**:
- Fastest.

**Cons**:
- Ships screens that need data the bot does not send (the model checklist) and misses states the app already has (echo test running and result).

### Option 4: Option 1 with a hand written canvas wave instead of siriwave

Same as Option 1, but draw the three curves ourselves in about 150 lines of canvas code.

**Pros**:
- No dependency that nobody maintains; full control.

**Cons**:
- More code to write and tune until it looks as good as the library you pointed to.

## Rationale

Option 1 fits the forces best. The window has to make the floor obvious at a glance, and a wave that grows with the actual voice level answers that better than an orb: it shows not just "the tutor is speaking" but that sound is really coming out, and while you talk it proves the microphone hears you. You asked for the siriwave look specifically. The library is MIT, has no runtime dependencies, ships types, and draws on Canvas 2D, which WKWebView handles well; its lack of maintenance is a real risk, but it is contained by wrapping it in one `VoiceWave` component, so Option 4 stays a one file fallback rather than up front work.

Building on Triquetra instead of a fresh palette (Option 2) keeps one design system across your work, and its dark roles already suit a window you glance at while talking. The `es-` layer is small on purpose: voice colors, a few type sizes, and three layout sizes. Using one accent (blue for the tutor) and keeping you neutral leaves green, yellow, and red free to mean "live", "fix this", and "broken" without competing with the conversation.

Option 3 would ship screens with data the bot cannot provide. Rather than extend `/health` for a per model checklist (more bot work for a screen you see for a few seconds), the missing state lists only what `/health` already reports as missing. The tutor caption reuses the transcript bubble, so feature 6 only has to stack bubbles; this answers the "hard to understand" problem in Release 1 without building the whole transcript early.

Dark only is your choice for now; semantic token names keep the light theme a values only follow up.

## Evidence: siriwave check (2026-12-07)

- License MIT; latest version 2.4.0, published 2023-10-19, also the last commit; TypeScript declarations included; no runtime dependencies; npm unpacked size about 90 KB.
- Styles: `ios` (single curve) and `ios9` (three blended curves with `curveDefinition` colors as `"r, g, b"` strings and `globalCompositeOperation: "lighter"`).
- API: `new SiriWave({ container, style, width, height, speed, amplitude, autostart, curveDefinition, ranges, pixelDepth, lerpSpeed })`, then `setAmplitude`, `setSpeed`, `start`, `stop`, `dispose`. Amplitude can be driven from outside each frame; `lerpSpeed` smooths it.
- No React wrapper; open issues mention colour parsing (`hex.replace`), 60 fps, and framework integration, none about high DPI or memory.
- No Agent Skill or MCP server exists for it.

## Evidence: audio levels in the current client

- `@pipecat-ai/client-js` exposes `clientUserAudioLevel` and `clientBotAudioLevel` (the older `localAudioLevel` and `remoteAudioLevel` are deprecated aliases).
- `SmallWebRTCTransport` computes the bot level from the remote track itself, but forwards the local level only from its media manager's events. The app replaced Daily's media manager with the offline `LocalMicManager` (spec 0001), which emits no level, so the user level must be measured in `LocalMicManager`.
- The bot's RTVI observer sends `bot-output` messages by default (`bot_output_enabled: True`) and leaves the server side audio level messages off.
