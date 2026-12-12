# 0009. Rationale: choosing Sam's voice and accent

## Context

Sam has spoken with `Kore` since spec 0004, with `language` fixed to `en-US` in the code. `gemini_voice` in `config.toml` can change the voice, which means knowing a voice name, editing a file, and opening the app again. Feature 12 asks for a list in the window, a pick that the next talk uses, and a choice that survives a restart.

Forces: you are a learner who wants to hear more than one English; the window is small (360 × 480 at its smallest) and has no settings screen; the free tier counts every Live session; `scripts/setup` rewrites `config.toml` on each run; and onboarding (feature 11) is being designed at the same time and touches the same screen and file.

## What Google offers (checked 2026-12-12)

From Google's documentation:
- `gemini-4-live` takes "over 2,000 preset voices", listed with `GET /v1beta/voices?type=prebuilt` ([Live capabilities, Change voice and language](https://aistudio.google.com/docs/live-api/capabilities#change-voice-and-language); [Gemini 4 Live](https://aistudio.google.com/docs/models/gemini-4-live)). Custom replicated voices need a paid Tier 3 project, and designed voices are not supported.
- `speech_config.language_code` takes a BCP-47 locale "to control voice language and accent conditioning", with `en-US`, `en-GB`, `en-AU`, `en-IN`, `en-NG`, and `en-SG` named for English. Omitted, preset voices default to `en-US`, "which can override accent instructions in your prompt" (same page). So the accent cannot be asked for in the prompt alone.
- The list filters by `language_code`, `accent`, `gender`, `pitch`, `type`, and more; returns up to 1,000 per page; and each voice has `id`, `display_name`, `language_code`, `region_code`, `accent`, `gender`, `pitch`, `persona`, `context`, and `description` ([Voices, list](https://aistudio.google.com/api-reference/voices/list-voices)). The API is in Beta.
- 30 featured "studio" voices, `Kore` among them ([Speech generation, voices](https://aistudio.google.com/docs/speech-generation#voices)).

Measured with your key, read only calls and one word Live turns:
- 2,150 preset voices, 770 of them English in ten locales: `en-US` 217, `en-IN` 120, `en-GB` 117, `en-CA`, `en-IE`, and `en-ZA` 80 each, `en-AU` 44, `en-NZ` 27, `en-KE` 3, `en-PH` 2. There is no `en-NG` or `en-SG` voice.
- The four chosen locales: 498 voices, one page of about 200 KB in 0.3 s.
- The 30 studio voices have plain ids (`kore`); all are `en-US`, "General American". Every other id looks like `en-gb-tutor-1`, which today's letters only check in `config.py` rejects.
- Library voices connect and speak on Live: `en-gb-tutor-1` with `en-GB` and with `en-US`, `en-in-tutor-1` with `en-IN`. `Kore` and `kore` both work.
- An unknown voice closes the socket with 1007, "No matching speaker voice found for name: nosuchvoice and language: en-US". An unknown `language_code` (`en-ZZ`) is accepted with no error.
- What the accents sound like was not judged.

## Options considered

### Option 1: Voices by accent from Google's list, the pick kept by the bot (chosen)

The bot fetches the preset voices for four accents; you filter by accent and gender and choose one; its `language_code` goes with it; the pick is saved in `voice.json`.

**Pros**:
- Each accent comes from voices Google recorded with that accent.
- Matches "the window lists the preset voices".
- No file that setup or onboarding writes is touched.
- The list, its order, and the choice rule are Python, so pytest covers them.

**Cons**:
- A new outside call to a Beta API, three routes, and a second screen.
- Hundreds of voices with plain names and no preview.

### Option 2: The 30 studio voices, with a separate accent setting

A fixed list in code, plus six accents sent as `language_code` with any of the voices.

**Pros**:
- Smallest build: no list call, short named list, two small controls.
- You can keep `Kore` and change only her accent.

**Cons**:
- All 30 are General American. "Conditioning" an American voice into British English is promised by one sentence of documentation and was not heard; if it is weak, the accent choice does nothing.
- Only 30 of the preset voices are offered.

### Option 3: The whole catalog with search and filters

All 2,150 voices, every language, with search, accent, gender, pitch, and persona filters.

**Pros**:
- Nothing Google offers is hidden.

**Cons**:
- This tutor is for English: most of the list is noise.
- A search screen is far more window than a voice pick needs.

### Where to keep the pick

| Place | For | Against |
|---|---|---|
| `voice.json`, written by the bot (chosen) | takes effect on the next talk; setup and onboarding never touch it; tested with pytest | one more file; departs from spec 0006 |
| `config.toml`, written by a Rust command | one settings file, as spec 0006 said | `scripts/setup` overwrites it (setup must change), onboarding is changing its handling, and the bot gets its values only at spawn |
| The window's `localStorage`, sent with each offer | no file, no route to save | the web view's storage is not a place you can see or repair; the rules would live in TypeScript, which has no test runner |

## Rationale

The feature is "voice and accent", and the evidence says an accent is a property of a voice in Google's catalog: every voice has one, and the featured 30 share one. Listing by accent therefore gives a real choice on both without relying on a conditioning effect nobody here has heard. Its cost, a long list of plainly named voices, is softened by the gender filter and by keeping the studio voices on top; a preview can follow if it is needed.

Four accents is the overlap of what Live documents and what the catalog has. Since Live silently accepts a locale it does not know, offering more would risk a choice that looks saved and does nothing.

The separate file follows from two facts in this repo: `scripts/setup` writes `config.toml` from scratch, and the Rust shell reads it only when it spawns the bot. A setting you change while the app runs does not fit either.
