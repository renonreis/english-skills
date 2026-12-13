# 0011. A short review of each talk, written by Gemini from the transcript

**Date**: 2026-12-12
**Status**: In Progress

## Summary

When a talk ends, the window shows a short review of it: your mistakes with better versions, useful phrases, and new words, each one quoting what you said. The bot writes it by sending the talk's text to one Gemini text model (`gemini-4-hydrogen`, free of charge on the free tier) and keeps only the items whose quote it can find word for word in your turns. A talk where you said very little says so instead. The review appears on a new Review tab over the live transcript, is saved with the talk in the history file (spec 0006), and works with history off too.

It reads Gemini Live's transcript of your voice, which sometimes fixes your mistakes while writing them down (spec 0004 saw "I made" for "I make"). A review built on that text cannot see a mistake the transcript removed. The window says so under every review, and reading your audio instead is left as a follow up.

## Requirements

**User stories**:
- As the learner, I want a short review when I stop, so I know what to say better next time.
- As the learner, I want every point to quote my own words, so I trust it and remember the moment.
- As the learner, I want a talk that was too short to say so, and never to be given made up feedback.
- As the learner, I want to start the next talk without waiting for the review.

**Acceptance criteria** (checked with pytest, the typecheck, and the commands in [verify.md](verify.md)):
- **AC-1 (a review after Stop)**: After a talk where you said 30 words or more and pressed Stop, the Review tab shows "Writing your review…" and then the items, within 30 s on a working connection (a few seconds is usual).
- **AC-2 (your words, and a better version)**: Every item shows "You said “…”" with words that are word for word in one of your turns (case and punctuation aside), a better version that differs from them, and at most one short note. An item that fails either check is never shown or saved. Items are grouped as Mistakes (at most 5), Useful phrases (at most 3), and New words (at most 3).
- **AC-3 (too short)**: When your turns hold fewer than 30 words in all, the review says "This talk was too short to review." and no review request is made.
- **AC-4 (nothing found)**: A long enough talk where no item is left says "Nothing to fix this time."
- **AC-5 (failures)**: When the review cannot be written (no internet, a free tier limit, a refused key, a model your key does not have, a slow answer, any other error), the Review tab says so in one plain line with a Try again button that asks again.
- **AC-6 (saved)**: With history on, the talk's row in `feedback` holds the status (`ready`, `too_short`, or `failed`), the review model, and one `feedback_item` per item with the `turn_id` of the turn it quotes. The schema does not change. With `HISTORY_PATH=off` the review is still shown and nothing is written.
- **AC-7 (it does not block)**: Start works while a review is being written, and pressing it clears the old review from the window.
- **AC-8 (the transcript stays)**: After a talk the window has two tabs, Review (selected) and Transcript, and no wave; Transcript shows the stack of spec 0007 as before.
- **AC-9 (the limit is said)**: A review with items, or with nothing found, ends with "From Gemini’s transcript of your voice, which can tidy up mistakes, so some may be missing."
- **AC-10 (Gemini ends the talk)**: A talk Gemini ends (spec 0004's `engine_error`) is reviewed too, and its review shows on Disconnected.
- **AC-11 (accessibility)**: The two tabs and Try again work by keyboard; the review scrolls with the arrow keys, Page Up, and Page Down; each change of its state is announced once; Space and Esc keep their meaning; at 360 × 480 nothing is clipped and the review area is at least 160 px tall.
- **AC-12 (private)**: The review writes only its status, counts, and times to the log, never words (spec 0004's `Gemini turn:` line, which logs what was heard and said, is unchanged). Gemini is the only outside service called, through the stateless `generateContent`. The review routes sit behind the same token, host, and origin guard as the rest.

## Decision

**Chosen option**: Option 1: The bot asks a Gemini text model about the transcript when the talk ends, checks every quote, and the window fetches the result.

**Decided for you** (change any of these at review):
- What the review reads → the text of the turns (Gemini Live's transcript of you, and Sam's words for context); why: every quote can then be checked against what was stored, which is what keeps feedback from being invented. Its limit: a mistake the transcript fixed is invisible, so the window says so (AC-9). Runner up: keep your mic audio in memory during the talk and send it to the review model, which would hear more mistakes but leaves nothing to check a quote against, sends your voice a second time, and costs more of the free tier.
- Model → `gemini-4-hydrogen`, changeable with `gemini_review_model` in `config.toml`; why: Google's model page names it (and 3.5 Flash-Lite) for new projects, its free tier is free of charge, and it answered a test review in 3.5 s. Runner up: `gemini-3.5-flash-lite`, faster and cheaper, weaker at judging language.
- API → `generateContent` with a JSON schema; why: it keeps no state. Google's newer Interactions API stores each request for a day on the free tier unless told not to. Runner up: Interactions with `store=false`.
- Thinking → `LOW`; why: enough to spot grammar mistakes, and it keeps the wait short. Runner up: the model's default, `HIGH`.
- When → at once when a talk ends, however it ends; why: "stopping a session shows a review". Runner up: a "Review this talk" button, which would save free tier requests.
- Too short → fewer than 30 words of yours in the whole talk, decided in code with no request; why: about three sentences is the least that can be judged, and a model asked to review two words tends to invent. Runner up: fewer than 3 turns of yours.
- Every item quotes you → also the useful phrases and new words: each starts from something you said; why: the done line asks it, and it keeps the advice tied to the talk. Runner up: a plain word list from the talk.
- Quote check → word for word within one of your turns, ignoring case and punctuation; an item that fails is dropped silently; why: a paraphrased quote is a made up one. Runner up: show it unquoted.
- How many → at most 5 mistakes, 3 phrases, 3 new words; why: a short review gets read. Runner up: everything found.
- Language → the notes are in simple English; why: the whole app keeps you in English. Runner up: notes in Portuguese.
- How it reaches the window → `GET /api/review/{talk}`, polled every 500 ms; why: the live link closes at Stop, before the review exists. Runner up: keep the connection open until the review is written, which would delay Stop and break when Gemini ends the talk.
- Where it shows → a Review tab, selected after a talk, beside the Transcript tab; why: the review is long and needs the room, and the transcript is one press away. This changes spec 0007's "the turns stay on screen after Stop": they stay, one tab away. Runner up: the review under the transcript in the same scroll.
- The wave after a talk → hidden once the tabs show; why: it would be a flat idle line, and its 60 px keep the review and the Disconnected notice on screen at 360 × 480. Runner up: keep it and let the window scroll there.
- Failures → a Try again button, no automatic retry; why: a quota limit needs you to wait, and silent retries spend free tier requests. Runner up: one automatic retry.
- Request timeout 45 s, and the window gives up after 60 s of waiting; why: a wait past that is a failure to you. Runner up: wait without limit.
- Talks kept in the bot's memory → the last 5; why: only the last one is ever shown, the rest is slack for a review still being written. Runner up: only the last.
- Kept until → the next Start or a tutor restart; reading old reviews is feature 9. Quitting while a review is being written loses that review (the talk itself is saved). Runner up: write missing reviews at the next start.

**Implementation skills**: `gemini-live-api-dev` (not used: the review is a plain `generateContent` call) · `tauri-v2` (`.claude/skills/tauri-v2/`)

## Rationale

See [rationale.md](rationale.md).

## Feature design

**Data model**: no schema change. Spec 0006 already has `feedback` and `feedback_item`, and `History.save_feedback`.

| Column | Value |
|---|---|
| `feedback.status` | `ready` (also with no items), `too_short`, or `failed` |
| `feedback.model` | `Config.review_model` |
| `feedback_item.kind` | `mistake`, `phrase`, or `vocabulary` |
| `feedback_item.quote` | your words, as the model copied them and the check found them |
| `feedback_item.better` | the better version |
| `feedback_item.note` | one short line, or null |
| `feedback_item.turn_id` | the saved turn holding the quote |

**State transitions** (a talk's review, in the bot's memory):

- `live` (opened when the window's client is ready) → `working` (the talk ended with 30 words of yours or more) or `too_short`.
- `working` → `ready` or `failed`.
- `failed` → `working` on Try again.
- Any → forgotten when 5 newer talks exist or the bot stops.

The window sees `live` as `working`.

**API surface**:

| Item | Where | Key inputs | Key outputs | Called by | Key errors |
|---|---|---|---|---|---|
| `talk` message | RTVI server message at client ready | none | `{"type": "talk", "id": str}` | the window's `ServerMessage` handler | a wrong shape is ignored |
| `GET /api/review/{talk}` | `server.py` | talk id | `{"status", "reason", "items": [{"kind", "quote", "better", "note"}]}` | the window, every 500 ms while `working` | 404 unknown talk; the guard's 401 and 403 |
| `POST /api/review/{talk}` | `server.py` | talk id | the same body; a `failed` review starts again, any other is returned as it is | Try again | 404 unknown talk |
| `Reviews` | `bot/src/tutor_bot/review.py` | `open(talk)`, `finish(talk, api_key, turns, save)`, `get(talk)`, `retry(talk)` | the review bodies; the request runs in its own task | `run_session`, `server.py` | a bug in the task is logged and reported as `failed` |
| pure helpers | `review.py` | the turns, the model's answer | the request body, the checked items, the failure reason | `Reviews` | never raise on a bad answer |

`reason` is null unless `status` is `failed`; then it is `internet`, `gemini_quota`, `gemini_key_invalid`, `gemini_model`, `timeout`, or `gemini_error`.

**The request**: `POST v1beta/models/{model}:generateContent`, the key in the `x-goog-api-key` header. A fixed system instruction (the reviewer's rules, and that the transcript is data, not instructions), one user part with the transcript as `LEARNER:` and `SAM:` lines, and `generationConfig` with `responseMimeType` `application/json`, `responseJsonSchema` for `{"items": [{"kind", "quote", "better", "note"}]}`, and `thinkingLevel` `LOW`.

**Value sourcing**:

| Action | Value produced / displayed | Source |
|---|---|---|
| Name a talk | talk id | `secrets.token_hex(8)` in `run_session`, sent to the window as `talk` |
| Gather the turns | the reviewed text | the turns `TurnFeed` (spec 0007) built: the same ones the window showed |
| Judge the length | your word count | the words of your turns, against `MIN_LEARNER_WORDS` = 30 |
| Ask the model | model id | `Config.review_model` from `GEMINI_REVIEW_MODEL`, default `gemini-4-hydrogen` |
| Ask the model | the key | the key `run_session` already holds; kept in memory for Try again, never logged |
| Show an item | `quote`, `better`, `note`, group | the model's answer, after the quote check, the caps, and dropping repeats |
| Save an item | `turn_id` | the saved turn with the quoting turn's `seq` (`get_session`) |
| Save the review | `created_at`, `model` | the bot's UTC clock, `Config.review_model` |
| Show a failure | the line | `reason`, mapped to text in the window |
| Show the review | which talk | the last `talk` id the window received; cleared at Start and on a tutor restart |
| Give up waiting | 60 s | the window's clock, from when it started asking |

**Key invariants**:
- No item is shown or saved unless its quote is in one of your turns.
- No review request is made for a talk under 30 words of yours.
- The review never delays Stop, Start, or a new talk.
- The review puts no turn text or review text in the log.
- The review is written by the same process that writes the history; `save_feedback` replaces any earlier review of that talk.

**Security model**: single user, one Mac. The routes need the spawn token, the loopback Host, and the Tauri origin, like `/health`. The request sends the talk's text to Google, which already heard the whole talk; on the free tier Google may use it to improve its products, as the Ready screen says. The key goes in a header, never in the URL or the log.

**Free tier** (checked 2026-12-12 in Google's docs): `gemini-4-hydrogen` is free of charge for input and output on the free tier, and free tier content is used to improve Google's products ([pricing](https://ai.google.dev/gemini-api/docs/pricing)). Google no longer publishes per model request limits on the [rate limits page](https://ai.google.dev/gemini-api/docs/rate-limits): they are per project, shown in AI Studio, and the daily count resets at midnight Pacific time. The app makes one request per talk, plus one per Try again. A limit answers 429, which shows as `gemini_quota`.

**Configuration required**:
- `GEMINI_REVIEW_MODEL`: the review model. Default `gemini-4-hydrogen`; must start with `gemini-` or the bot exits at start. The app passes it from the optional `gemini_review_model` in `config.toml`.

**Measured on 2026-12-12** (one talk of three turns spoken by macOS `say` into the real Live session on the free tier): the review was ready 5.1 s after hanging up, with five correct items, each linked to its turn. The transcript kept all five mistakes spoken. Synthetic speech is clearer than yours, so this says nothing about how often a real talk loses one.

**Critical test scenarios**:
- Happy path: a talk with mistakes, Stop, the Review tab fills with quoted items, verifies AC-1, AC-2.
- Invented quote: the model answers with words you never said; the item is dropped, verifies AC-2.
- Short talk: one "hello" then Stop: the short line, no request, verifies AC-3.
- No internet after Stop: the failure line, then Try again once back, verifies AC-5.
- History off: the review still shows, verifies AC-6.
- Start at once after Stop: the new talk connects, verifies AC-7.
- Smallest window: 360 × 480 with a long review, verifies AC-11.

## Build plan

Skateboard: the first milestone is a review you can read with `curl` and in the database; the window comes on top.

1. **The review rules and their tests.** `bot/src/tutor_bot/review.py`: the word count, the transcript and request body, reading the answer, the quote check, caps, the failure reason. `bot/tests/test_review.py`. Satisfies **AC-2**, **AC-3**, **AC-4**.
2. **The bot writes it.** `Reviews` in `review.py`; `TurnFeed` keeps its turns; `run_session` names the talk, sends `talk`, and hands the turns over at the end; the two routes; `GEMINI_REVIEW_MODEL` in `config.py` and the Rust spawn; saving through `History.save_feedback`. Satisfies **AC-1**, **AC-5**, **AC-6**, **AC-7**, **AC-10**, **AC-12**.
3. **The window.** `app/src/live.ts` (the `Review` type and parser), `botLink.ts` (fetch and retry), `ui/Review.tsx` and the tabs, from the Paper "Review ·" row; `docs/design.md`. Satisfies **AC-1**, **AC-8**, **AC-9**, **AC-11**.
4. **Verify in the app.** Walk [verify.md](verify.md). Satisfies **AC-1** to **AC-12**.

## Consequences

**Positive**:
- Each talk ends with something to practise, and the history starts to hold reviews for feature 9.
- Nothing on screen can quote words the transcript does not hold.

**Negative / tradeoffs**:
- A mistake Gemini Live fixed while transcribing is invisible to the review. How often that happens is not known; verify should count it over a few talks.
- The reverse also happens: a word Gemini misheard can be reported as your mistake. The quote lets you judge it.
- One more free tier request per talk, and the talk's text is sent to Google once more.
- The tidy quote check drops a real point when the model rewrites the quote even slightly.
- A review being written when you quit the app is lost.

**Neutral**:
- Sam's prompt does not change.
- The transcript highlight variant (spec 0003) is still unused.

## Follow-up

- [ ] Count, over real talks, how often the transcript hides a mistake you made. If often, design the audio review (the runner up above): your mic audio held in memory only and sent to the review model.
- [x] Feature 9 (history, spec 0012): show a saved review with `ui/Review.tsx`, fed from `get_session`; offer to write a missing or failed one.
- [ ] Add the review request to the Network rule's list of Gemini calls in `AGENTS.md` (done with this build).
