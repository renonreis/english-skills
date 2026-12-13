# English Skills design

How the tutor window looks and why. The decision and its build plan are in [spec 0003](specs/0003-design-system-ui-foundation/index.md); the source of truth for every value is the Paper file **English Skills · App UI** (`https://app.paper.design/file/01M8WFS2A8PWPG4TADG4PSRVY8`), page **Design system** for tokens and components, page **Window states** for every screen. Read exact values from Paper (`get_jsx`, `get_computed_styles`), not from screenshots.

## Direction

An instrument panel at night: a graphite window, one blue light that belongs to the tutor, and a voice wave in the middle that tells you at a glance who has the floor. Big type for the state and for what the tutor says, small mono labels for everything else. One big button; everything else stays quiet. Dark only for now.

## Tokens

The window uses your **Triquetra DS** tokens (`--tq-*`) with their dark values, plus a small app layer (`--es-*`). In code they live in one file, `app/src/styles/tokens.css`; no component holds a raw color.

**Color roles** (Triquetra semantic, dark):

| Role | Token | Use |
|---|---|---|
| Window | `--tq-color-bg-canvas` (neutral 900) | background |
| Surface | `--tq-color-bg-surface` (neutral 800) | your bubble, quiet fills |
| Text | `--tq-color-fg-default` / `--tq-color-fg-muted` | main text / secondary text |
| Tutor label | `--tq-color-fg-link` | the TUTOR label, highlights |
| Lines | `--tq-color-border-default` | caption divider, ghost buttons, command rows |
| Focus | `--tq-color-border-focus` | keyboard focus ring |
| Status | `--tq-color-status-{positive,warning,negative,informative}-{bg,fg,border}` | pills and notices only |
| Primary action | `--tq-color-action-primary-{bg,fg}` | the TalkButton (white on dark) |

**Voice colors** (`--es-voice-*`, each with an `-rgb` triplet for siriwave): idle is neutral 600; you are neutral 0, 300, 500; the tutor speaking is secondary 200, 400, 600; the tutor thinking is secondary 500, 700, 800. Blue means the tutor and nothing else.

**Type** (Geist and JetBrains Mono, bundled):

| Style | Font, size / line height | Token |
|---|---|---|
| State title | Geist 30/34 bold, tracking −0.025em | `--es-text-state` |
| Tutor text in the transcript | Geist 20/28 regular, −0.01em | `--es-text-caption` |
| Your words | Geist 16/22 regular | `--tq-font-size-md` |
| Body | Geist 14/20 regular | `--tq-font-size-sm` |
| Label | JetBrains Mono 12/16 caps, +0.08em | `--es-text-label` |
| Command | JetBrains Mono 14/20 | `--tq-font-size-sm` |

**Space and size**: Triquetra's 4 px scale (`--tq-space-1` to `--tq-space-12`). Window padding 24 px (20 px on top), `--es-window-padding`. TalkButton 44 px tall, `--es-control-height`. Wave 120 px tall, `--es-wave-height`. A choice row 32 px tall, `--es-choice-height`. Radius: controls 6 px, surfaces 8 px, pills full.

## Components

- **VoiceWave**: siriwave 2.4.0 in the classic iOS style (`ios`: five thin lines of one color), full content width. The engineer chose this style after spec 0003 had named `ios9`. Modes, one color each: idle (almost flat, gray), listening (white, follows your microphone level), thinking (blue, low and slow), speaking (light blue, follows the tutor's voice level). With Reduce motion on, it draws one still frame per state.
- **TalkButton**: the one primary control, full width. "Start talking" with a Space chip, "Stop" with an Esc chip, "Cancel" with an Esc chip while a talk connects, a disabled look while the app cannot start. The second click of a double click is ignored, so it never presses what the button just turned into. It holds focus whenever it is enabled.
- **ChoiceRow** (spec 0010): one choice made before Start, on one line: a mono caps label on the left and a native dropdown filling the rest (`--es-choice-height`, surface fill, default border, strong on hover, a chevron). macOS draws the open list and gives it its keyboard and VoiceOver behavior. The artboards are the "Choices ·" row in Paper.
- **StatusPill**: top right. Starting (informative), Ready and Connecting (neutral), Live · mm:ss (positive), Setup needed and Disconnected (warning), Mic blocked and Stopped (negative).
- **Notice**: a boxed message in a tone. Big form: title, a mono command row with Copy, a help line (setup, failure). Compact form: icon, title, one line (echo hint, echo result), or a title with a clock and a bar (echo test running).
- **TranscriptBubble**: the tutor talks big (plain 20/28 text, left), you talk boxed (filled bubble, right, 16/22). Variants: muted, cut off (the reply dimmed, with a CUT OFF label; the live transcript uses it for a reply you cut off), pending (three dots while your words are transcribed), and a highlight span for later features.
- **Transcript** (spec 0007): the stack of turns during and after a talk, in the order they started: your bubbles on the right, Sam's text on the left, growing as words arrive. It follows the latest turn while the view is within 24 px of the bottom; when you scroll up a Latest button appears below it. It is the only part that scrolls, takes Tab focus, and scrolls with the arrow keys, Page Up, and Page Down; it is never announced as it grows.
- **ViewTabs and ReviewPanel** (spec 0011): after a talk, two text tabs, Review (picked) and Transcript, on the line above the stack; the picked one is white with a 2 px underline. The review is one scrolling region: groups under mono labels (Mistakes, Useful phrases, New words), each point as "You said “…”" (muted 14/20), the better version (16/22 medium), and a short note (14/20, neutral 400), then a 12/16 line saying it reads Gemini's transcript. Other states: three dots and "Writing your review…", "This talk was too short to review.", "Nothing to fix this time.", and "The review could not be written." with the reason and a Try again button. While the tabs show there is no wave. The Paper artboards are the "Review ·" row.
- **Quiet buttons**: ghost (Echo test), neutral (Open Settings), inline (Copy, which turns into "Copied").
- **Voice button** (spec 0009): a ghost button, full width and 32 px tall, on its own row above Start: the VOICE label on the left, the voice's name and accent word on the right ("Kore · American"), only the label when the bot cannot say. Shown in Ready and Disconnected, never while connecting, live, or on a setup screen. After a talk it is only as wide as the voice's name, on the same row as Scenario.
- **Segments and VoiceList** (spec 0009): a row of 32 px buttons where the pressed one is filled (accent: American, British, Australian, Indian; gender: All, Female, Male), and a radio list of voices. A row that is not marked takes two lines: the name (16/22 medium) with Google's accent word and the gender on the right (mono label), then Google's description cut to one line (muted 14/20). The marked row has a surface fill and a strong border, adds the pitch, and shows the whole description. The list is the only part of the voice screen that scrolls.

## Screen pattern

Every state uses the same frame, so nothing jumps. While a talk is on screen the layout is **compact**: the wave drops to 48 px (as drawn in the Paper "Transcript" artboards), the state block is one line (mono label, then the title at 20/28 bold, no sentence), and the stack takes the rest of the window, at least 160 px (164 px at 360 × 480 with the echo notice). A label and title too long for one line put the title under the label. The Paper artboards for it are the "Transcript ·" row (tutor speaking, your turn waiting, cut off reply, scrolled up with Latest, Ready after Stop, 360 × 480 with the echo notice); the older live artboards with the caption are renamed "OLD caption". The echo notice and the engine error line sit under the stack, outside the part that scrolls. The Ready sentence is hidden while turns are on screen.

In Ready and Disconnected, and in no other state, a block of choices sits between the stage and the actions (spec 0010): one ChoiceRow per choice, 8 px between rows and above Start. Scenario is the first row, and the voice button (spec 0009) the second. While they show, the transcript stack and the review may shrink to 96 px, so the header, the choices, and Start stay on screen at 360 × 480. After a talk, while there is something to read back, the review gets the room: the two choices share one row without their visible labels, and in Ready the state block is not drawn (VoiceOver still hears the title). In Disconnected the title stays, since it says what happened.

 header (English Skills, a mono tag, the pill) · stage, centered (the wave, then the state block: mono label, title, one line, and any notice) · while a talk is on screen (connecting, live, and after it while its turns remain), the transcript stack under a thin line, then any notice · the choices (Ready and Disconnected) · the actions row at the bottom, always in the same place.

| State | Wave | Label · title | Notice | Actions |
|---|---|---|---|---|
| Starting | idle, dimmed | SETUP · Getting ready | none | TalkButton disabled |
| Connecting | idle, dimmed | the scenario's name · Connecting | none | Cancel |
| Ready | idle | the scenario's name · Ready when you are | none | Start talking |
| Setup needed | none | SETUP · One thing is missing | warning, the fix command; the missing items listed below | TalkButton disabled |
| Microphone blocked | none | MICROPHONE · I can't hear you | warning, where to allow it, with an Open button | Try again |
| Tutor stopped | none | ERROR · The tutor stopped | negative, the log path | Restart the tutor |
| Disconnected | idle, dimmed | the scenario's name · Connection dropped | none | Start talking |
| Live · your turn | idle | YOU · Your turn | none | Stop, Echo test |
| Live · listening | listening | YOU · Listening | none | Stop, Echo test |
| Live · thinking | thinking | TUTOR · Thinking | none | Stop, Echo test |
| Live · speaking | speaking | TUTOR · Speaking | none | Stop, Echo test |
| Echo suspected | as live | as live | informative, headphones | Stop, Echo test |
| Echo test running | speaking | ECHO TEST · Stay quiet | informative, clock and bar | Stop |
| Echo test result | as live | as live | positive passed, or warning failed with the count | Stop, Echo test |

**Copy** (the line under each title; the Paper artboards win on any conflict):

| State | Line |
|---|---|
| Starting | Loading the models. The first start can take a minute. |
| Connecting | Opening the line to the tutor on this Mac. |
| Ready | Press Start and say hello. Everything runs on this Mac. |
| Setup needed | the window's line for the first missing item, for example "The speech recognition model is not downloaded yet." |
| Microphone blocked | macOS is blocking the microphone for English Skills. |
| Tutor stopped | the failure reason, then "Restart usually fixes it." |
| Disconnected | The tutor is still running. Press Start to talk again. |
| Live · your turn | Say something. The tutor is listening. |
| Live · listening | Pause when you finish. It answers right away. |
| Live · speaking | Talk over it any time to cut in. |
| Echo test running | A clip plays. The tutor listens for itself. |
| Live · still listening | Take your time and finish your thought. |
| Live · thinking | Working on a reply. |

The screen says the scenario once (spec 0010). In Ready and Disconnected the dropdown names it, so there is no header tag and no state label. Everywhere else, the voice and past talks screens included, the header tag shows its short name (`free talk`, `interview`, `meeting`, `small talk`, `café`), and in Connecting the state label shows the full name (Free talk, Job interview, Work meeting, Small talk, Ordering at a café). The bot sends both names; the window holds no list of its own.

Feature 5 owns the tutor's behavior (spec 0005). A pause in the middle of your sentence keeps the window on **Listening** until the tutor answers: there is no separate state for it. After your turn ends the window shows **Thinking** until the tutor starts to speak. When you talk over the tutor it simply stops and the window goes back to listening: there is no interrupted screen (the Paper artboard stays only as a record).

## Voice screen

Picking Sam's voice and accent ([spec 0009](specs/0009-voice-and-accent-picker/index.md)). It takes the window under the header; the talk view behind it is only hidden, so it keeps its scroll. The artboards are the "Voice ·" row in Paper.

Top to bottom: VOICE · **Sam's voice** · "Sam uses it from your next talk." (a window 560 px high or less shows the title alone) · the accent segments · the gender segments · the list · Back and the primary button "Use this voice", disabled while the marked voice is the current one (or no voice is marked in the list shown). It opens on the current voice's accent with that voice marked, in view, and focused.

| Case | What shows |
|---|---|
| Loading | three dots and "Loading voices…"; Back, and Use this voice disabled |
| No list | one line saying why, for example "Gemini is not reachable. Check your internet connection."; Back and Try again |
| Nothing under a filter | "No voices with this accent and gender." |
| Save failed | "Could not save your choice. Try again." above the buttons |

A saved voice Google no longer offers ends the talk on Disconnected with "The talk ended: Google does not offer this voice any more. Choose another voice, then press Start."

Below 560 px of height the title is 20/28.

## Past talks

The history ([spec 0012](specs/0012-session-history/index.md)). The artboards are the "History ·" row in Paper. A ghost **History** button sits left of Start in Ready and Disconnected, and the screen it opens takes the window under the header, like the voice screen.

- **The list**: HISTORY · **Past talks**, then one row per talk between two lines: the scenario (16/22 medium) over the date, time, and length (mono label). "Show older" follows the 50th row. Back fills the bottom.
- **One talk**: the date and length label over the scenario (20/28 bold), the Review and Transcript tabs, and Back and Delete at the bottom. A saved transcript opens at its start. A talk with no review offers "Write the review".
- **Delete** replaces the bottom buttons with "Delete this talk? This cannot be undone.", Delete talk (negative fill) on the left, and Keep it (focused) on the right, where Delete was, so a double click deletes nothing.
- **Keyboard**: Esc goes back one step; Space never starts a talk here.

## First run

Before a talk can start, the window takes you through what is missing, microphone first ([spec 0008](specs/0008-onboarding/index.md)). The artboards are the "Onboarding ·" row in Paper. No wave is shown, and Space never starts a talk on these screens.

| Screen | Pill | Label · title · line | Body | Actions |
|---|---|---|---|---|
| Microphone, first start | Setup needed | MICROPHONE · Let me hear you · Sam listens while a talk is on. macOS asks you once. | informative notice "Where your voice goes" | Allow microphone (Waiting for macOS… while asking) |
| Microphone denied | Mic blocked | MICROPHONE · I can't hear you · macOS is blocking the microphone for English Skills. | warning, the System Settings row with Open | Try again |
| Gemini key | Setup needed | GEMINI KEY · Paste your API key · It is kept in your Mac's Keychain and never shown again. | KeyForm | Save key |
| Key rejected | Setup needed | GEMINI KEY · That key did not work · Google rejected it. Copy all of it and paste it again. | KeyForm, the field marked | Save key |
| Checking the key | Starting | GEMINI KEY · Checking your key · Asking Google whether it works. This takes a few seconds. | none | TalkButton disabled |

- **KeyForm**: a masked field (mono, `--es-control-height` tall, strong border, negative border after a rejection) that takes the focus, and a line with a "Get a key" button. Enter saves; the field empties as you save and never shows the key back.

## Interaction

- Space starts or stops from anywhere in the window, once per press; Esc always stops a live talk. When another button has focus, Space presses that button instead, and on a focused dropdown it opens the list without starting a talk. Picking from a dropdown leaves the focus on it.
- On the voice screen Space and Esc never start or stop a talk, and Esc closes it. Arrow keys move the mark, which saves nothing; Enter on a voice uses it. Leaving the screen puts the focus back on the voice button.
- The TalkButton takes focus when it appears or becomes enabled; keyboard focus shows a 2 px focus ring 3 px outside the control.
- Stopping, a dropped connection, or a failure resets the live view: wave at rest, clock stopped, notices cleared. The turns stay on screen after Stop or a dropped connection until the next Start (or a tutor restart) clears them; a bubble still waiting for words is removed.
- At the smallest window (360 × 480) the header and the actions stay in place; outside a talk the stage scrolls and long commands wrap, during one only the stack scrolls.
- VoiceOver hears each new state title once (a polite live region), never the transcript as it grows (it is a labeled region with aria-live off).
- While a talk connects, Esc or Cancel gives up on it and goes back to Ready; Space does nothing there.
- A button shrinks to 0.97 while pressed (160 ms), and the three waiting dots pulse in turn.
- Motion follows the voice; with Reduce motion on, nothing moves, and following the latest turn jumps instead of scrolling smoothly.

## Later

- A light theme from Triquetra's light tokens (the names are already semantic).
