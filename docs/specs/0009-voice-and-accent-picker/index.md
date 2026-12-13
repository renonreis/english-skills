# 0009. Choosing Sam's voice and accent

**Date**: 2026-12-12
**Status**: In Progress

## Summary

Between talks, the window shows which voice Sam has and lets you change it: pick an accent (American, British, Australian, or Indian), then one of Google's preset voices with that accent. The next talk uses it, and the choice survives a restart. `Kore` with an American accent stays the default until you pick another. The bot gets the list from Google, saves your pick in a small file of its own, and sends Gemini both the voice and its accent. The sentence in Sam's prompt that says where Sam lives follows the accent, so a British voice does not claim to be from Chicago.

What Google offers today (checked on 2026-12-12, sources in [rationale.md](rationale.md)): `gemini-4-live` takes over 2,000 preset voices; each has one language and accent; and `language_code` (a locale such as `en-GB`) tells the model which accent to speak with.

## Requirements

**User stories**:
- As the learner, I want to choose the accent I practice with, so my ear gets used to the English I will meet.
- As the learner, I want to choose Sam's voice from Google's preset voices, so talking to Sam is pleasant.
- As the learner, I want my choice kept, so I never pick it twice.
- As the learner, when the list cannot be loaded or my voice is gone, I want the window to say so plainly and keep me able to talk.

**Acceptance criteria** (checked with pytest, the typecheck, and the commands in [verify.md](verify.md)):
- **AC-1 (the list)**: In Ready and Disconnected, a button above Start names the current voice and accent. It opens the voice screen, which lists Google's preset voices for the chosen accent (American, British, Australian, Indian), and can be narrowed to female or male voices. The marked voice shows its name, Google's accent word, gender, pitch, and whole description; the others show the name, accent, and gender, with the description cut to one line. After a talk the button shows the voice's name alone, and VoiceOver still hears the accent. The screen opens on the current voice's accent, with that voice marked and in view.
- **AC-2 (the next talk uses it)**: After you choose a voice and press Use this voice, the next talk, with no restart, connects with that voice id and its `language_code`: the bot logs `Session started on gemini-4-live (voice <id>, <language>)`, the saved session's `voice` is that id, and you hear the new voice.
- **AC-3 (kept)**: The choice is still there after you quit and open the app again, and after you run `scripts/setup` again.
- **AC-4 (default)**: With no saved choice, a talk uses `gemini_voice` from `config.toml` (`Kore`), `en-US`, and a `system_instruction` equal to `persona.PERSONA_V5`, byte for byte.
- **AC-5 (the accent is heard)**: With a British, Australian, or Indian voice, Sam speaks with that accent (judged by your ear) and, asked where Sam lives, says London, Sydney, or Bengaluru.
- **AC-6 (only between talks)**: While connecting and live, neither the button nor the voice screen is shown.
- **AC-7 (no list)**: With the internet off or the key rejected, the voice screen says why in one plain line, with Try again and Back. The saved choice does not change, and closing the screen leaves the window as it was.
- **AC-8 (a voice Google no longer offers)**: A talk whose saved voice Google rejects ends with Disconnected and the line "The talk ended: Google does not offer this voice any more. Choose another voice, then press Start." The voice button is there, and picking another voice makes the next talk work.
- **AC-9 (a bad saved file)**: A missing, unreadable, or invalid `voice.json` never stops a talk: the default is used, and an invalid file logs one warning.
- **AC-10 (keyboard and size)**: The whole pick works with the keyboard. While the voice screen is open, Space and Esc never start or stop a talk, and Esc closes the screen; focus then returns to the voice button. At 360 × 480 only the list scrolls, and the header and the bottom button stay in place.
- **AC-11 (private)**: The only new outside call is the voice list on `generativelanguage.googleapis.com`, with the key in a header. The window never calls Google, and `scripts/check-key-not-logged` still prints 0.

## Decision

**Chosen option**: Option 1: The bot lists Google's preset voices by accent and keeps your pick in its own file (in [rationale.md](rationale.md)).

**Decided for you** (change any of these at review):
- Which voices → every preset voice Google lists for the four accents below (498 today), not only the 30 named studio voices; why: all 30 studio voices are General American, so only a voice recorded with an accent gives you that accent for sure. Runner up: the 30 studio voices, each usable with any accent through `language_code`.
- Which accents → American (`en-US`), British (`en-GB`), Australian (`en-AU`), Indian (`en-IN`); why: these four are both in the Live API's documented English locales and in the voice list. Runner up: all ten English locales the list has (adds Canada, Ireland, South Africa, New Zealand, Kenya, Philippines); Google does not document them for Live, and Live accepts an unknown `language_code` without an error, so a wrong one would fail silently.
- Accent and voice → one choice: the accent control only filters the list, and the voice's own `language_code` is sent; why: no pair can contradict itself. Runner up: a separate accent setting that overrides the voice.
- Sam's home → follows the accent: Chicago, London, Sydney, Bengaluru; everything else in the prompt is unchanged. Why: a British voice saying "I am an American from Chicago" breaks the talk. Runner up: keep Chicago for every voice.
- Sam's name → stays Sam, for female, male, and neutral voices; why: Sam fits all three. Runner up: the voice's name, which for most voices is like "Tutor 1".
- No preview → you hear a voice by talking to it; why: Google gives no sample audio for preset voices, and a preview would spend free tier quota on every press. Runner up: a Play button that opens a short Live session.
- Where the choice is kept → `voice.json` beside the history file, written by the bot; why: `scripts/setup` rewrites `config.toml` on every run, onboarding (feature 11) is changing how it is written, and the app reads it only when it starts the bot. This departs from spec 0006, which said voice settings stay in `config.toml`. Runner up: a Rust command that edits `config.toml`, with `scripts/setup` changed to keep the value.
- Who wins → your pick, else `gemini_voice` in `config.toml`, else `Kore`; why: the pick is the newer intent, and the `config.toml` value keeps working for someone who never picks.
- Entry point → a quiet button above Start, in Ready and Disconnected only; why: visible without opening anything, and out of the way during a talk. Runner up: a gear in the header.
- Screen → the voice list takes over the window, with select then confirm; why: 217 American voices do not fit a dropdown, and confirming means arrowing through the list saves nothing. Runner up: two dropdowns on the Ready screen.
- Order → studio voices first, then voices Google marks for conversation, then the rest, each group by name; why: the well known ones, `Kore` among them, stay on top. Runner up: plain alphabetical.
- No search box, no favorites; why: accent and gender cut the list enough for a first version. Runner up: a search field over name and description.
- The list is fetched, not copied into the repo; kept in the bot's memory until it quits; why: Google's catalog changes. Runner up: a checked in list that works without the call.
- Onboarding → no voice step; why: `Kore` works, and the button is on the first Ready screen. This takes over the Deferred item "Voice picker at onboarding" (spec 0005).

**Implementation skills**: `gemini-live-api-dev` (`google-gemini/gemini-skills`, `.claude/skills/gemini-live-api-dev/`) · `tauri-v2` (`nodnarbnitram/claude-code-extensions`, `.claude/skills/tauri-v2/`) · `init` (`pipecat-ai/skills`, `.claude/skills/init/`)

## Feature design

**Data model sketch**: no database change. One new file, `~/Library/Application Support/english-skills/voice.json`, written by the bot:

| Field | Type | Rule |
|---|---|---|
| `voice` | string | the Gemini voice id, such as `kore` or `en-gb-tutor-1`: letters and digits in groups joined by single hyphens, at most 64 characters |
| `language` | string | `en-US`, `en-GB`, `en-AU`, or `en-IN` |
| `name` | string | the name Google shows for it, 1 to 80 characters |

The history's `session.voice` column (spec 0006) now holds the voice the talk used; a library voice id names its accent.

**The choice for a talk** (pure, in a new `bot/src/tutor_bot/voices.py`):

```
voice.json valid ─▶ its voice, language, name
else             ─▶ config gemini_voice, language_for(it), name
```

`language_for(voice_id)` returns the id's `en-us-`, `en-gb-`, `en-au-`, or `en-in-` prefix as a locale, else `en-US`. It covers a library voice typed into `config.toml`. The choice is read once per talk, when `/api/offer` starts it, and is passed to `gemini_service()`, `session_meta()`, and the log line. `GEMINI_LANGUAGE` goes.

**The prompt**: `persona.persona_for(language)` returns `PERSONA_V5` with "an American who lives in Chicago" replaced:

| `language` | Words in the prompt |
|---|---|
| `en-US` | "an American who lives in Chicago" (unchanged) |
| `en-GB` | "a British person who lives in London" |
| `en-AU` | "an Australian who lives in Sydney" |
| `en-IN` | "an Indian who lives in Bengaluru" |

`PERSONA_ID` stays `persona_v5`.

**Screen states** (window only; the bot has no state for them):

```
ready | disconnected ─(voice button)─▶ picking
picking ─(Use this voice: PUT ok)─▶ back where it was, button shows the new voice
picking ─(Back, Esc)─▶ back where it was, nothing saved
picking ─(PUT fails)─▶ picking, one line: "Could not save your choice. Try again."
picking ─(phase stops being ready or disconnected, e.g. the bot exits)─▶ closed
```

The voice screen, top to bottom: header as always; label VOICE and title "Sam's voice"; accent control (four options); gender control (All, Female, Male; neutral voices show under All); the list, a radio group, the only part that scrolls; then Back and the primary button "Use this voice", disabled while the marked voice is the current one. The line under the title reads "Sam uses it from your next talk."

**API surface** (bot, behind the same spawn token, Host, and Origin checks; CORS gains `PUT`):

| Endpoint or function | Method | Key inputs | Key outputs | Auth | Key errors |
|---|---|---|---|---|---|
| `/api/voice` | GET | none | `{voice, language, name}`, the choice for the next talk | spawn token | 401 |
| `/api/voice` | PUT | `{voice}` (an id from the list) | `{voice, language, name}` as saved | spawn token | 404 id not in the list; 503 `{missing}` list unavailable; 500 the file could not be written; 422 bad body |
| `/api/voices` | GET | none | `{voices: [{id, name, language, accent, gender, pitch, description}], missing}`; `missing` is null, or a `/health` code with an empty list | spawn token | 401 |
| Google voice list | GET (outgoing) | `x-goog-api-key` header; `type=prebuilt`, `language_code` once per accent, `page_size=1000`, `page_token` while given (at most 5 pages); 10 s timeout | 200 `{voices, next_page_token}` | API key | `classify_check` codes, a 404 counting as `gemini_down` |
| `parse_voices(payload)` | pure | Google's JSON | sorted voices; entries with no id, a bad id, or another language are skipped | | |
| `parse_choice(text)` | pure | file text | a choice or null | | |

**Value sourcing**:

| Action | Value produced / displayed | Source |
|---|---|---|
| Show the button | name and accent word | `GET /api/voice`, read when the window enters Ready or Disconnected; the accent word is the window's fixed map from `language`. If the call fails the button reads "Voice" |
| Current choice, nothing saved | `voice`, `language`, `name` | `Config.gemini_voice` (from `config.toml`, default `Kore`); `language_for`; `name` is the id, capitalized when it has no hyphen |
| List the voices | rows | Google's voice list: `id`, `display_name`, `language_code`, `accent`, `gender`, `pitch`, `description`; `context` for the order |
| List the voices | the key | the key the last readiness check found (`Readiness.key`); not ready means `missing` is `/health`'s first code |
| List the voices | studio first | an id with no hyphen |
| List the voices | conversation next | `context` contains `Conversational` |
| List the voices | the marked row | the current `voice`, compared without case (Google accepts `Kore` and `kore`) |
| Save | `language`, `name` | the list entry for the id sent; the window never sends them |
| Save | the file | written to a temporary file beside it, then renamed over it |
| Session | voice and accent | `voice_name` and `speech_config.language_code` from the choice (Pipecat `Settings.voice` and `Settings.language`) |
| Session | the prompt | `persona_for(choice.language)` |
| History | `session.voice` | the choice's `voice` |
| Disconnected | the voice line | `engine_error` code `gemini_voice`: `classify_engine_error` matches "no matching speaker voice" (Google closes with 1007), after the quota and key checks |

**Key invariants**:
- The window never sends Gemini anything about voices and never writes the choice itself; the bot is the only writer of `voice.json`.
- A voice is saved only if Google's list holds it, together with that entry's language.
- The accent sent to Gemini is always one of the four locales: Live does not reject a wrong one.
- A talk never fails because of `voice.json`, and Start never waits for the voice list.
- The choice is fixed for the length of a talk, rollovers and reconnects included.

**Security model**: single user, local only. The three routes sit behind the existing guard. The key stays in the bot and goes to Google in a header over TLS. The saved file and the log line hold a voice id and a locale, nothing personal.

**Configuration required**: no new key or environment variable. `gemini_voice` in `config.toml` stays as the default, and its check (`parse_voice`) widens from letters only to the id rule above. `Config` gains `voice_path` (default beside the history file).

**Critical test scenarios**:
- Happy path: pick a British voice, talk, ask where Sam lives, quit, reopen, talk again, verifies **AC-1**, **AC-2**, **AC-3**, **AC-5**
- Default: delete `voice.json`, talk, verifies **AC-4**
- No list: internet off, open the voice screen, Try again after it is back, verifies **AC-7**
- Rejected voice: write `nosuchvoice` into `voice.json`, press Start, verifies **AC-8**
- Bad file: write `{` into `voice.json`, press Start, verifies **AC-9**
- Pure logic in pytest: `parse_choice`, `language_for`, the choice order, `parse_voices` (skips and order), `persona_for`, the widened voice check, `classify_engine_error` with the captured 1007 sample, verifies **AC-2**, **AC-4**, **AC-5**, **AC-8**, **AC-9**

## What this needs from onboarding (feature 11)

Feature 11 is built first (the confirmed build order), and changes the setup screens and perhaps who writes `config.toml`. This design needs little from it:
- Onboarding still ends in the window's Ready state. The voice button appears there and in Disconnected, on no onboarding or setup screen.
- Nothing from `config.toml`. The pick lives in `voice.json`. If onboarding stops writing `gemini_voice`, the bot's own default (`Kore`) applies.
- Shared files, kept small: the picker is new files (`VoicePicker.tsx`, `voices.ts`, `voices.py`). `App.tsx` gets one `picking` state, one footer button, and two lines in the key handler; `server.py` three routes and `PUT` in CORS; `botLink.ts` three calls. Build this after feature 11 merges, and rebase onto its `App.tsx`.
- If onboarding wants a voice step after all, it reuses `VoicePicker`; this spec adds none.

## Build plan

Skateboard: after the first milestone you can already change Sam by editing one file.

1. **The chosen voice reaches Gemini.** Add `voices.py` (the choice type, `parse_choice`, `load_choice`, `language_for`, the choice order), `Config.voice_path`, the widened `parse_voice` (update `test_voice_letters_only`), `persona_for`, voice and language through `gemini_service()`, `session_meta()`, and the log line, and the `gemini_voice` engine code with its sample in `bot/tests/data/engine_errors.json` and its window line. Satisfies **AC-2**, **AC-4**, **AC-5**, **AC-8**, **AC-9**
2. **The bot lists and saves.** The voice list call with its memory cache (success only, one call at a time), `parse_voices`, `save_choice`, the three routes, `PUT` in CORS. Pytest with a stubbed Google call. Satisfies **AC-1**, **AC-3**, **AC-7**, **AC-11**
3. **The design in Paper** ("English Skills · App UI"): the voice button in Ready and Disconnected, the voice screen, its loading and no list states, and both at 360 × 480. Satisfies **AC-1**, **AC-10**
4. **The window picker.** `voices.ts` (types, label, filters), `botLink.ts` calls, `VoicePicker.tsx`, the button and `picking` state in `App.tsx`, focus and keys, `docs/design.md`. Satisfies **AC-1**, **AC-2**, **AC-6**, **AC-7**, **AC-10**

## Consequences

**Positive**:
- You practice with four accents, each from voices recorded with it.
- The choice is independent of setup and of the app's start.
- A voice Google withdraws becomes a plain line with a way out, not "Gemini closed the session".

**Negative / tradeoffs**:
- Most voices are named like "Tutor 1" or "Concierge 3", and you cannot hear one before talking to it. You choose by gender, pitch, and Google's description.
- 217 American voices is a long list to scroll.
- The voice list API is in Beta and may change shape. If it breaks, the current voice keeps working and only changing it stops.
- Each voice may talk at its own speed. Gemini has no speed setting, so a pick can be faster or slower than `Kore`.
- How strong and natural each accent sounds was not judged: only that the voices connect and speak. Verify leaves that to your ear.
- With a pick saved, editing `gemini_voice` in `config.toml` changes nothing until you delete `voice.json`.
- The window now has a second screen.

**Neutral**:
- `scripts/probe/run` talks with your chosen voice.
- `GET /v1beta/voices` generates no text or audio; whether it counts against a free tier limit is not documented.

## Stale specs and rules

- **Spec 0004**: the fixed `en-US`, the letters only voice check, and the `engine_error` codes change here.
- **Spec 0005**: AC-1's "the `system_instruction` is `PERSONA_V5`" and the `Kore` voice now describe the default only.
- **Spec 0006**: "Settings (voice, scenario defaults) → stay in `config.toml`" no longer holds for the voice; `session.voice` is the chosen voice, not `Config.gemini_voice`.
- **AGENTS.md** (for `/sync`): the Network rule names the Live session and the model check as the only calls; add the voice list.
- **`docs/design.md`**: the voice button and the voice screen, with milestone 4.

## Follow-up

- [ ] A preview button, if choosing blind proves annoying.
- [ ] More accents, once Google documents them for Live and your ear confirms them.
- [ ] Feature 7 (scenarios): a scenario's role prompt must keep `persona_for`'s home, or say its own.

## Rationale

See [rationale.md](rationale.md).
