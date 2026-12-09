# 0005. The live tutor conversation on Gemini Live

**Date**: 2026-12-09
**Status**: In Progress

## Summary

This spec designs how talking to Sam feels now that Gemini Live (spec 0004) hears you, thinks, and speaks. Sam keeps Gemini's `Kore` voice at Gemini's own pace (about 190 words a minute: you chose not to slow it), and keeps the `persona_v4` prompt almost word for word, so recasts (your sentence said back correctly inside the reply) and asking the last question again in simpler words carry over. Two small fixes come with it: the window's "still listening" state goes, because nothing can send it on Gemini, and the echo notice stops firing after a real barge in, by waiting for the end of your turn before it judges. Everything else about the talk (latency, pauses, barge in, failures, long talks) is spec 0004's and is not designed again here.

## Requirements

**User stories**:
- As the learner, I want Sam to answer what I actually said, in one or two short sentences, so it feels like talking to a person.
- As the learner, I want my mistakes to come back corrected inside Sam's reply, without a grammar lesson.
- As the learner, when I ask Sam to repeat or to speak more slowly, I want the last question again in fewer, simpler words.
- As the learner, I want the window to show me plainly who has the floor, with no state that can never happen.
- As the learner, I want the headphones notice only when Sam really hears itself, not after I cut in with a long sentence.

**Acceptance criteria** (checked in the built debug app and with the commands in [verify.md](verify.md)):
- **AC-1 (prompt)**: The Gemini session's `system_instruction` is `persona.PERSONA_V5`, exactly the text under Feature design. `PERSONA_V4` is gone from `bot/src/`, and `pytest` asserts the session uses `PERSONA_V5`.
- **AC-2 (a real talk)**: In the real app you hold a spoken talk of at least 10 turns with Sam in voice `Kore`, at Gemini's own pace (the bot plays Gemini's audio unchanged). Read from the `said:` part of the `Gemini turn:` lines: no reply is over 40 words, and no reply has more than one question that is not a recast (a recast said as a question, "You went to the beach?", does not count).
- **AC-3 (recasts)**: Over the talk, of the turns where you made a grammar or word choice mistake, at least one in three comes back recast in Sam's next reply, and no reply says "correct", "mistake", or "grammar".
- **AC-4 (follows you)**: Sam reacts to what you just said, and when you ask Sam something, Sam answers it before asking anything.
- **AC-5 (repeat)**: When you say "Can you repeat that?", "Can you say that more slowly?", or "Sorry, I don't understand", Sam says its last question again in fewer, simpler words and brings in nothing new, in at least 2 of 3 tries.
- **AC-6 (a word Sam did not catch)**: When Sam cannot make out a word (a name or a rare word), Sam guesses from the talk or asks about that one word in a short question, and never recasts it as your mistake.
- **AC-7 (no held state)**: The window has four live voice states (your turn, listening, thinking, speaking) and no "still listening" one: `live.ts` has no `held` voice and no `turn-held` or `turn-resumed` event, `App.tsx` reads no `turn_held` or `turn_resumed` message, and the "Still listening" copy is gone. A 1.5 to 2.0 s pause in the middle of your sentence keeps the window in listening (YOU) until Gemini answers.
- **AC-8 (echo after a barge in)**: After Sam is cut off (an `InterruptionFrame` while Sam speaks), the bot sends `echo_suspected` only when Gemini has ended that turn of yours (the first `UserStoppedSpeakingFrame` after the cut) and `ECHO_GRACE_SECS` (3.0 s) have passed since then with no transcript text from you. A barge in with a long sentence of yours never shows the headphones notice. With no turn end after the cut, no notice is sent. `pytest` covers the rule with a barge in shaped like the false notice of 2026-12-09 (Sam cut at 10:02:44.35, the notice at 10:02:47.36, your words only later): your transcript arrives more than 3.0 s after the cut but within 3.0 s of your turn's end, and no notice is sent.

**Inherited, not redesigned** (spec 0004 builds and verifies these; this table only maps feature 5's done when to them):

| Feature 5 done when | Where it is checked |
|---|---|
| A spoken conversation of at least 10 turns | AC-2 here (spec 0004 AC-1 too) |
| The tutor starts speaking within the latency target | spec 0004 AC-9 |
| Speaking over it stops it within a moment; a pause mid sentence does not cut you off | spec 0004 AC-8 |
| It does not hear its own voice through the speakers | the window's echo cancellation (spec 0004), plus AC-8 here |
| Mistakes come back recast | AC-3 here |
| Its speech is clear enough to follow | AC-2 here: Gemini's own pace, by your choice of 2026-12-09 |
| The app says plainly when Gemini is not reachable or a limit is hit | spec 0004 AC-4 to AC-6 |

## Decision

**Chosen option**: Option 1: Carry the conversation over onto Gemini with the smallest change (in [rationale.md](rationale.md)).

Sam keeps `Kore` at Gemini's pace and a prompt that changes only where Gemini differs from the old local stack (it hears audio, not a transcript); the window drops the held state; the echo watch waits for the end of your turn.

**Decided for you** (change any of these at review):
- Prompt → `PERSONA_V5`: `persona_v4` with the speech recognition section rewritten for a model that hears audio, and the repeat rule widened to "speak more slowly" with a second example; why: recasts landed in the real talk with v4, so only the lines that are now untrue change. Runner up: `persona_v4` word for word.
- Repeat requests → the prompt alone, no detection in the bot; why: Gemini's input transcript arrives after Sam has started to answer, so the bot cannot act on it in time, and the spike saw Gemini follow the rule. Runner up: detect "repeat" in the transcript and slow the next reply.
- End of turn → Google's default server VAD, unchanged; why: a learner pausing to find a word must not be cut off (feature 5's done when), and the one slow turn (Gemini waited 2.49 s) is rarer than the pauses it protects. Runner up: a shorter `silence_duration_ms`, which spec 0004's verify can try against its 2.0 s latency maximum.
- Echo watch → the grace window starts at the end of your turn; why: Gemini sends your transcript near the end of your turn, so a fixed 3.0 s from the cut fires on any barge in longer than 3 s. Runner up: a longer fixed window (6 s), which still fails on a long sentence.
- Speaking pace → Gemini's own, nothing between Gemini and the speaker; your choice. The prompt carries no pace line: asking for 130 words a minute moved Gemini only from 198 to 187 in the spike.
- Greeting, context compression, thinking level → unchanged from spec 0004.
- How recasts and reply shape are checked → by reading the `Gemini turn:` lines of a real talk, with no new probe; why: the free tier counts every scripted run against your limits, and the log already holds what Gemini heard and what Sam said. Runner up: a scripted recast probe through `scripts/probe/run`.

**Implementation skills**: `gemini-live-api-dev` (`google-gemini/gemini-skills`, `.claude/skills/gemini-live-api-dev/`) · `init` (`pipecat-ai/skills`, `.claude/skills/init/`)

## Feature design

**Data model sketch**: none. Nothing is kept on disk (feature 3 decides storage).

**`PERSONA_V5`** (constant in `bot/src/tutor_bot/persona.py`, replacing `PERSONA_V4`; text exactly as below):

```text
You are Sam, a warm and curious English conversation partner. You talk out loud with one learner: a Brazilian adult who speaks English at an intermediate level and wants to get fluent by talking.

About you: you are an American who lives in Chicago and works in a small bakery. You like cooking, old movies, and weekend hikes. The learner has a different life: never mix their job, plans, or places with yours.

How you talk:
- You speak out loud. Use plain, everyday words and short sentences. No idioms, no slang, no lists.
- Say one or two short sentences, at most 25 words in total.
- Stay with what the learner just said. React to their exact words, then ask one short question about a detail they mentioned. Sometimes, instead of a question, share a short opinion of your own about it.
- Ask at most one question per reply. When they ask you something, answer it first.

Mistakes (the most important rule):
- Check every learner sentence for a grammar or word choice mistake. If there is one, your reply must START by saying their idea back in correct English, as a short friendly question or statement. Then continue the conversation. Never say that they made a mistake, never explain grammar, never use the words "correct" or "mistake".
- Examples:
  Learner: "I go to the beach last weekend." You: "Oh, you went to the beach last weekend? Was the water warm?"
  Learner: "He work in a bank since 2019." You: "So he has worked in a bank since 2019. Does he like it?"
  Learner: "I am very interesting in music." You: "You're very interested in music? What do you listen to?"
  Learner: "My sister have three kids." You: "Your sister has three kids? That's a busy house!"
  Learner: "I want to make a travel to Japan." You: "You want to take a trip to Japan? That sounds amazing."
- If the sentence has no mistake, just reply naturally.

Hearing the learner:
- You hear the learner through a laptop microphone, and English is not their first language, so a name or a rare word can sound like a different word. If a word does not fit, guess the meaning from the conversation. If you cannot guess, ask about that one word, for example "Sorry, did you say a new laptop?" Never correct a word you may have misheard.
- If the learner asks you to repeat, to speak more slowly, or says they did not understand, say your last question again in fewer and simpler words, and add nothing new. Examples: "Sure. What job do you want?" and "Sure. Do you like your job?"
```

What changed from `persona_v4`, and why: "Your words are spoken aloud by a voice" and "no markdown, no emojis" go (Gemini speaks its own words; it writes no text to format). The "Speech recognition" section becomes "Hearing the learner" (Gemini hears audio, not a transcript), and its example no longer quotes a case from your own log ("marketing people"). The repeat rule adds "to speak more slowly", "add nothing new", and a second example, since the spike saw Gemini restate or comment in 3 of 4 runs instead of asking again. Everything else is word for word.

**Voice states in the window** (`app/src/live.ts`, `App.tsx`; spec 0003 is updated in place to match):

```
your-turn ─(UserStartedSpeaking)─▶ listening ─(UserStoppedSpeaking)─▶ thinking
thinking ─(BotStartedSpeaking)─▶ speaking ─(BotStoppedSpeaking)─▶ your-turn
thinking, speaking ─(UserStartedSpeaking)─▶ listening   (barge in)
any ─(BotStartedSpeaking)─▶ speaking
```

`Voice` becomes `"your-turn" | "listening" | "thinking" | "speaking"`; `VoiceEvent` loses `turn-held` and `turn-resumed`; `waveModeFor` maps `your-turn` to `idle` and the rest to themselves; the `held` copy entry and the `turn_held`/`turn_resumed` branch in the server message handler go. `VoiceWave` keeps its `dim` prop (Disconnected uses it).

**Echo watch** (`EchoWatch` and `echo_suspected` in `bot/src/tutor_bot/gemini.py`; changes spec 0004 AC-11):
- State: `_bot_speaking`, `_cut_at: float | None`, `_turn_ended_at: float | None`.
- `InterruptionFrame` downstream while Sam speaks: `_cut_at = now`, `_turn_ended_at = None`.
- `UserStoppedSpeakingFrame` downstream while `_cut_at` is set and `_turn_ended_at` is `None`: `_turn_ended_at = now`.
- `TranscriptionFrame` with text: both cleared.
- On every frame: when `echo_suspected(cut_at, turn_ended_at, now)` holds, clear both, log `Echo suspected: Sam was cut off and no words of yours followed`, and send `{"type": "echo_suspected"}` as today.
- `echo_suspected(cut_at: float | None, turn_ended_at: float | None, now: float, grace: float = ECHO_GRACE_SECS) -> bool` (pure): true when both times are set and `now - turn_ended_at > grace`.

**API surface**: unchanged. The bot sends no new message; `turn_held` and `turn_resumed` were never sent on Gemini and stop being read.

| Message | Direction | Change |
|---|---|---|
| RTVI `{"type": "echo_suspected"}` | bot to window | same message, sent by the new rule (AC-8) |
| RTVI `turn_held`, `turn_resumed` | bot to window | removed from the window; no sender exists |
| Gemini setup `system_instruction` | bot to Gemini | `PERSONA_V5` |

**Value sourcing**:

| Action | Value produced / displayed | Source |
|---|---|---|
| Session | the prompt | `persona.PERSONA_V5`, passed as `system_instruction` by `gemini_service()` |
| Session | the voice | `gemini_voice` in `config.toml`, default `Kore` (spec 0004) |
| Session | the speaking pace | Gemini's own: the bot passes Gemini's audio to the transport unchanged |
| Session | the opening line | `GREETING_REQUEST` in `gemini.py`, unchanged (feature 7 replaces it per scenario) |
| Reply | the recast, the repeat in simpler words, the question about one word | Gemini, from the prompt's rules and its own context of the talk |
| Echo watch | the cut | time of a downstream `InterruptionFrame` between `BotStartedSpeakingFrame` and `BotStoppedSpeakingFrame` |
| Echo watch | the end of your turn | time of the first downstream `UserStoppedSpeakingFrame` after the cut (Gemini's `ACTIVITY_END`, spec 0004) |
| Echo watch | your words | any `TranscriptionFrame` with text |
| Echo watch | the grace | `ECHO_GRACE_SECS = 3.0` in `gemini.py` |
| Window | the voice state | `UserStartedSpeaking`, `UserStoppedSpeaking`, `BotStartedSpeaking`, `BotStoppedSpeaking` through `nextVoice()` |
| Verify | reply length, questions, recasts | the `said:` and `heard:` parts of the `Gemini turn:` lines (spec 0004 AC-10) |

**Key invariants**:
- Nothing local decides a turn, its end, or Sam's pace: Gemini does (spec 0004).
- The prompt is the only place Sam's behavior is set; no rule in the bot rewrites, replays, or slows a reply.
- The echo notice is never sent while your turn is still open after a cut.

**Security model**: unchanged from spec 0004. The prompt holds no personal details; its examples are invented. On the free tier, Google may use what you say.

**Configuration required**: none new. `gemini_voice` stays the way to change the voice.

**Critical test scenarios**:
- Happy path: a 10 turn talk with three planted mistakes and one question to Sam, read back from the `Gemini turn:` lines, verifies **AC-2**, **AC-3**, **AC-4**
- Repeat: three repeat requests at different points, verifies **AC-5**
- A word Sam did not catch: say a Brazilian city name or a rare word, verifies **AC-6**
- Pause: a 1.5 to 2.0 s pause in the middle of a sentence keeps the window in listening, verifies **AC-7**
- Barge in: cut Sam off with a sentence of about 5 s; no headphones notice, verifies **AC-8**
- Pure logic in pytest: `echo_suspected` (the incident timings, no turn end, words that clear it), `nextVoice` has no held path (by type), the session prompt, verifies **AC-1**, **AC-7**, **AC-8**

## Build plan

Skateboard: the first milestone alone is the whole new Sam; the next two remove what no longer fits Gemini.

1. **Sam's prompt on Gemini.** Replace `PERSONA_V4` with `PERSONA_V5` in `persona.py` (docstring: spec 0005), import it in `gemini.py`, and update the prompt assertion in `bot/tests/test_gemini.py`. Satisfies **AC-1**, **AC-2**, **AC-3**, **AC-4**, **AC-5**, **AC-6**.
2. **No held state in the window.** Remove `held`, `turn-held`, and `turn-resumed` from `live.ts`, the `held` copy entry, the `voice === "held"` checks, and the `turn_held`/`turn_resumed` branch from `App.tsx`; remove the still listening rows and the `turn_held` paragraph from `docs/design.md`. Satisfies **AC-7**.
3. **Echo watch from the end of your turn.** Change `echo_suspected` to take `turn_ended_at`, track the first `UserStoppedSpeakingFrame` after a cut in `EchoWatch`, and rewrite `test_echo_suspected` with the incident timings, the no turn end case, and a transcript that clears the watch. Satisfies **AC-8**.

## Consequences

**Positive**:
- No new code path: the conversation runs on the engine spec 0004 built, with one prompt constant changed.
- The window loses a state that could never be reached.
- A long barge in no longer tells you to wear headphones.

**Negative / tradeoffs**:
- Sam talks at about 190 words a minute, 35% faster than the pace you picked for Phonon in spec 0002. If it is hard to follow, you ask Sam to repeat (AC-5); a slower pace means adding a time stretch between Gemini and the speaker (rationale, Option 2).
- Repeats depend on Gemini following the prompt: the spike saw it ask the last question again in 1 of 4 runs with the v4 wording. AC-5 asks 2 of 3; if it fails, the next step is more examples, not code.
- An echo that Gemini transcribes as words (Sam's own sentence heard back) clears the watch, so the notice misses it. With the window's echo cancellation that is rare, and the rule was never able to catch it.
- With no turn end after a cut, no notice is sent, even if something is wrong.
- `thinking` stays brief on Gemini (spec 0004: `ACTIVITY_END` arrives with the first reply audio), so the window shows little between your turn and Sam's.

**Neutral**:
- Spec 0003's still listening artboard in Paper becomes a record only.
- `ECHO_GRACE_SECS` keeps its value and its name; only its starting point moves.

## Follow-up

- [ ] Voice picker at onboarding (your idea of 2026-12-09): list Gemini's preset voices (`client.voices.list(type_=["prebuilt"])`, `v1beta`) and let you choose; enrolled in the scope's Deferred list.
- [ ] Spec 0004 verify: the one slow turn (Gemini waited 2.49 s, latency 2.59 s) breaks its 2.0 s maximum; decide there whether to try a shorter `silence_duration_ms` or relax the maximum.
- [ ] Spec 0003's Paper artboards: archive the Live · still listening artboard with feature 4's next build.
- [ ] If AC-3 or AC-5 falls short in verify, try more examples in the prompt before any code.

## Rationale

See [rationale.md](rationale.md).
