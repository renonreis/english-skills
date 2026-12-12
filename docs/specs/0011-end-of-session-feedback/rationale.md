# 0011. Rationale: a short review of each talk

## Context

Feature 8's done line: stopping a session shows a feedback review within a short wait; each item quotes what you said and a better version; a session too short to judge says so instead of inventing feedback.

Three things were open: what the review reads, who asks Gemini and when, and how the result reaches a window whose live link has just closed.

What the review can read is the hard one. The bot has Gemini Live's transcript of your voice, saved and shown as turns (specs 0006 and 0007). That transcript is not verbatim: Gemini sometimes fixes a mistake while writing it (spec 0004 saw "I made" for "I make"). The review's main job is finding mistakes, so this is a real limit. The only other record of what you said would be the audio, which the app does not keep (spec 0006: text only).

The model is a second Gemini call, the only outside service allowed. Checked on 2026-12-12: Google recommends Gemini 4 Hydrogen or 3.5 Flash-Lite for new projects, both free of charge on the free tier; per model request limits are no longer published and are shown per project in AI Studio. One real call to `gemini-4-hydrogen` with a JSON schema and `LOW` thinking answered in 3.5 s, using 381 input and about 260 output tokens, and caught "go"/"went" and "interesting"/"interested" in a made up transcript.

## Options considered

### Option 1: Review the transcript, check every quote

At the end of a talk the bot sends the turns' text to `generateContent`, keeps only items whose quote is in one of your turns, saves them, and the window polls for them.

**Pros**:
- Every quote is checked in code, so invented feedback is dropped, not trusted.
- Small request, no audio kept or re sent, works from the same turns the window showed.
- The same design can review a saved talk later (feature 9).

**Cons**:
- Misses mistakes the transcript fixed, and may report a misheard word.

### Option 2: Review your audio

Keep your mic audio in memory during the talk and send it, with the transcript, to the review model at the end.

**Pros**:
- The model hears what you actually said, so fewer mistakes are hidden.

**Cons**:
- A quote can no longer be checked against anything, so "never invent" rests on the model alone.
- Your voice is held and sent a second time, against the text only shape of spec 0006.
- About 32 tokens a second of speech, and tens of MB for a long talk, which needs a file upload that Google keeps for up to 48 hours, or a size cap.
- A saved talk could never be reviewed again.

### Option 3: Ask Sam, in the Live session, for the review before closing

At Stop, send the Live session one more request to speak or write the review.

**Pros**:
- No second model; Sam heard the audio.

**Cons**:
- Stop would no longer stop: the session, the mic, and the connection stay open.
- `gemini-4-live` answers in audio; a structured list is not what it is for.
- A talk Gemini ended (quota, connection) could get no review.
- The long talk's early turns may already be compressed away (spec 0004).

## Rationale

Option 1 is the only one where the done line's "quotes what you said" and "instead of inventing feedback" are enforced by code. Its weakness is real and said out loud in the window, and it is the cheapest to replace: the audio review would reuse the request, the check for better versions, the storage, and the whole window. Count how often the transcript hides a mistake before paying for Option 2.

The bot, not the window, asks Gemini: the key stays in the bot (spec 0004), the history is written by the bot (spec 0006), and the review survives a window that is busy. Polling a route after Stop is the same shape the window already uses for `/health`.

`generateContent` over the newer Interactions API: Google calls it legacy but fully supported, and it keeps no state, while Interactions stores requests by default (a day on the free tier).

## References

**Project sources**:
- spec 0004 (the transcript fixes mistakes, free tier terms) · spec 0006 (`feedback` tables, `save_feedback`, its follow up for feature 8) · spec 0007 (`TurnTracker`, `TurnFeed`, the stack)
- `bot/src/tutor_bot/readiness.py` (calling Google with the key in a header)

**Google docs, read 2026-12-12**:
- [Models](https://ai.google.dev/gemini-api/docs/models) · [Pricing](https://ai.google.dev/gemini-api/docs/pricing) · [Rate limits](https://ai.google.dev/gemini-api/docs/rate-limits) · [Interactions API, data retention](https://ai.google.dev/gemini-api/docs/interactions-overview) · [generateContent reference](https://ai.google.dev/api/generate-content)
