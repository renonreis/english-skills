# 0005. Rationale: the live tutor conversation on Gemini Live

## Context

Feature 5 is the walking skeleton: you press Start, talk, and Sam answers by voice, recasting your mistakes. Spec 0002 designed it on the local stack (Phonon Hadley slowed to 0.85x, Smart Turn holds, an open ending rule, a verbatim repeat at 0.75x). None of that was built: on 2026-12-08 the conversation moved to Gemini Live (spec 0004), which hears you, decides when your turn ends, thinks, and speaks, all in Google's cloud. Spec 0004 built the engine with the `persona_v4` prompt and left the conversation design to this feature.

The evidence is one real talk of 14 turns by you on 2026-12-09, plus the spike of 2026-12-08 (PR #17, `docs/spikes/gemini-live.md` on `spike/gemini-live`). In the real talk the median reply latency was 1.12 s; one turn took 2.59 s because Gemini's voice detection waited 2.49 s to close it; recasts landed ("You made some space so it can lie down?"). An echo notice fired once falsely: you cut Sam off at 10:02:44.35 with a long sentence, and Gemini's transcript of it reached the bot after the fixed 3.0 s window had already closed at 10:02:47.36. In the spike Gemini's voice `Kore` ran at a median of 187 to 198 words a minute, about 35% faster than the pace you picked for Phonon, and asking the prompt for 130 words a minute barely moved it. Gemini Live has no speed setting. In the spike's listening check you found Phonon Hadley at 0.85x clearer than Kore.

Three things from spec 0002 have no home on Gemini. The window's "still listening" state was fed by `turn_held` and `turn_resumed`, which the local Smart Turn strategy would have sent; nothing sends them now, so spec 0003 left the state designed but unreachable. The prompt's "Speech recognition" section tells Sam its input is text from a recognizer, which is no longer true: Gemini hears the audio. And the bot side repeat (replay the last reply slower) relied on reading the transcript before the model answered, which Gemini's timing does not allow.

The forces: you want speed, both in the build and in the talk; the free tier counts every scripted run against your limits; the repository is public, so your own talks cannot become test fixtures; and later features (transcript, scenarios, feedback) build on whatever the conversation sends.

## Options considered

### Option 1: Carry the conversation over with the smallest change (chosen)

Keep `Kore` at Gemini's own pace, change the prompt only where it is now untrue, remove the unreachable held state from the window, and start the echo watch's grace window at the end of your turn instead of at the cut.

**Pros**:
- Three small edits on code spec 0004 just built; no new processor, no new dependency.
- Keeps everything the real talk showed working (recasts, latency).
- Fixes the one false notice the real talk produced.

**Cons**:
- Sam stays at about 190 words a minute, faster than the pace you picked for a learner.
- Repeats rest on Gemini following a prompt rule it followed only once in four spike runs.

### Option 2: Slow Sam down in the bot

The same as Option 1, plus a time stretch (WSOLA: overlapping windows of the audio, realigned so the pitch stays) on Gemini's audio before the transport, at 0.8x (about 150 words a minute), set by a config value from 0.7 to 1.0.

**Pros**:
- Brings the pace back near what you chose for Phonon (about 139 words a minute).
- Independent of the prompt, so it holds on every reply.

**Cons**:
- A stateful audio processor in the pipeline: it must reset on every barge in and flush at every reply's end, and the turn log must time the stretched audio.
- The text Gemini sends runs further ahead of the audio you hear, which the live transcript (feature 6) would have to handle.
- Stretch artifacts on a natural voice grow as the rate drops.
- You chose against it on 2026-12-09.

### Option 3: Rebuild spec 0002's turn rules on top of Gemini

Keep the window's held state by sending `turn_held` from a local rule (mic silence inside your turn), and keep the bot side repeat by watching the input transcript.

**Pros**:
- The window would show "still listening" during your pauses.
- A repeat could be slowed on purpose.

**Cons**:
- A local judgment of your turn next to Gemini's, which can disagree with it: the cue could show while Gemini has already decided to answer.
- Gemini's input transcript arrives near the end of your turn or after Sam starts, too late to stop the model's own reply.
- More code for signals Gemini already handles.

## Rationale

Spec 0004 made Gemini the single judge of turns, and the real talk showed that it waits through your pauses and recasts well with `persona_v4`. So the conversation needs no new mechanism. It needs the parts that are now untrue removed (the recognizer wording, the held state) and the one measured defect fixed (the echo window). Option 3 would put a second judge of your turn next to Gemini's, which is the failure spec 0004 removed.

On pace, the spike's evidence favored Option 2: the prompt cannot slow Gemini, and you had found the slower Phonon clearer. You chose to keep Gemini's pace, and that is a fair trade for a skateboard release: Option 2 adds the only stateful audio code in the bot, and it touches barge in, the turn log, and the future transcript. Option 1 keeps the way back open. If Sam is hard to follow over real talks, the stretch sits between `transport.output()` and Gemini with no other part changing, and AC-5 gives you a way to ask Sam again in the meantime.

The echo fix follows from when Gemini sends its transcript: near the end of your turn, not as you speak. A window measured from the cut fires on any barge in longer than the window; a longer window only moves the limit. Measuring from the turn's end (Gemini's `ACTIVITY_END`, which spec 0004 already turns into `UserStoppedSpeakingFrame`) ties the judgment to the moment the words are due.
