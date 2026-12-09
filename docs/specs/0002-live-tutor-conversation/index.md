# 0002. A tutor you can understand who follows what you said

**Date**: 2026-12-07 (update 2026-12-08, from the Gemini Live spike: a held turn whose words end in a full stop is released after 1.0 s; a repeat request replays Sam's last reply word for word at 0.75x)
**Status**: Superseded by [0004](../0004-gemini-live-engine/index.md) (2026-12-08: the conversation moved to Gemini Live; feature 5's Gemini design is [0005](../0005-live-tutor-conversation-gemini/index.md), which carries over `persona_v4`, recasts, and asking the last question again in simpler words)

## Summary

After using the app, you found Sam hard to understand, the replies generic, and the tutor answering half sentences. This spec fixes the conversation on the stack spec 0001 already runs, without a bigger model: Sam speaks with an American Phonon voice (Hadley) slowed to 0.85x, follows a new prompt that keeps replies short, specific, and starting with your sentence said back correctly, and the bot stops answering fragments (it waits when your words end open, and joins your words when you cut in right after Sam starts). It also stops making you wait 3 s when your sentence was clearly finished, and when you ask Sam to repeat, Sam says the same words again, slower. Every behavior below names where it comes from and the measurement behind it; nothing is kept between sessions yet, but the prompt and history are built so features 3, 7, 8, and 9 can plug in later.

## Requirements

**User stories**:
- As the learner, I want to understand every word Sam says, so the conversation does not stop on "can you repeat?".
- As the learner, I want Sam to answer what I actually said, with one specific question, so it feels like talking to a person and not a questionnaire.
- As the learner, I want my mistakes to come back corrected inside Sam's reply, without a grammar lesson.
- As the learner, I want Sam to wait when I stop mid sentence, and not answer half of what I meant.

**Acceptance criteria**:
- **AC-1 (voice)**: With the default config, Sam speaks with Phonon voice `Hadley`, slowed to 0.85x with its pitch kept (about 140 words per minute, against 164 unslowed and 165 for Freya). `TTS_SPEED` changes the rate (0.7 to 1.0; outside that the bot exits at start naming the range) for both engines: Phonon through the bot's time stretch, Kokoro through its own speed setting.
- **AC-2 (budget kept)**: Over the finished turns of a 10 turn session on a quiet Mac, the spec 0001 latency budget still holds (median at most 1.5 s, worst at most 2.0 s), and bot plus private Ollama memory stays under 9 GB (spec 0001 AC-7).
- **AC-3 (reply shape)**: Replies are one or two short sentences with at most one new question; a recast said as a question ("You went to the beach?") does not count. A question is a sentence ending in `?`. In the chat check (`scripts/probe/chat_check`), the median reply is at most 20 words, none is over 40, and none has more than two sentences ending in `?`; in a 10 turn voice session, no reply is over 40 words.
- **AC-4 (follows you)**: In a 10 turn voice session, at least 8 of 10 replies repeat a content word from your previous turn (a word of 4 letters or more, not in `STOP_WORDS`, compared lowercase; the chat check applies the same rule to its synthetic sessions and reports the share). When you ask Sam something, Sam answers it before asking anything.
- **AC-5 (recasts)**: Chat check: in each of 3 runs over spec 0001's 10 seeded mistakes, at least 6 replies carry the correct form, and no reply says "correct", "mistake", "grammar", or "recast". Voice session: of the turns where you made a mistake, at least one in three comes back recast (feature 5's done when).
- **AC-6 (misheard words)**: When a heard word does not fit (a name or rare word turned into a similar sounding one), Sam either guesses from the conversation or asks about that one word in a short question; Sam never recasts it as your mistake.
- **AC-7 (repeat)**: When your turn is a repeat request (`is_repeat_request()`: "can you repeat?", "say that again", "I don't understand", "pardon?", at most 10 words), Sam says "Sure." and then the last reply word for word at 0.75x, without calling the chat model, so it starts at once. With no earlier reply to repeat (or one you cut before any text), the turn goes to the chat model as usual, whose prompt still says to restate the last question in fewer words. AC-6 stays a manual check.
- **AC-8 (open ending)**: When a turn's last words end open ("I'm looking for", "The", "because"), the bot waits as for a held turn (up to `SMART_TURN_STOP_SECS` of silence) instead of answering at once. If you go on, Sam answers the whole sentence once; if you stay quiet, Sam answers after the wait. The log line reads `Turn timing (held, open ending):`.
- **AC-9 (early cut in)**: When you start speaking within 3 s of Sam starting a reply, Sam stops (barge in, as today), Sam's cut reply is removed from the history, and your two turns reach the chat model as one user message. The bot logs `Merged a continuation: "<joined text>"`.
- **AC-10 (history)**: The whole session stays in the chat model's context. The private Ollama runs with an 8192 token context; past 6000 estimated tokens the oldest exchanges are dropped first, and the instructions never. A 30 minute session never fails on context length.
- **AC-11 (held cue signal)**: When a turn is held (Smart Turn judged it unfinished, or AC-8's open ending), the bot sends the window the app message `{"type": "turn_held", "reason": "smart_turn" | "open_ending"}` at the moment the wait starts, and `{"type": "turn_resumed"}` at the first VAD start inside that hold (you go on), so feature 4 can show a "still listening" cue. A held turn that ends on the wait sends no extra message: the client's `UserStoppedSpeaking` ends it. This spec adds no window UI.
- **AC-13 (early release)**: When Smart Turn judges a turn unfinished but its last transcript ends in `.`, `?` or `!` and does not end open (`ends_closed()`), the bot ends the turn after `HELD_RELEASE_SECS` (1.0 s) of silence instead of `SMART_TURN_STOP_SECS` (2.5 s). The log line reads `Turn timing (held, released):`. If you were only looking for a word and go on as Sam starts, AC-9 joins your words.
- **AC-12 (log)**: Each reply writes one line `Tutor said: "<text>"`, with ` (interrupted)` before the colon when you cut in, so a session can be read back as a dialogue. A reply cut before any text writes no line.

## Decision

**Chosen option**: Fix in place on the spec 0001 stack (Option 1 in [rationale.md](rationale.md)): a new prompt, an American Phonon voice slowed in the bot, and two small turn rules, with the same Qwen 3.5 4B.

The tutor's behavior comes from five named sources: the instructions (`tutor_instructions()` in `bot/src/tutor_bot/tutor.py`), the chat call settings, the voice and its speed, the turn rules (open ending and early cut in), and the history rules. Each is a constant or a pure function you can test without a pipeline.

**Implementation skills**: `init` (`pipecat-ai/skills`, `.claude/skills/init/`) · `ollama` (`balloob/llm-skills`, `.claude/skills/ollama/`) · `uv` (`astral-sh/agent-plugins`, `.claude/skills/uv/`)

## Feature design

**Where each tutor behavior comes from**

| Behavior | Source | Value |
|---|---|---|
| Persona and rules | `tutor_instructions(learner=None, scenario=None)` in `tutor.py`, returning `TUTOR_PROMPT` (below) plus optional sections | Sam: American, Chicago, small bakery, likes cooking, old movies, weekend hikes; speaks plainly; follows your last words; recasts first; handles misheard words and repeat requests |
| Reply length | the prompt ("one or two short sentences, at most 25 words") plus a hard cap `max_tokens=80` on the chat call | measured median 16 words, max 26 (replay of your 4 sessions); the cap only stops runaways (the old prompt once wrote 203 words); a reply cut by the cap is spoken as it is, accepted since it only happens on a runaway |
| Randomness | `temperature=0.3` on the chat call (Qwen's own default is 1.0) | recasts 7, 6, 7 of 10 at 0.3 against 5, 6, 4 at 1.0 |
| Model | unchanged: `qwen3.5:4b-q4_K_M`, `reasoning_effort: "none"` | the 9B was measured and fails the budget (rationale) |
| How it uses earlier turns | the session's whole `LLMContext`, shaped before each chat call by `shape_history()` | 8192 token server context; trim past 6000 estimated tokens (characters / 4), oldest exchange first, the opener pair never; the instructions (about 700 tokens) sit outside `context.messages` |
| Fragments | `ends_open(text)` (open ending wait) and `merge_continuation()` (early cut in) | open word list below; cut in window `EARLY_CUT_IN_SECS = 3.0` |
| Finished sentence held by Smart Turn | `ends_closed(text)` (early release) | `HELD_RELEASE_SECS = 1.0`; on the 9 held turns of your 2026-12-03 log, 7 finished ones end in `.`/`?`/`!` and would be released, the 2 cut ones have no full stop and keep the 2.5 s wait |
| Repeat requests | `is_repeat_request(text)` and the `ContextShaper` replay | "Sure." plus the last reply, verbatim, at `REPEAT_SPEED = 0.75`; no chat call |
| Misheard words | the prompt's speech recognition section | guess from context, else ask about that one word |
| Voice | `TTS_ENGINE=phonon`, `TTS_MODEL=phonon:latest`, `TTS_VOICE=Hadley`, `TTS_SPEED=0.85` | Kokoro (`af_heart`) stays the fallback and honors `TTS_SPEED` too |
| Opening line | unchanged: the user message "Greet me in one short sentence and ask how my day is going." added at client ready | feature 7 replaces it per scenario |

**`TUTOR_PROMPT`** (constant in `tutor.py`; text exactly as below):

```text
You are Sam, a warm and curious English conversation partner. You talk out loud with one learner: a Brazilian adult who speaks English at an intermediate level and wants to get fluent by talking.

About you: you are an American who lives in Chicago and works in a small bakery. You like cooking, old movies, and weekend hikes. The learner has a different life: never mix their job, plans, or places with yours.

How you talk:
- Your words are spoken aloud by a voice. Use plain, everyday words and short sentences. No idioms, no slang, no lists, no markdown, no emojis.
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

Speech recognition:
- The learner's words come from speech recognition, so some words may be wrong: a name or a rare word can turn into a similar sounding word. If a word does not fit, guess the meaning from the conversation. If you cannot guess, ask about that one word, for example "Sorry, did you say a new laptop?"
- Never correct a word that may be a recognition error.
- If the learner asks you to repeat, or says they did not understand, say your last question again in fewer and simpler words. Example: "Sure. What job do you want?"
```

The measured version asked "did you say marketing people?" as its example; the build uses "a new laptop?" so the example no longer matches a case from your own log (the chat check then measures the rule, not a memorized answer). `tutor_instructions()` appends, when given, a `What you know about the learner:` section (`learner`) and a `Today's practice:` section (`scenario`); Release 1 passes neither, so the text sent is exactly `TUTOR_PROMPT`.

**Open ending rule** (`ends_open(text: str) -> bool`, pure, in `tutor.py`): lowercase the text, keep letters and apostrophes, split on spaces; true when the last word is in `OPEN_WORDS` = `a an the for to of with about and but or because my your is are was were if when`. Empty text is false. Measured on 16 labeled turns: 15 right (it misses a sentence that stops on a noun, "about how a security"); the measured list also held `so in on at i we how that this`, dropped so "I think so" or "that's what I'm into" do not wait, and none of them decided a labeled case. The rule only matters where Smart Turn judged the turn complete; making those turns wait up to 2.5 s is deliberate.

**Open ending wait** (`OpenEndingTurnStopStrategy` in `pipeline.py`): a subclass of Pipecat's `TurnAnalyzerUserTurnStopStrategy`, built with the same `LocalSmartTurnAnalyzerV3` and wait as today (`user_turn_strategies()` returns it in place of the plain strategy). It takes a `notify` callback (the session's `notify`, as `EchoWatch` does) and keeps three private fields: `_complete` (the last prediction), `_holding` (an open ending timer runs), `_held_once` (this turn was already held by the rule). Hooks, all verified in Pipecat 1.17's `turn_analyzer_user_turn_stop_strategy.py`:
- `_handle_prediction_result(result)`: call the parent, then store `result.is_complete` in `_complete`. When it is `False`, send `turn_held` with reason `smart_turn` (once per VAD stop, since one prediction comes per VAD stop). A `None` result leaves `_complete` as it was.
- `report_user_turn_stopped()`: the single place the turn end passes. If `_complete` is true, `_held_once` is false, and `ends_open()` is true for the strategy's last transcript text (`self._text`), it does not call the parent: it sets `_holding` and `_held_once`, sends `turn_held` with reason `open_ending`, and starts a task that sleeps `smart_turn_stop_secs` minus the time since the VAD stop, then calls the parent's `report_user_turn_stopped()`. Otherwise it calls the parent at once (this covers the turn ended by Smart Turn's own silence wait, which is never held again).
- `_handle_vad_user_started_speaking(frame)`: if `_holding`, cancel the task and clear `_holding` (the turn goes on as one), then call the parent.
- `decision_scheduled`: true while `_holding`, so the user aggregator's 5 s stop timeout does not end the turn under the timer.
- `_reset()`: cancel any task and clear the three fields, then call the parent.

**Early release rule** (`ends_closed(text: str) -> bool`, pure, in `tutor.py`): true when the stripped text ends in `.`, `?` or `!` and `ends_open(text)` is false. Parakeet punctuates each segment, and in your log the held turns that were really cut ("I'm looking for Some new jobs", "software. development so") had no final stop.

**Early release in the strategy** (same `OpenEndingTurnStopStrategy`, which now holds both transcript rules): when `_complete` is `False` (Smart Turn holds) and the turn's last transcript satisfies `ends_closed()`, checked both when the prediction lands and when a transcript lands afterwards (Parakeet's text comes about 0.15 s after the VAD stop), it starts a release task that sleeps `HELD_RELEASE_SECS` minus the time since the VAD stop and then calls the parent's `report_user_turn_stopped()`. The same VAD start hook cancels it (you went on), `decision_scheduled` is true while it runs, and `_reset()` clears it. `turn_held` (`smart_turn`) is still sent when the hold starts, so the window cue shows for that second. Measured risk: whether Parakeet puts a full stop on a segment cut by a pause to find a word was never measured per segment; the AC-9 merge is the safety net, and `TurnTimer` labels these turns so you can count them.

The `turn_resumed` message (below) is sent by the same strategy from its VAD start hook when a hold of either reason is open. `TurnTimer` keeps its own Smart Turn held label as today and adds `open ending` when the turn's last heard segment satisfies `ends_open()` and Smart Turn did not hold it, or `released` when Smart Turn held it and the segment satisfies `ends_closed()`.

**Context layout** (Pipecat 1.17, verified): the instructions live in `OLLamaLLMService.Settings.system_instruction`, not in `context.messages`. `context.messages[0]` is the opener user message, `[1]` Sam's greeting, then your turns and Sam's replies. An interrupted reply is added to the context (with the text spoken so far) before `on_assistant_turn_stopped` fires, and a reply cut before any text adds no message.

**Early cut in rule** (`merge_continuation(messages, cut_index) -> messages`, pure, in `tutor.py`): `cut_index` is the index of the cut assistant message, or `None` when the cut reply added no message. Drop the message at `cut_index` when given; then join every run of consecutive user messages after index 1 into one (contents joined with a space). Indexes 0 and 1 (the opener pair) are never dropped or joined.

**Early cut in detection** (`pipeline.py`, inside the session, in the observer that writes `Tutor said`): it keeps `reply_started` (time of `LLMFullResponseStartFrame`, reset for each reply) and `bot_started` (time of the first `BotStartedSpeakingFrame` after it, else `None`). In `on_assistant_turn_stopped`, when `message.interrupted` is true and either `bot_started` is `None` (you cut in before any audio) or the cut came at most `EARLY_CUT_IN_SECS` (3.0) after `bot_started`, the session sets `merge_next = True` and `cut_index = len(context.messages) - 1` if `message.content` is not empty, else `None`. A cut in after 3 s keeps today's behavior (the partial reply stays, since you heard it). The flag clears when the `ContextShaper` applies it, when the next assistant reply starts (`on_assistant_turn_started`), and when a user turn ends with no text (noise or echo).

**History rule** (`shape_history(messages, budget_tokens=6000) -> messages`, pure, in `tutor.py`): estimated tokens = total characters of all message contents / 4. While over budget, drop the oldest exchange after the opener pair: the user message at index 2 and the assistant message after it, together, so an assistant message never comes first after the opener. Never drop the opener pair or the last user message. With the instructions (about 700 tokens) and `max_tokens` 80, 6000 leaves about 1400 tokens of headroom in 8192.

**Repeat rule** (`is_repeat_request(text: str) -> bool`, pure, in `tutor.py`): true when the text has at most 10 words and, lowercased, contains one of `REPEAT_PHRASES` = `repeat`, `say that again`, `say it again`, `again please`, `more slowly`, `slower`, `didn't understand`, `don't understand`, `did not understand`, `do not understand`, `can't understand`, `cannot understand`, `pardon`, `come again`, `what did you say`; or is exactly `sorry?`, `what?`, or `sorry, what?` (punctuation and case ignored). `last_reply(messages) -> str | None`, pure: the content of the last assistant message after the opener pair, or the greeting at index 1, or `None`.

**`ContextShaper`** (`pipeline.py`, thin `FrameProcessor` between the user aggregator and the chat service): on each `LLMContextFrame`, first checks the repeat rule: when the last user message satisfies `is_repeat_request()` and `last_reply()` is not `None`, it does not pass the frame to the chat service; it pushes a `RateOverrideFrame(REPEAT_SPEED)` (a bot owned control frame, defined in `speech.py`) and then `TTSSpeakFrame("Sure. " + reply, append_to_context=True)`, so the repeat is spoken and recorded as Sam's reply. Both voice services apply a `RateOverrideFrame` to the next utterance only (Phonon: the stretch rate; Kokoro: its `speed` setting for that call), then go back to `TTS_SPEED`. Otherwise it applies `merge_continuation` (when `merge_next` is set, then clears it) and then `shape_history`, through `context.set_messages()`, and passes the frame on. It reads the flag and `cut_index` from the session; it holds no other state.

**Phonon time stretch** (`stretch(pcm: np.ndarray, rate: float) -> np.ndarray`, pure, in a new `bot/src/tutor_bot/audio.py`): WSOLA (overlap and add of 40 ms Hann windowed frames at a 20 ms output hop, each frame aligned to the previous one by cross correlation within plus or minus 10 ms), on 16 bit mono 24 kHz PCM, returning `len / rate` samples, with a 5 ms linear fade in and fade out so chunk joins do not click. `PhononTTSService.run_tts` reads each chunk's whole streamed body when `rate < 1`, stretches it, then pushes the audio frames; at 1.0 it streams as today. Measured: a whole 6 word chunk arrives 0.063 to 0.068 s (median) after its first byte, at most 0.145 s, and the stretch takes 3 to 9 ms.

**Bot app messages** (sent with `worker.rtvi.send_server_message`, as `echo_suspected` is today):

| Message | When | Fields |
|---|---|---|
| `turn_held` | a hold starts: Smart Turn's prediction after a VAD stop says unfinished (`TurnMetricsData.is_complete` false), or the open ending wait starts | `reason`: `smart_turn` or `open_ending` |

| `turn_resumed` | the first downstream `VADUserStartedSpeakingFrame` after a `turn_held`, before the turn ends | none |

The hold ends when you speak again (`turn_resumed`) or when the turn ends (the client's `UserStoppedSpeaking`). The client's `UserStartedSpeaking` cannot mark a resume: Pipecat sends it once per user turn, and a held turn is still the same turn (checked in `rtvi/observer.py`, 1.17; raw VAD messages exist there but are off by default, and turning them on would send every pause to the window). One hold sends at most one `turn_resumed`; a new hold in the same turn sends `turn_held` again.

**Value sourcing**

| Action | Value | Source |
|---|---|---|
| Chat call | instructions | `tutor_instructions(None, None)` = `TUTOR_PROMPT`, set once as `system_instruction` at session start |
| Chat call | max tokens, temperature | constants `LLM_MAX_TOKENS = 80`, `LLM_TEMPERATURE = 0.3` in `tutor.py`, passed in `OLLamaLLMService.Settings` (`max_tokens`, `temperature`) |
| Chat call | history | the session's `LLMContext`, after `ContextShaper` |
| Chat call | context window of the server | `OLLAMA_CONTEXT_LENGTH=8192` added to `SERVER_ENV` in `ollama_server.py` (the OpenAI endpoint takes no `num_ctx`); measured: KV cache 256 MB against 128 MB at 4096 |
| Speak | voice | `TTS_VOICE`, default per engine in `TTS_DEFAULTS` (`Hadley` for Phonon, `af_heart` for Kokoro); `scripts/setup` writes it to `config.toml` |
| Speak | speed | `TTS_SPEED` (default 0.85, accepted 0.7 to 1.0, checked in `config.load()`); Phonon: `stretch(pcm, speed)`; Kokoro: `EarlyKokoroTTSService.Settings(speed=...)`. Not in `config.toml`: the default is right for both engines; set the env var to try another rate |
| Early release | the last transcript, the release wait | the strategy's last transcript text; `HELD_RELEASE_SECS = 1.0` in `tutor.py` (a constant: change it with the measurement) |
| Repeat | the words to say again, their speed | `last_reply(context.messages)`; `REPEAT_SPEED = 0.75` in `tutor.py` |
| Open ending wait | the last transcript, the wait | the strategy's last `TranscriptionFrame` text of the turn; `smart_turn_stop_secs` from config |
| Early cut in | reply start, cut in time | `BotStartedSpeakingFrame` time and the `on_assistant_turn_stopped` call time, both `time.monotonic()` |
| `Tutor said` line | reply text, interrupted | `AssistantTurnStoppedMessage.content` and `.interrupted` |
| `turn_resumed` | when | `OpenEndingTurnStopStrategy`: a hold is open when it sent `turn_held` (either reason) since the last VAD stop; its VAD start hook sends `turn_resumed` and closes the hold; `_reset()` at the turn end closes it silently |
| AC-4 rule | content words | `content_words(text)` in `tutor.py`: lowercase words of 4 letters or more not in `STOP_WORDS` (a constant: common function words and fillers such as `that this with have about what your just like yeah okay`); used by the chat check, and by hand when reading a voice session |
| `turn_held` | reason | `smart_turn` from `TurnMetricsData.is_complete` false (as the held label in spec 0001), `open_ending` from the strategy |
| Chat check | the 10 seeded mistakes, a synthetic conversation | constants in `scripts/probe/chat_check.py`: spec 0001's 10 sentences; 4 short synthetic sessions modeled on the fragments and mishearings of 2026-12-03, with no personal details from your log |

**Key invariants**:
- The instructions are the first message of every chat call; no trim removes them.
- The chat model never sees two user messages in a row after an early cut in, and never sees a reply you cut within 3 s.
- A turn is held at most once by the open ending rule and never longer than `smart_turn_stop_secs` after your last word; an early release never waits longer than Smart Turn would have.
- A repeat request with a reply to repeat never reaches the chat model.
- Nothing is written to disk besides the log (Release 1 keeps nothing, feature 3).

**Security model**: unchanged from spec 0001 (local only, loopback, spawn token). The log now also holds Sam's replies, next to the `heard` text it already holds; it stays in `~/Library/Logs/english-skills/`. The chat check uses synthetic text only, since the repository is public.

**Configuration required**:
- `TTS_SPEED`: speaking rate for either engine, default 0.85, accepted 0.7 to 1.0 (new, in `.env.example`).
- `TTS_VOICE`: default for Phonon changes from `Freya` to `Hadley` (`config.py`, `scripts/setup`, `.env.example`, `bot/models.md`). Your current `config.toml` pins `Freya`: run `scripts/setup` once after the build.

**Critical test scenarios**:
- Happy path: a 10 turn voice session with a few real mistakes, read back from the log, shows short replies on your words and recasts, verifies **AC-3**, **AC-4**, **AC-5**, **AC-12**
- Fragment: say "I'm looking for", pause about 1.5 s, finish the sentence; one reply answers the whole sentence and the line says `held, open ending`, verifies **AC-8**, **AC-11**
- Finished but held: say a finished sentence Smart Turn tends to hold ("No, I don't try it just yet."); Sam answers about 1 s after your last word and the line says `held, released`, verifies **AC-13**
- Repeat: say "Sorry, can you repeat that?"; Sam says "Sure." and the same words as before, slower, with no chat call in the log, verifies **AC-7**
- Cut in: say a short half sentence, then go on as Sam starts; Sam stops, and the next reply answers both parts, verifies **AC-9**
- Budget: probe and voice session within spec 0001's budget and memory ceiling with the slowed voice, verifies **AC-1**, **AC-2**
- Pure logic in pytest: `ends_open`, `merge_continuation`, `shape_history`, `content_words`, `tutor_instructions`, `stretch` length and fades, `TTS_SPEED` range, verifies **AC-1**, **AC-4**, **AC-8**, **AC-9**, **AC-10**

## Build plan

Skateboard: the first milestone alone already gives you a clearer, more specific Sam; each later one makes the same tutor better.

1. **Sam you can understand** (voice, prompt, log)
   1. `tutor.py` with `TUTOR_PROMPT`, `tutor_instructions()`, `LLM_MAX_TOKENS`, `LLM_TEMPERATURE`; `pipeline.py` uses them; `SYSTEM_PROMPT` leaves `config.py`, satisfies **AC-3**, **AC-4**, **AC-5**, **AC-6**, **AC-7**
   2. `audio.py` with `stretch()`; `PhononTTSService` stretches each chunk when `rate < 1`; `TTS_SPEED` in `config.py` (range check) and `.env.example`; Kokoro gets `speed`, satisfies **AC-1**
   3. Phonon default voice `Hadley` in `config.py`, `scripts/setup`, `.env.example`, `bot/models.md` (why Hadley, and the British voices to avoid), satisfies **AC-1**
   4. `Tutor said` line from `on_assistant_turn_stopped`, satisfies **AC-12**
   5. pytest for `tutor_instructions`, `stretch` (length, the 5 ms fades: first and last sample near zero), the `TTS_SPEED` range, and that `EarlyKokoroTTSService` gets `speed`, satisfies **AC-1**
2. **Sam that waits for your whole sentence** (turn rules)
   1. `ends_open()` and `OPEN_WORDS`; `OpenEndingTurnStopStrategy`; the `held, open ending` label in `TurnTimer` (it applies `ends_open()` to the turn's last heard segment when the turn was not held by Smart Turn), satisfies **AC-8**
   2. `merge_continuation()`, the early cut in flag, the `Merged a continuation` log line, satisfies **AC-9**
   3. `turn_held` app message for both reasons and `turn_resumed`, satisfies **AC-11**
   4. `ends_closed()`, `HELD_RELEASE_SECS`, the early release in the strategy, the `held, released` label, satisfies **AC-13**
   5. `is_repeat_request()`, `last_reply()`, `REPEAT_SPEED`, `RateOverrideFrame` in both voice services, the repeat branch of `ContextShaper`, satisfies **AC-7**
   6. pytest for `ends_open`, `ends_closed`, `is_repeat_request`, `last_reply`, `merge_continuation` (cut message dropped by index, nothing dropped when `cut_index` is `None`, the opener pair never joined), and `content_words`, satisfies **AC-4**, **AC-7**, **AC-8**, **AC-9**, **AC-13**
3. **Sam that remembers the whole session** (history)
   1. `OLLAMA_CONTEXT_LENGTH=8192` in `SERVER_ENV`; `shape_history()`; `ContextShaper` in the pipeline, satisfies **AC-10**
   2. pytest for `shape_history` (opener pair kept, oldest exchange dropped whole, last user kept, no assistant message right after the opener), satisfies **AC-10**
4. **Chat check probe**
   1. `scripts/probe/chat_check` (a shell wrapper like `run`) and `chat_check.py`: starts a temporary private Ollama through `tutor_bot.ollama_server` with the bot's settings, runs the 10 seeded mistakes 3 times and the 4 synthetic sessions through `tutor_instructions()` with the real chat settings, and prints `recasts per run`, `meta talk`, `words median/max`, `questions per reply` (sentences ending in `?`), `follows previous turn` (the AC-4 share), and `first text median/max`; exits non zero when AC-3 or AC-5 fails, satisfies **AC-3**, **AC-4**, **AC-5**
   2. Add the command to the `AGENTS.md` commands list through `/sync`, not by hand

## Consequences

**Positive**:
- Sam speaks with an accent you chose by ear, about 15 percent slower, at no measurable latency cost on the Phonon path.
- Replies drop from a median of 21 to 31 words with two or three questions to 16 words with one; recasts go from 3 of 10 to 6 or 7 of 10.
- Fragments stop getting answers of their own, and a quick cut in no longer leaves a half reply in the history.
- Every rule is a pure function with a test, and the chat check makes any later prompt change measurable in two minutes.
- Features 3, 7, 8, and 9 have their hooks: `tutor_instructions(learner, scenario)`, the opener message, the `on_user_turn_stopped` and `on_assistant_turn_stopped` events that already feed the log.

**Negative / tradeoffs**:
- Recasts reach 6 or 7 of 10, not the 8 of 10 spec 0001 hoped for; the 4B spots the mistake 9 of 10 times (measured with a hidden fix line) but does not always weave it into the reply.
- The early release trusts Parakeet's full stop: if a pause to find a word ever gets one, Sam answers after 1.0 s and only the 3 s merge repairs it; the `held, released` count in the log shows how often.
- A repeat says the same words, not simpler ones; if the words were the problem, you ask again and the chat model rephrases only when you say something other than a repeat request.
- A sentence that really ends on an open word ("I don't know, so") now waits up to 2.5 s for a reply, and the rule misses open sentences that stop on a noun.
- The 3 s cut in window also merges a deliberate quick "no, wait", which is usually what you meant anyway.
- Slowing Phonon means each chunk plays only once fully generated: about 0.07 s more before the first word (at most 0.15 s measured).
- Hadley was chosen from short samples; a voice can tire over a long talk. `TTS_VOICE` switches it without a build.
- The persona (Chicago, bakery) is invented; a 4B can still blend it with your life now and then (measured in an earlier wording, reduced by the "different life" line).
- `phonon:latest` is a moving tag: a pull can change Hadley.

**Neutral**:
- Your `config.toml` needs one `scripts/setup` run to switch from Freya to Hadley.
- `SYSTEM_PROMPT` moves from `config.py` to `tutor.py` (config holds settings; the tutor's words are behavior).
- The `qwen3.5:9b-q4_K_M` model pulled for the spike (6.6 GB) is unused; remove it with `ollama rm qwen3.5:9b-q4_K_M` when you like.

## Follow-up

- [ ] After feature 5 ships, run the 10 sentence recast test on `lfm3-audio:2b` again with this prompt (spec 0001 follow-up), adopting it only at 8 of 10.
- [ ] Feature 8 (end of session feedback): the hidden `Fix:` line measured here (9 of 10 corrections right, 6 to 7 of 10 recasts, a few more tokens before speech) is a candidate source for "your mistakes with better versions"; decide it there.
- [ ] Feature 4 (design system): show the "still listening" cue from `turn_held` (spec 0001 follow-up, now a signal the window can use).
- [ ] Feature 3 and 9: store the session from the same two aggregator events that write `heard` and `Tutor said`; feed a short learner summary back through `tutor_instructions(learner=...)`.
- [ ] If the recast rate stays under 8 of 10 in real sessions, try more varied examples in the prompt, or a smaller second pass that adds the recast; measure with the chat check first.
- [ ] Parakeet word biasing for names ("LinkedIn" heard as "linkaging" and "Lincoln"): still open from spec 0001; the prompt rule covers the gist meanwhile.

## Rationale

See [rationale.md](rationale.md).
