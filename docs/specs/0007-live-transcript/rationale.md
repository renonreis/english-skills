# 0007. Rationale: a live transcript the bot feeds to the window

## Context

The window shows one line today: the tutor's current reply as a caption (spec 0003). Feature 6 asks for the whole conversation, turn by turn, so you can spot your own mistakes. Two things were open: where the stacked transcript sits in a 360 × 480 window that already holds a wave, a state block, a caption, and a Stop button, and where the window gets the text of your turns.

The second question matters because spec 0006 already has a rule for it. Gemini can send your words after Sam has started to answer, and those words belong to the turn you just finished. `SessionRecorder` holds that rule in `learner_target`, in Python. A window that builds its own turns from the events it hears would need the same rule written again in TypeScript, in an app that has no test runner. Spec 0005 also removed the held state from the window on purpose, so the window should not grow a new one.

The text itself is Gemini's transcript of your voice and its transcript of Sam's. Both are known to be imperfect (specs 0004 and 0005): yours can fix your mistakes, and Sam's runs ahead of the audio.

## Options considered

### Option 1: The bot builds the turns and sends each change to the window

The turn rule moves into a pure `TurnTracker`. `SessionRecorder` uses it to save turns, and a new `TurnFeed` observer uses it to send a `turn` server message each time a turn changes, carrying the turn's whole text. The window replaces the turn with the same `seq` and draws the list.

**Pros**:
- One rule, in Python, with pytest cases, used by the history and the window.
- The window stays thin: no held state, no rule about late words.
- Works with `HISTORY_PATH=off`, since the feed does not need the history.
- Each message carries the whole turn, so a lost or repeated message cannot corrupt it.

**Cons**:
- A refactor of `SessionRecorder`, which spec 0006 just built; its tests must keep passing.
- Many small messages while Sam speaks.

### Option 2: The window builds the turns from the events it hears

The window listens to the user transcription and bot output events and assembles turns in a TypeScript helper.

**Pros**:
- No change to the bot.

**Cons**:
- A second copy of the late words rule in another language, which nothing can test next to the first.
- It adds held logic to the window, which spec 0005 took out.
- It depends on which events the Pipecat client version exposes for your words (the observer has deprecated `user-transcription` for `user-input`), a moving target.

### Option 3: The window reads the saved history over HTTP

The bot serves the open session's turns from `history.sqlite3` through a new route, and the window polls it.

**Pros**:
- One source of truth, the saved turns.

**Cons**:
- It needs the history on, and the history only writes a turn at its first words or at the end of Sam's reply, so Sam's text would not grow as it is spoken.
- It needs a new route and polling, which feature 9 was going to design.

## Layout options (asked separately)

1. **Compact live view, the stack fills the window** (chosen). The wave shrinks, the state is one line, the stack is the only scroller, and the last tutor turn is the end of the stack, so the old caption goes away. It needs new Paper artboards.
2. **The stack replaces the caption, the stage stays.** At 480 px high there are about 3 lines left, too little to reread a talk.
3. **A Transcript button over the stage.** It changes nothing until you tap it, but it hides what the feature exists to show.

After Stop, the stack stays until the next Start (chosen) instead of clearing like the caption did. The history screen (feature 9) is a long way off, and reading back right after a talk is when the transcript helps most.

## Rationale

Option 1 is the only one that keeps a single rule for which turn a word belongs to, and it keeps that rule where it can be tested. The refactor costs one task (build step 2) and has a safety net: spec 0006's own acceptance criteria must still pass. The extra messages are tiny and local.

Sending the whole text each time, instead of deltas, trades a few bytes for a window that never has to be right about order or loss. Sorting by `seq` and replacing by `seq` is the only logic the window needs.

The compact layout comes from the window's size. A 360 × 480 window minus the header and the actions row leaves about 350 px. The full stage takes most of it, so any stack beside it is too short to read. Shrinking the wave and the state gives the stack about 240 px, and the wave still shows who has the floor.

Keeping the stack after Stop changes one rule of spec 0003, on purpose and in one place, because nothing else lets you reread a talk until feature 9.

## References

**Project sources** (verifiable, in this repo):
- spec 0006 (`SessionRecorder`, `learner_target`, AC-2 and AC-3) · spec 0005 (no held state in the window, text ahead of the audio) · spec 0004 (Gemini's transcript fixes mistakes) · spec 0003 and `docs/design.md` (the caption, the screen pattern, TranscriptBubble)
- `app/src/App.tsx` (the `ServerMessage` handler and the caption state this replaces) · `bot/src/tutor_bot/gemini.py` (`notify`, the observers) · `bot/src/tutor_bot/history.py`

**Practices & standards**:
- Idempotent updates: send the whole value and replace by key, so a repeat changes nothing.
- Keep decisions in pure functions and I/O at the edges (`AGENTS.md`, `## Rules`).
