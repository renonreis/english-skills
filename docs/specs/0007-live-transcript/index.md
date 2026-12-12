# 0007. A live transcript the bot feeds to the window

**Date**: 2026-12-09 (update 2026-12-12: Sam's words are read where the audio output pushes them, so a cut reply keeps only what had played; Gemini sends the text about 2 s ahead of the voice, and the first push of the frame kept words nobody heard)
**Status**: In Progress

## Summary

While you talk, the window shows the conversation as a stack of turns: what you said in a filled bubble on the right, what Sam said as large text on the left, growing as the words arrive, and scrolling to the latest turn. The bot builds the turns, once, with the same rule that already saves them to history, and sends each change to the window as a small message; the window only draws what it is sent. During a talk the wave shrinks and the state becomes one line so the stack gets the window. The stack stays on screen after Stop until the next Start, so you can read back what you said.

## Requirements

**User stories**:
- As the learner, I want to see my words and Sam's, turn by turn, as the talk goes on, so I can spot my own mistakes.
- As the learner, I want a reply I cut off to show only what Sam had said, and to say so.
- As the learner, I want the view to follow the talk, and to let me scroll back up without it jumping away.
- As the learner, I want to reread the talk after I press Stop.
- As the developer, I want one rule for which turn a word belongs to, so the window, the history, and later the feedback never disagree.

**Acceptance criteria** (checked with pytest, the typecheck, and the commands in verify.md):
- **AC-1 (turns appear)**: In a talk, each of your turns appears as a filled bubble on the right once Gemini transcribes it, and grows as more words come. Each of Sam's replies appears as large text on the left and grows as Sam speaks. Turns are in the order they started, and each one appears once.
- **AC-2 (waiting for your words)**: From the moment you start speaking until your first words arrive, your turn shows as the pending bubble (three dots). A turn of yours that gets no words (noise, a cough) leaves nothing on screen once Sam starts to answer.
- **AC-3 (late words stay with their turn)**: Words Gemini transcribes after Sam has started to answer land in your turn, not in Sam's or a new one. pytest feeds the frames of such a turn to the shared tracker and checks the turns it reports.
- **AC-4 (a cut reply)**: A reply you cut off shows only the text that had played before the cut, dimmed, with a CUT OFF label. A reply that ran to its end has no label and is not dimmed.
- **AC-5 (it follows, and lets go)**: While the view is at the bottom, it stays at the bottom as text grows. When you scroll up, it stops following and a Latest button appears below the stack. Pressing Latest, or a new Start, jumps to the bottom and follows again.
- **AC-6 (layout)**: While connecting and live, the wave is compact, the state block is one line (label and title, no sentence under it), and the stack fills the rest of the window and is the only part that scrolls. At the smallest window (360 × 480) nothing is clipped, the header and the Stop button stay in place, and the stack is at least 160 px tall even with the echo notice showing.
- **AC-7 (after Stop)**: After Stop, or a dropped connection, the turns stay on screen in the Ready and Disconnected states (the layout stays compact while there are turns) until the next Start clears them. A pending bubble still waiting when the talk ends is removed. Restarting the tutor clears them. In Setup needed, Microphone blocked, and Tutor stopped the stack is not shown.
- **AC-8 (one rule, no history needed)**: The turns come from one pure tracker (`TurnTracker`) that `SessionRecorder` also uses, so the stored turns and the shown turns follow the same rule. With `HISTORY_PATH=off` the transcript still works. Every acceptance criterion of spec 0006 (AC-1 to AC-6) still passes.
- **AC-9 (nothing held in the window)**: The window keeps only the list of turns it was sent and draws it. It has no rule of its own for which turn words belong to, and the caption code is gone (`Caption`, `captionOnSpoken`, `captionOnUserSpeech`, `captionMuted`, the `BotOutput` handler).
- **AC-10 (accessibility)**: The stack is not announced while it grows (`aria-live` off). It can be reached with Tab and scrolled with the arrow keys, Page Up, and Page Down; Space and Esc still start and stop the talk. With Reduce motion on, following the latest turn jumps instead of scrolling smoothly.
- **AC-11 (private)**: The turns reach the window only over the local link the window already uses. Their text is not written to the log, and no new outside call exists.

## Decision

**Chosen option**: Option 1: The bot builds the turns and sends each change to the window.

A pure `TurnTracker` in the bot turns frames into turns; `SessionRecorder` saves them and a new `TurnFeed` observer sends each change to the window as a `turn` server message; the window keeps a list and draws it.

**Decided for you** (change any of these at review):
- Message shape → one `turn` message that carries the turn's whole text every time it changes, and the window replaces the turn with the same `seq`; why: a lost or repeated message cannot corrupt the text, and the window needs no rule. Runner up: send only the new words.
- Where the rule lives → a new pure module `bot/src/tutor_bot/turns.py`; `SessionRecorder` and `TurnFeed` each hold their own tracker on the same frames; why: both see the same frames in the same order, so they produce the same turns, and neither depends on the other being on. Runner up: one shared tracker with two listeners.
- A pending turn → your turn counts as open from `UserStartedSpeakingFrame` until Sam's turn opens or your next turn opens; it shows the dots while it has no words and is open; why: late words still reach it. Runner up: close it at `UserStoppedSpeakingFrame`.
- Muting → no turn is muted, except a cut reply (dimmed with its label); why: you are here to read your mistakes, and dimmed text is hard to read. Runner up: dim every turn but the newest.
- Following the latest turn → follow only while within 24 px of the bottom; why: reading back a mistake must not be undone by the next word. Runner up: always snap to the bottom.
- The compact look → the wave drops from its full height to a compact one (start with 48 px), the state block becomes label and title on one row; the Paper artboards set the final values; why: gives the stack about 240 px at 360 × 480. Runner up: keep the stage and show about 3 lines.
- Where notices go → the echo notice and the engine error line sit under the stack, outside the scrolling part; why: they must stay visible. Runner up: inside the stack as a turn.
- The Ready line after a talk → hidden while turns are on screen (the free tier line was shown before the first talk); why: no room, and it comes back once Start clears the stack. Runner up: show it above the stack.
- Keyboard → the stack takes Tab focus and scrolls with the arrow keys; Space keeps meaning Start or Stop, as the window's rule says; why: a scrolling region must be reachable without a mouse. Runner up: not focusable.
- Design source → Paper, the file "English Skills · App UI"; the artboards come first in the build plan.
- Logging → turn text is never logged; why: spec 0004 keeps what you say out of the log. Runner up: log at debug level.

**Implementation skills**: `tauri-v2` (`nodnarbnitram/claude-code-extensions`, `.claude/skills/tauri-v2/`) · `init` (`pipecat-ai/skills`, `.claude/skills/init/`)

## Rationale

See [rationale.md](rationale.md).

## Feature design

**Data model sketch**: no new table; nothing new is stored. The turn the window draws is a message:

| Field | Type | Notes |
|---|---|---|
| `type` | string | always `turn` |
| `seq` | integer | the turn's order, from 1, the same counter the history uses |
| `speaker` | string | `learner` or `tutor` |
| `text` | string | the whole text of the turn so far, trimmed words joined with one space; empty while your turn waits for words |
| `interrupted` | boolean | true when Sam was cut off; always false for `learner` |
| `open` | boolean | true while the turn can still change |

In the window, `Turn` is the same five fields (without `type`), held in a list sorted by `seq`.

**State transitions** (a turn in the tracker, the same rule as spec 0006's `SessionRecorder`):

- Your turn: opens at `UserStartedSpeakingFrame` with empty text, or at its first words when none was open. It takes words while it is the turn you are in, or your last turn when none is open (late words). It closes when Sam's turn opens, when your next turn opens, or when the talk ends.
- Sam's turn: opens at `BotStartedSpeakingFrame` or at its first text. It takes `TTSTextFrame` text from the audio output's push (`reads_push`), so words count when they play. `InterruptionFrame` while it is open sets `interrupted`. It closes at `BotStoppedSpeakingFrame` or when the talk ends.
- Each change reports the changed turns, so a close and an open that happen together report both.

**API surface** (no HTTP route; one server message and a few pure functions):

| Item | Where | Key inputs | Key outputs | Called by | Key errors |
|---|---|---|---|---|---|
| `TurnTracker` | `bot/src/tutor_bot/turns.py` | one event at a time: your turn started or stopped, your words, Sam's turn started or stopped, Sam's text, an interruption, the end of the talk | the list of turns that changed | `SessionRecorder`, `TurnFeed` | none: it never raises on an odd order of events |
| `TurnFeed` | `bot/src/tutor_bot/turns.py` | frames, first push only, like the other observers | a `turn` server message per changed turn | `run_session` | a failed send is logged without the text and the talk goes on |
| `turn` message | RTVI server message (`send_server_message`) | the fields above | none | the window's `ServerMessage` handler | a message with a wrong shape is ignored |
| `parseTurn(data)` | `app/src/live.ts` | the message data | a `Turn` or `null` | the `ServerMessage` handler | `null` for any wrong field |
| `applyTurn(turns, turn)` | `app/src/live.ts` | the list, one `Turn` | the list with that `seq` replaced or added, sorted by `seq`, and a turn with empty text that is not open removed | the handler | none |
| `endPending(turns)` | `app/src/live.ts` | the list | the list without turns that have empty text | Stop, Disconnected | none |
| `Transcript` | `app/src/ui/Transcript.tsx` | the list, the voice state | the stack, the follow behavior, the Latest button | `App` | none |

**Value sourcing** (every value the window draws or the bot sends, and where it comes from):

| Action | Value produced / displayed | Source |
|---|---|---|
| Show your turn | its text | `TranscriptionFrame.text`, stripped, joined with one space (the same rule as spec 0006) |
| Show your turn | which turn late words join | `learner_target`: the turn you are in, else your last (spec 0006), moved into `TurnTracker` |
| Show your turn | the pending dots | the turn has empty `text` and `open` is true (from the tracker) |
| Show Sam's turn | its text | `TTSTextFrame.text` as pushed by the audio output, stripped, joined with one space |
| Show Sam's turn | the CUT OFF label and the dimming | `interrupted`, set by `InterruptionFrame` while Sam's turn is open |
| Order the stack | the order | `seq`, the tracker's counter, taken when a turn starts |
| Hide an empty turn | whether a turn with no words shows | `text` empty and `open` false means hidden; `endPending` at Stop and Disconnected |
| Follow the latest turn | follow or not | the stack's `scrollTop`, `scrollHeight`, and `clientHeight`: following while within 24 px of the bottom |
| Compact layout | compact or full | phase is `connecting` or `live`, or turns exist while the phase is `ready` or `disconnected` |
| Clear the stack | when | the start of a Start, and a bot restart; never at Stop, Disconnected, or a failure |
| Reduce motion | smooth or instant scroll | the `prefers-reduced-motion` media query, the same source as the wave |

**Key invariants**:
- A `turn` message always carries the whole text of its turn, so the window replaces and never appends.
- Two turns never share a `seq`; the window shows each `seq` once.
- Words that arrive late join your last turn, never a turn of Sam's (spec 0006, AC-2).
- The stored turns and the shown turns come from the same `TurnTracker` code.
- The window keeps no rule about speakers, late words, or cuts.

**Security model**: single user, local only. The turns travel over the window's existing local link, behind the spawn token. Their text is never logged. Nothing leaves the Mac that did not already leave for Gemini.

**Configuration required**: none. No new environment variable, key, or setting.

**Critical test scenarios** (each maps to an acceptance criterion):
- Happy path: you speak, Gemini transcribes, Sam answers; the stack shows your bubble, then Sam's text growing, in order, and follows to the bottom, verifies AC-1, AC-5.
- Late words: Gemini sends your last words after Sam starts; they stay in your turn, verifies AC-3.
- A cut reply: you talk over Sam; the reply stops at what had played, dimmed, with CUT OFF, verifies AC-4.
- Noise: a cough opens your turn and no words come; the dots show, then vanish when Sam starts, verifies AC-2.
- History off: `HISTORY_PATH=off`, the stack still fills, verifies AC-8.
- Stop and read back: press Stop; the turns stay; Start clears them, verifies AC-7.
- Smallest window: 360 × 480 with the echo notice up; the stack keeps 160 px and the Stop button stays, verifies AC-6.

## Build plan

Approach: Skateboard (the thinnest usable whole first, then grow it). The first working slice is the bot's turns reaching a plain list in the window; the layout work comes after it, once the Paper artboards say how it looks.

1. Write `TurnTracker` in `bot/src/tutor_bot/turns.py` as a pure class with its event methods, and pytest cases for AC-3 (late words), AC-4 (a cut reply), and AC-2 (a turn with no words), satisfies **AC-2**, **AC-3**, **AC-4**
2. Move `SessionRecorder` onto `TurnTracker` (delete its own `OpenTurn`, `joined`, and `learner_target` once nothing uses them); spec 0006's tests pass unchanged, satisfies **AC-8**
3. Add `TurnFeed` and wire it into `run_session` beside the other observers, sending `turn` through `notify`; with pytest cases on the message sequence of a talk, and none that logs text, satisfies **AC-1**, **AC-8**, **AC-11**
4. Draw the live transcript in Paper ("English Skills · App UI"): the compact live view, the pending bubble, a cut reply, the stack scrolled up with Latest, the view after Stop, and the view at 360 × 480 with the echo notice; set the compact wave height; archive the old caption artboards, satisfies **AC-6**, **AC-7**
5. In `app/src/live.ts`, add `Turn`, `parseTurn`, `applyTurn`, and `endPending`; remove `Caption`, `captionOnSpoken`, `captionOnUserSpeech`, and `captionMuted`; in `App.tsx`, keep a `turns` list fed by the `turn` message, clear it at Start and on a bot restart, call `endPending` at Stop and Disconnected, and drop the `BotOutput` caption handler, satisfies **AC-1**, **AC-2**, **AC-7**, **AC-9**
6. Build `app/src/ui/Transcript.tsx` from `TranscriptBubble` (use its `cutOff` and `pending` variants, drop the unused `highlight` only if nothing else needs it), the compact layout in `App.tsx` and `App.css` (the compact wave height token, the one line state, the stack as the only scroller, notices under it), the follow rule and the Latest button, satisfies **AC-5**, **AC-6**, **AC-7**
7. Accessibility and the verify walk: focus and arrow key scrolling, `aria-live` off, Reduce motion, Space and Esc unchanged; update `docs/design.md` (screen pattern, interaction, copy) to match the Paper artboards, satisfies **AC-10**, **AC-6**

## Consequences

**Positive**:
- One rule for turns: what you read in the window and what the history stores cannot disagree, and feature 8 (feedback) reads the same turns.
- The window gets simpler: the caption state and its muting rules go away.
- The transcript does not depend on history being on.

**Negative / tradeoffs**:
- Gemini's transcript of your words sometimes fixes your mistakes while transcribing (spec 0004 saw "I made" for "I make"), so the transcript can hide the very mistake you want to see. This is the feature's main limit, and feature 8 decides what to do about it.
- Sam's text runs a little ahead of the audio you hear (spec 0005). A reply you cut off can show a few words you did not hear before the cut.
- A turn message per change means many small messages while Sam speaks. On the local link this is cheap, but if the window ever stutters, batch them (a follow up, not a build task).
- The Ready screen after a talk no longer shows the free tier line while turns are on screen.
- Spec 0003 said Stop clears the live view and the caption; that rule changes for the transcript (the stack stays until Start). The wave, the clock, and the notices still reset.

**Neutral**:
- `TranscriptBubble` is reused; its `highlight` variant stays for feature 8.
- Old turns stay in the window's memory only until the next Start; nothing is saved by the window.

## Follow-up

- [ ] Spec 0003 and `docs/design.md`: the caption, the "Stop clears the live view" line, and the screen pattern now differ for the transcript; update both with build step 7, and run `/sync` after merge.
- [ ] Feature 8 (feedback): the transcript shows Gemini's version of your words, which can hide a mistake; decide there how to find mistakes anyway (spec 0006 follow up).
- [ ] If the many `turn` messages make the window stutter while Sam speaks, send them at most every 100 ms per turn.
- [ ] Feature 9 (history): can reuse `Transcript` to show a saved session, fed from `get_session` instead of messages.
