# Spike: Gemini Live as the tutor's conversation loop

**Date**: 2026-12-08 · **Branch**: `spike/gemini-live` (throwaway, never merged) · **Owner**: `/architect` · **Status**: closed, decision below

Question: should the tutor move its conversation loop to Google's Gemini Live API, keep the local stack, or go hybrid (local by default, Gemini Live as the deferred "Optional cloud model" in `docs/scope/scope.md`)?

## What was run

- `scripts/spikes/gemini_live/`: a standalone probe on `google-genai` 3.8.0, not Pipecat (see "Pipecat fit" for why). Nothing in `bot/` changed; the product stays local only.
- The model: **`gemini-4-live`** ("Gemini 4 Live", stable, page updated December 2026). It replaces `gemini-3.8-live`, which the models page now calls "Previous-generation Live API model" ([models](https://aistudio.google.com/docs/models), [Gemini 4 Live](https://aistudio.google.com/docs/models/gemini-4-live)). The name "Gemini Live 4" as given is close but not the model code.
- Free tier key (no billing), so every run cost USD 0. Because the free tier may train on what it hears, the learner was **synthetic**: Kokoro `am_michael`, the same voice the latency probe uses, saying 10 scripted turns with 6 seeded mistakes, details that come back later, a repeat request, a memory question, a barge in, and two sentences with a pause in the middle (1.5 s and 2.0 s). No personal data was sent.
- Each turn is streamed in 20 ms chunks at real time pace, with silence between turns, like a live mic. Server VAD is left at its default. Prompt: feature 5's `persona_v4`, plus one line asking for a slow, clear voice (run 3 used a stronger line asking for 130 words a minute).
- 4 runs, 42 measured replies, Mac load average 3.0 to 3.7. Voice `Kore`, language `en-US`.
- Baseline: the same 10 turns as text through the local Qwen 3.5 4B with the same prompt (`local_replay.py`, private Ollama, as the bot calls it). Local latency and voice numbers come from spec 0001 and the feature 5 voice spike.
- Raw results (synthetic text only) are in `scripts/spikes/gemini_live/data/`. The reply audio for listening is outside the repo, in the session notes folder `gemini-live-spike/run*/reply*.wav`.

## Results

### 1. Reply latency

| | median | worst | how measured |
|---|---|---|---|
| Local (spec 0001, finished turns) | 0.87 s | 1.19 s finished, 3.1 to 3.9 s held | start of silence to first audio playing |
| Gemini 4 Live, 42 replies | **1.12 s** | **1.39 s** (p95 1.31 s) | last learner chunk sent to first reply audio received |

- Per run medians: 1.08, 1.11, 1.09, 1.21 s. Best 0.99 s.
- Where the time goes: the server's `ACTIVITY_END` arrives about 1.1 s after the learner stops, and the first audio arrives in the same millisecond (run 4 timeline). So almost all of it is Gemini's end of turn wait. The docs give its default silence as about 800 ms and let you lower it with `silence_duration_ms` ([capabilities](https://aistudio.google.com/docs/live-api/capabilities)). A shorter wait would answer sooner but risks cutting off a learner who pauses.
- Gemini has **no held turn tail**. The two sentences with a pause in the middle were not cut (no reply during 1.5 s or 2.0 s of silence). Both were answered 1.10 to 1.11 s after the end, where Smart Turn can take 3.1 to 3.9 s when it judges a sentence unfinished.
- Not included on either side: WebRTC playout. Gemini numbers include the internet round trip from this Mac.

### 2. Voice clarity for a learner

| | words per minute | Parakeet round trip WER |
|---|---|---|
| Phonon `Hadley` (feature 5's choice, 0.85x) | about 139 (164 at 1.0x in the voice spike, times 0.85) | 0.038 at 1.0x (voice spike, 6 lines) |
| Gemini `Kore`, slow and clear prompt (runs 1, 2, 4) | **median 191 to 198** | 0.023 to 0.029 |
| Gemini `Kore`, "about 130 words per minute" prompt (run 3) | **median 187** | 0.025 |

- A machine understands Gemini's voice as well as Phonon's or better. Its only misses were the city name (Curitiba heard as "Guditiba" or "Kuritiba").
- It speaks **about 35% faster** than the pace the engineer picked, and asking for 130 wpm in the prompt barely moved it (198 to 187). Native audio has no speed setting in the config. Slowing it in the window (time stretch at playback) would be extra work and was not tried.
- Gemini 4 Live has "over 2,000 preset voices", and you can set the language to `en-US` ([capabilities](https://aistudio.google.com/docs/live-api/capabilities)). Only `Kore` was tried.
- **Not measured**: how clear it sounds to the engineer. Listen to `gemini-live-spike/run4-Kore/reply03.wav` and `reply08.wav` next to `listening-test/C-phonon-Hadley-x0.85.wav`. This is the one point a script cannot settle.

### 3. Reply quality and following the conversation

Same 10 turns, same prompt; Gemini runs 4 times, Qwen once.

| check | local Qwen 3.5 4B | Gemini 4 Live |
|---|---|---|
| Seeded mistakes recast (6) | 5 of 6: it missed "worry" to "worried" | 6 of 6 in every run |
| Memory: "my sister's name and where is her restaurant?" | right (Carla, Curitiba) | right in 4 of 4 |
| Advice that follows turn 4 (money) | relevant | relevant in 4 of 4 |
| "Can you repeat that more slowly?" | retold the learner's own news and asked a new question | 1 of 4 runs asked the last question again in simpler words; the others restated or commented |
| Off topic or odd questions | 2 of 10 ("How often do people there eat dinner out?", "What kind of food does your sister eat for lunch?") | none seen |

Example, turn 2, "My sister Carla have a small restaurant in Curitiba.":
- Qwen: "Your sister Carla has a small restaurant in Curitiba? That is wonderful! How often do people there eat dinner out?"
- Gemini: "Your sister Carla has a small restaurant in Curitiba? What kind of food does she serve there?"

Reading:
- With `persona_v4`, the local replies are already less generic than before feature 5. On this script Gemini is a little better: shorter, more on topic, and every recast landed.
- One scripted conversation of 10 turns cannot prove it is less generic over a real session. Both kept a 10 turn conversation without trouble.
- Gemini hears the audio itself, so it recasts what was said even when its own input transcript "fixes" the mistake. In runs 2 and 3 the transcript read "I made a presentation" for "I make", and the tutor still said "you made" or "you gave".
- So Gemini's transcript is not a reliable record of the learner's mistakes. Parakeet keeps them verbatim (spec 0001), which matters for features 3 and 9 (memory, progress).
- 1 reply in 40 came in two pieces. In run 1, turn 3, part of the reply arrived only after the next learner turn. Pipecat's service notes that thinking models from 3.8 on "reason in the background", so `turn_complete` alone may not end a reply. Gemini 4 Live reported 32 to 242 thinking tokens per turn.

### 4. Turn taking and barge in

- **Barge in**: speaking over the tutor gave `interrupted` 0.45 to 0.55 s after the learner started (4 runs). Reply audio stopped arriving within 0.22 to 0.54 s. Gemini then answered the new question ("You mean presentation? It is easy to say.").
  - The docs say the ongoing generation "is canceled and discarded" ([capabilities](https://aistudio.google.com/docs/live-api/capabilities)).
  - The client must flush its playback buffer on `interrupted`. Reply audio arrives faster than real time: by the end of a reply it is 1.1 to 1.3 s ahead of playback (run 4), so that much can sit in the buffer.
- Local barge in is Pipecat's default on Silero VAD with `start_secs` 0.2, so about 0.2 s plus processing by design. It was not measured in this spike.
- **Pauses**: no cut in at 1.5 s or 2.0 s of silence in the middle of a sentence (see 1).
- **Echo**: both stacks rely on the window's echo cancellation. Gemini's server VAD would treat the tutor's own echo as the learner, the same risk spec 0001's echo test covers.
- Gemini 4 Live keeps "proactive audio" "permanently enabled" ([capabilities](https://aistudio.google.com/docs/live-api/capabilities)): the model may choose not to answer. That never happened in 42 turns.

### 5. Cost per hour of practice

Doc facts ([pricing](https://aistudio.google.com/docs/pricing), [best practices](https://aistudio.google.com/docs/live-api/best-practices), [rate limits](https://aistudio.google.com/docs/rate-limits)):
- Free tier: input and output "Free of charge".
- Paid tier, per 1M tokens: input text USD 0.75, input audio USD 3.00; output text USD 4.50, output audio USD 12.00. Output includes thinking tokens.
- "The API charges you per turn for all tokens present in the session context window." Past tokens "are re-processed and accounted for in each new turn".
- Transcription is billed "at the text token output rate".
- Audio "accumulate[s] at approximately 25 tokens per second".
- Free tier limit for `gemini-4-live`: 65,000 tokens per minute. Tier 1: 250,000.

Measured (`usage_metadata`, run 4):
- The prompt's audio tokens grow by **about 22 per second of session**, silence included: 128 after turn 0, 2,696 after 2.3 minutes. The system prompt is 663 text tokens. Each reply is about 90 to 170 audio tokens plus 40 to 140 thinking tokens.
- So every turn bills the whole history again, and the cost of a session grows with the square of its length.

Modeled from those numbers, one hour of practice on the paid tier:

| setup | a turn every 12 s | a turn every 20 s |
|---|---|---|
| No compression (not possible past 15 min, see below) | about USD 38 | about USD 22 |
| A new 15 minute session each time (history lost) | about USD 10 | about USD 6 |
| Sliding window: trigger 25k tokens, keep 8k (the docs' example) | about USD 13 | about USD 8 |
| Sliding window: trigger 16k, keep 4k | about USD 9 | about USD 5 |
| Local stack | USD 0 | USD 0 |

- Not verified against a real invoice: that needs the paid tier, which costs money (`Needs your OK`).
- Sending audio only while the learner speaks would cut the input tokens, since streamed silence counts. That means manual activity mode: the local VAD decides the turns and sends `activityStart` and `activityEnd`.
- Two limits rule out the free tier for real practice:
  - The 65k tokens per minute limit is reached after about 10 to 16 minutes of one session (arithmetic, not observed; the runs were 2 minutes).
  - "audio-only sessions are limited to 15 minutes" without context window compression ([session management](https://aistudio.google.com/docs/live-api/session-management)).

### 6. Privacy and offline loss

- **Offline is gone** in Gemini mode: every word goes to Google. Today the bot and its Ollama listen only on `127.0.0.1` and the AGENTS.md rule says never call an outside service.
- **Free tier** ([terms](https://aistudio.google.com/docs/terms)):
  - "Google uses the content you submit to the Services" "to provide, improve, and develop Google products".
  - "human reviewers may read, annotate, and process your API input and output". The terms say the data is first disconnected from your account.
  - "Used to improve our products": Yes ([pricing](https://aistudio.google.com/docs/pricing)).
  - A learner's voice talking about their job and family would be training data.
- **Paid tier**:
  - "Google doesn't use your prompts" "or responses to improve our products".
  - It still "logs prompts and responses for a limited period of time" to detect abuse. No number of days is given.
  - Data "may be stored transiently or cached in any country".
- Brazil is an available region ([regions](https://aistudio.google.com/docs/available-regions)).
- A cloud mode adds an API key to store (macOS Keychain, not `config.toml`), a network failure path that `/health` must report as a value, and a monthly bill.

### Pipecat fit

`GeminiLiveLLMService` (Pipecat 1.17) would replace Parakeet, Qwen, and Phonon with one processor: `transport.input() -> user_agg -> gemini -> transport.output() -> assistant_agg`. It fits the pipeline's shape, but:
- It "Does NOT emit `UserStartedSpeakingFrame` / `UserStoppedSpeakingFrame`", so `TurnTimer`, `EchoWatch`'s VAD logic and Smart Turn stop working. The latency log would need a new observer.
- Its default model is `models/gemini-3.8-live`, and it sees `gemini-4-live` as "not Gemini 3", so it applies the Gemini 2.5 workarounds when it seeds the context (`_is_gemini_3`, llm.py lines 477, 1191, 2078 to 2107). Untested; a patch or a newer Pipecat may be needed.
- The SDK's default API version gave **HTTP 404** for the Live socket. Only `v1beta` and `v1alpha` connected (tested), so the service needs `http_options` with `api_version="v1beta"`.
- It needs the `pipecat-ai[google]` extra (`google-genai>=3.2,<4`).
- With server VAD, Pipecat's turn frames come only from Gemini's `interrupted` event. The locally driven mode (Silero sends `activityStart` and `activityEnd`) would keep `TurnTimer` and cut silence tokens, at the cost of Gemini's own pause handling.

## Recommendation

**Stay local as the product, and treat Gemini Live as a hybrid, opt-in cloud mode only if the engineer's listening check prefers it. Do not pivot.**

Why not pivot:
- Gemini is not faster (median 1.12 s against 0.87 s).
- Its voice runs about 35% faster than the pace picked for a learner, and the prompt cannot slow it.
- Its reply quality is only a little better than `persona_v4` on Qwen.
- A pivot gives up the offline and private promise.
- Real practice needs the paid tier, at about USD 5 to 13 an hour (modeled, unverified).

What Gemini does clearly better:
- No held turn tail: it answers 1.1 s after a sentence that had a pause in it.
- A natural voice that a machine understands well.
- Replies that are a little more on topic.

If the engineer, after listening, still finds Gemini easier to understand than Phonon `Hadley` at 0.85x, the hybrid is worth designing. Its spec must settle:
- the paid tier and a spend cap;
- context compression;
- manual activity mode or server VAD;
- the Pipecat 4.x gating;
- the key in the Keychain;
- the AGENTS.md "Local only" rule, which then needs an explicit exception.

**Next workflow step**: the engineer's listening check (about 5 minutes, the files above). If Gemini wins it, run `/architect` for a hybrid spec under the existing "Optional cloud model" scope item. A `/scope` replan is not needed, because local stays the default and the offline promise holds. If Phonon wins, close this spike and take the two lessons into feature 5 (spec 0002): pause tolerance without a held turn tail, and the "repeat your last question in simpler words" behavior.

## Decision

2026-12-08, the engineer: after the listening check (Gemini `Kore` replies against Phonon `Hadley` at 0.85x), **Phonon is clearer**. So:
- **Stay local.** No pivot and no hybrid now. The offline promise and the AGENTS.md "Local only" rule stand.
- The scope item "Optional cloud model" stays deferred. This spike is its evidence if it comes back: Gemini Live only as an opt-in paid mode, with compression, and with the Pipecat 4.x gating fixed.
- Two lessons go to feature 5 (spec 0002), whose session owns that spec:
  - Pause tolerance without a held turn tail: Gemini did not cut in during 1.5 s and 2.0 s pauses, and still answered 1.1 s after the end.
  - "Repeat that more slowly" should ask the last question again in fewer, simpler words.

## Not tested

- Real voice, real mic, real echo: all audio was synthetic Kokoro played as a perfect mic.
- Paid tier billing (an invoice to confirm the model above); sessions longer than 3 minutes; the 15 minute limit; the 65k tokens per minute limit; context compression; session resumption.
- `GeminiLiveLLMService` inside the bot; other voices than `Kore`; `gemini-3.8-live`; a shorter `silence_duration_ms`.
- Local barge in latency (by design about 0.2 s, not measured here).

## Needs your OK

- ~~A listening check~~: done 2026-12-08, Phonon is clearer (see Decision).
- Any paid tier test (it spends money).
- The key file `~/.config/english-skills/gemini-spike.env` is mode 644. Run `chmod 600` on it, or delete it when the spike closes.
