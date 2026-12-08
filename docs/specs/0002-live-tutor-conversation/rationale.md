# 0002. Rationale: a tutor you can understand who follows what you said

## Context

Spec 0001 built a working voice loop: Parakeet hears you, Qwen 3.5 4B (q4 GGUF) answers through a private Ollama, and Phonon voice `Freya` speaks, with a finished turn median of about 0.87 s. After using it (sessions of 2026-12-03, 4 to 11 turns each), you reported three problems: Sam's voice is hard to understand, the replies feel generic, and the tutor does not follow the conversation.

The log shows each one. You said "Sorry, can you repeat?" and then "Still I cannot understand what you say." in one session. The only instruction about replies was `SYSTEM_PROMPT` in `config.py`: one to three sentences plus a question every turn. History was kept within a session (one `LLMContext` per connection, no reconnects), so the model was not forgetting; it was answering bad input: pauses split one sentence into two turns ("I'm looking for", then the rest; "The", then "And send it."), and in 5 of about 45 turns you started speaking again about 1 to 1.5 s into Sam's reply, because you had not finished. Parakeet also misheard words ("linkaging" for LinkedIn, "Martin people", "Gavita", "buggy hunting"), which a learner tutor can mistake for learner errors.

The forces: the spec 0001 budget (finished turns median at most 1.5 s, worst at most 2.0 s) and the 9 GB memory ceiling on a 16 GB M4; everything local and offline; the repository is public, so your own transcripts cannot become test fixtures; and later features (data model, scenarios, feedback, history) must plug in without a rewrite. Memory across sessions is out of scope here.

## Options considered

### Option 1: Fix in place on the current stack (chosen)

A new prompt with a light persona, a recast first rule, a speech recognition rule, and a repeat rule; chat settings that bound the reply (`max_tokens`, lower temperature); an American Phonon voice slowed in the bot with a pure time stretch; two deterministic turn rules (wait on an open ending, merge an early cut in); an explicit context window with a trim rule.

**Pros**:
- Fixes every reported problem with measured effect and no latency cost on the main path.
- No new dependency, no new process, no new model download.
- Every rule is a pure function, testable without a pipeline.

**Cons**:
- The 4B caps recast quality at 6 or 7 of 10.
- The open word rule is a heuristic and misses fragments that end on a noun.

### Option 2: A bigger chat model (Qwen 3.5 9B q4)

Same design, with `qwen3.5:9b-q4_K_M` in place of the 4B, hoping for better following and recasts.

**Pros**:
- More capacity for instructions and context.

**Cons**:
- First text median 1.00 s, max 1.47 s, against 0.28 to 0.45 s for the 4B: it alone spends most of the 1.5 s budget.
- Its runner used 5.31 GB, against about 1.2 GB: with Parakeet and the bot, too close to the 9 GB ceiling.
- On your 4 sessions it was not clearly better: it also guessed misheard words wrong ("Martin and people", "Gavin and Stomp").

### Option 3: Let the chat model judge turn completion (Pipecat's markers)

Pipecat 1.17's `FilterIncompleteUserTurnStrategies`: the model starts each reply with a marker (complete, cut off, needs time) and the bot stays silent on an incomplete turn.

**Pros**:
- Reads meaning, so it can catch fragments that end on a noun.
- Ready in the framework.

**Cons**:
- On the 4B, 11 to 16 of 16 labeled turns right, varying between runs, with malformed output ("● ○ I need a second…", text after a cut off marker).
- A wrong "incomplete" on a finished turn leaves Sam silent for 5 to 10 s, the worst failure for a learner; it marked "Still I cannot understand what you say." as needs time.
- Its instructions add about 900 tokens to every call.

### Option 4: Kokoro (`af_heart`) as the voice

You first picked Kokoro `af_heart` at 0.85x by ear, because the voices you heard first were British.

**Pros**:
- A clear American voice with a native speed setting, already the fallback.

**Cons**:
- Its first chunk took 1.02 s (median) and up to 1.85 s while the chat model generates, at 0.85x on the CPU, so a typical turn goes from about 0.9 s to about 1.8 s, over the 1.5 s target. CoreML was slower (4.34 s median).

## Rationale

The problems came from what the model was asked to do and what it was given, not from what it could do. The old prompt asked for up to three sentences and a question every turn, and the model obeyed: 21 to 31 words median with two or three questions, sometimes over 60 words (once 203). The new prompt, measured on your own 26 turns, gives 16 words median and 26 at most, with the same first text time under the same load (0.43 to 0.45 s against 0.45 to 0.47 s at load average about 4; 0.28 s on a quieter Mac). A bigger model would have cost the budget and the memory ceiling for no clear gain (Option 2), so the 4B stays and the work goes into its input and settings.

For the voice, machine intelligibility did not separate the voices: every Phonon and Kokoro voice came back through Parakeet with 3 to 6 percent word error, all of it number formatting ("200" against "two hundred"). The difference was accent and pace, which only your ear could judge: you named accent as the problem, picked an American voice, and the slowing showed no cost (the stretch takes 3 to 9 ms a line, the slowed audio still transcribes at 3.4 percent). A Phonon voice keeps the streaming path spec 0001 measured, so Kokoro's extra second (Option 4) is not needed once an American Phonon voice exists. A peer session's samples marked Freya, Spencer, and other Phonon voices as British (Parakeet wrote "favourite"); Hadley is American and the slowest of the American voices (164 words per minute, about 140 at 0.85x), and you chose it.

For fragments, the deterministic rules win because their failure is mild: a wrong open ending costs 2.5 s of patience, while a wrong marker from the model costs 5 to 10 s of silence (Option 3). The early cut in merge targets exactly the 5 turns in your log where you kept talking about 1 to 1.5 s into Sam's reply. For recasts, three prompt versions and two temperatures were measured on spec 0001's 10 seeded mistakes: a recast first rule with five examples at temperature 0.3 reached 7, 6, 7 of 10, up from 3, 3, 4. A hidden `Fix:` line was right 9 of 10 times but did not raise the spoken recasts (6, 6, 7), so it is left for feature 8, where a list of corrections is the product.

The design leaves room for memory without building it: the instructions come from a function that already takes a learner summary and a scenario, the history is one context per session shaped by pure rules, and the two aggregator events that write `heard` and `Tutor said` are the same events features 3 and 9 will store.

### Evidence: voice (2026-12-07, M4, private Ollama 0.40.13)

Six tutor lines per voice, synthesized, then transcribed by Parakeet (`scripts` kept in the session notes, not the repo).

| Voice | Words per minute | Round trip word error |
|---|---|---|
| Phonon Freya (spec 0001) | 165 | 3.8 % |
| Phonon Hadley | 164 | 3.8 % |
| Phonon Spencer, Trevor, Hugh | 159, 161, 164 | 3.8 % |
| Phonon Harper, Zoey, Micah, Easton | 176, 175, 176, 185 | 3.8 % |
| Kokoro af_heart, at 0.9x | 191, 178 | 5.2 % |
| Kokoro am_michael, am_adam | 172, 200 | 6.2 %, 5.2 % |

All errors were "200" against "two hundred" (Phonon) and "Right" heard as "Write" (Kokoro). Slowed to 0.85x with the numpy WSOLA: same 3.4 % on the whole listening file; stretch 3 to 9 ms per line.

| Phonon, 6 word first chunks | First byte | Whole chunk (median, max) |
|---|---|---|
| alone | 0.009 s | 0.063 s, 0.145 s |
| while the chat model generates | 0.009 s | 0.068 s, 0.093 s |

| Kokoro af_heart at 0.85x, first chunk | Median | Max |
|---|---|---|
| CPU, alone | 0.66 s | 1.01 s |
| CPU, while the chat model generates | 1.02 s | 1.85 s |
| CoreML, while the chat model generates | 4.34 s | 6.98 s |

Your listening test: first Kokoro af_heart 0.85x over Freya 0.85x, Hadley 0.85x, Spencer 0.85x, and am_michael, naming accent as the problem; then Hadley among the American Phonon voices.

### Evidence: replies (your 4 sessions of 2026-12-03 replayed turn by turn, 26 spoken replies)

| Prompt, temperature | First text median, max | Words median, max |
|---|---|---|
| spec 0001 prompt, 1.0 | 0.29 to 0.47 s, up to 1.03 s | 21 to 31, up to 203 |
| new prompt without recast first rule, 1.0 | 0.43 to 0.45 s (load 4) | 15 to 16, up to 27 |
| new prompt as specified, 0.3 | 0.28 s, 0.31 s (load 3.1) | 16, 26 |
| new prompt, 9B, 1.0 | 1.00 s, 1.47 s | 16.5, 36 |

A first persona wording in the third person ("Sam is an American…") made the 4B mix Sam's life with yours ("Is it far from where my bakery is?"); the second person wording with "the learner has a different life" fixed it in the replay.

The 9B runner used 5.31 GB (RSS) against about 1.2 GB for the 4B. The server context of 8192 tokens moved the 4B's KV cache from 128 to 256 MB.

### Evidence: recasts (spec 0001's 10 seeded mistakes, 3 runs each, 4B)

| Prompt, temperature | Natural recasts per run | Meta talk |
|---|---|---|
| spec 0001 prompt, 1.0 | 3, 3, 4 | 0 |
| new prompt, recast inside the reply, 1.0 | 4, 4, 4 | 0 |
| recast first rule with examples, 1.0 | 5, 6, 4 | 0 |
| recast first rule with examples, 0.3 (chosen) | 7, 6, 7 | 0 |
| same plus a hidden `Fix:` line, 1.0 | 1, 7, 6 | 1 |
| same plus a hidden `Fix:` line, 0.3 | 6, 6, 7 | 0 |

A recast counts when the reply contains the correct form ("went", "doesn't like", "taller"…) and none of "correct", "corrected", "recast", "grammar", "you should say", "the right way", "note:".

### Evidence: turn completion (16 labeled turns, 8 fragments and 8 finished, 4B)

| Judge | Right | Notes |
|---|---|---|
| Pipecat markers, run 1 to 3 | 14, 16, 11 of 16 | malformed marker output; "I cannot understand" judged "needs time" |
| `ends_open()` word rule | 15 of 16, every run | misses "about how a security" |

## Update 2026-12-08: early release and verbatim repeat

A peer spike tested Gemini Live against this spec (`docs/spikes/gemini-live.md` on the `spike/gemini-live` branch; the engineer kept the tutor local, finding Hadley at 0.85x clearer than Gemini's voice). It brought two lessons back:

- **The held turn tail.** Gemini did not cut in during pauses of 1.5 s and 2.0 s in the middle of a sentence, yet it answered about 1.1 s after a sentence really ended. Here, a finished sentence that Smart Turn judges unfinished waits 3.1 to 3.9 s. The 9 held turns in the 2026-12-03 log, read with `ends_closed()`:

| Heard text (held by Smart Turn) | Really finished | `ends_closed()` |
|---|---|---|
| "Oh I'm good." | yes | release |
| "I should run the end. Full stack." | yes | release |
| "It's okay. I'm looking for Some new jobs" | no | keep |
| "I work in with uh software. development so" | no | keep |
| "…Waiting for the answer." | yes | release |
| "…So I don't know." | yes | release |
| "No, I don't try it just yet." | yes | release |
| "…about um Uh checking." | yes | release |
| "That's good. I been watching some digits." | yes | release |

  The rule was right on 9 of 9. It was read on whole turns, not on the segment Smart Turn saw at each pause, so a full stop on a segment cut by a word search remains unmeasured. The engineer chose a 1.0 s release, since the 3 s merge (AC-9) repairs a wrong release when you go on, and the log label lets you count those cases.
- **Repeat requests.** For "Sorry, can you repeat that more slowly?", the 4B with this prompt retold the learner's own news and asked a new question. Gemini restated the question in 1 of 4 runs. Asking again is a request for the same words, slower, so the bot now replays the last reply verbatim at 0.75x without calling the model. The engineer chose that over a model call with an extra instruction (which could fail the same way) and over leaving it to the prompt.
