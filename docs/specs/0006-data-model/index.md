# 0006. Session history in one SQLite file the bot writes

**Date**: 2026-12-09 (update 2026-12-12: Sam's words are read where the audio output pushes them, so a cut reply keeps only what had played; Gemini sends the text about 2 s ahead of the voice, and the first push of the frame kept words nobody heard)
**Status**: In Progress

## Summary

From the next build on, every talk is saved on your Mac as text: who said what, in what order, and when, in one small database file (`history.sqlite3`, a SQLite file, a single file database that Python reads and writes with no extra install). The bot writes it, because the bot already sees every word Gemini hears and says. The same file has room for the scenario a talk used and the feedback review, so live transcript, feedback, and history (features 6, 8, and 9) only add to it, never reshape it. Nothing is ever deleted on its own, nothing leaves the Mac, and no voice audio is kept.

## Requirements

**User stories**:
- As the learner, I want every talk saved as I have it, so the history and the feedback have my real sessions to work with once they are built.
- As the learner, I want only text kept, never my voice, and nothing to disappear unless I delete it.
- As the learner, I want a crash or a lost connection to keep the turns I already had.
- As the developer, I want one stable shape that later releases only add to, so no release has to rewrite saved talks.

**Acceptance criteria** (checked with pytest and with the commands in [verify.md](verify.md)):
- **AC-1 (a talk is saved)**: After a talk where you speak at least once and then press Stop, `history.sqlite3` holds one `session` row with `started_at`, `ended_at`, `end_reason` `stopped`, `scenario_id` `free_talk`, `scenario_name` `Free talk`, the `model`, `voice`, and `prompt` the talk used, and one `turn` row for Sam's greeting, each of your turns, and each of Sam's replies, ordered by `seq` in the order they started, each with `speaker`, `text`, and `at`.
- **AC-2 (late words stay with their turn)**: Your words that Gemini transcribes after Sam has started to answer are stored on your turn, not on the turn after it. pytest feeds the frames of such a turn and checks the stored text.
- **AC-3 (a cut reply)**: A reply you cut off is stored with `interrupted` 1 and only the text that had played before the cut; a reply that ran to its end has `interrupted` 0.
- **AC-4 (nothing said, nothing kept)**: A talk where you never say a word leaves no `session` row, and a turn of yours with no transcript text leaves no `turn` row.
- **AC-5 (Gemini ends the talk)**: A talk Gemini ends (spec 0004's `engine_error`) is saved with `end_reason` set to the same code the window gets (`internet`, `gemini_quota`, `gemini_key_invalid`, or `gemini_error`).
- **AC-6 (a crash keeps what was said)**: After the bot is killed in the middle of a talk (`kill -9`), every turn of yours already transcribed and every reply Sam finished is still in the file. On the next bot start, that open session gets `ended_at` set to its last turn's `at` and `end_reason` `lost`; an open session with no turn of yours is removed.
- **AC-7 (schema version)**: A new file is created at `PRAGMA user_version` 1 with the four tables of Feature design. A file at a higher `user_version` (written by a newer build) is never written to: the talk still works, `/health` reports `"history": "failed"`, and the log has one `History off:` error line naming the file and the version.
- **AC-8 (history off)**: With `HISTORY_PATH=off` the bot writes no file and `/health` reports `"history": "off"`; `scripts/probe/run` runs with it, so probe talks never reach your history. A `HISTORY_PATH` that is neither `off` nor an absolute path ending in `.sqlite3` makes the bot exit at start with a message naming both valid forms.
- **AC-9 (the read and delete side)**: pytest covers the store functions later features use: `list_sessions` returns newest first, a page at a time; `get_session` returns the session, its turns in order, and its feedback with items; `save_feedback` replaces any earlier feedback of that session; `delete_session` removes the session, its turns, and its feedback, leaving no other row behind.
- **AC-10 (private on disk)**: The folder `~/Library/Application Support/english-skills/` is mode 0700 and `history.sqlite3` is mode 0600; the file holds no API key, token, or audio; the bot makes no new outside call to save or read it.

## Decision

**Chosen option**: Option 1: One SQLite file, owned and written by the bot.

The bot saves each talk as text into `~/Library/Application Support/english-skills/history.sqlite3` through Python's built in `sqlite3`, as it happens, with a numbered schema that later releases only add to.

**Decided for you** (change any of these at review):
- Storage → SQLite through Python's built in `sqlite3`; why: four related tables with foreign keys, and deleting a session must take its turns and feedback with it in one step, which files would do by hand. Runner up: one JSON file per session.
- Who writes → the bot; why: it already sees every transcript and reply frame, and the window may close before a write ends. Runner up: the Rust shell through a Tauri SQL plugin, fed by the window.
- When it writes → each turn as it lands, not once at the end; why: a crash or a Gemini drop keeps everything said so far (AC-6). Runner up: one write when the talk ends.
- Writes off the event loop → one worker thread owns the connection and runs every call in order; why: the audio pipeline must never wait on the disk. Runner up: write on the event loop (each write is about a millisecond).
- Times → UTC text in ISO 8601 with milliseconds (`2026-12-09T14:03:22.123Z`); the window shows them in your local time; why: sorts as text, and SQLite has no date type. Runner up: Unix seconds as numbers.
- Session length → not stored, `ended_at` minus `started_at`; why: a stored copy goes stale. Runner up: a `duration_ms` column.
- Scenario → its id and its name copied onto the session, no table; why: you chose a fixed list in code, and the copied name keeps old sessions readable if a scenario is renamed or dropped. Runner up: only the id.
- Feedback → at most one per session, a new one replaces the old; why: feature 8 shows one review per talk. Runner up: keep every version.
- Feedback item `kind` → checked in code, not by a database `CHECK`; why: SQLite cannot change a `CHECK` without rebuilding the table, and feature 8 may add kinds. Runner up: a `CHECK`, as on `speaker`.
- Deleting → a real delete, with `PRAGMA secure_delete` on so the deleted text is overwritten in the file; why: soft deletes leave ghost rows, and you asked to keep only what you keep. Runner up: a trash with an undo.
- Schema changes → numbered migrations in code, applied at start, adding tables and columns only; why: the done line asks that later releases fit with no breaking change. Runner up: a migration library.
- History failures → never block a talk; the bot logs one `History off:` error and `/health` carries `history`; the window notice for it comes with feature 9; why: talking matters more than saving. Runner up: refuse to start a talk with history broken.
- Encryption → none beyond FileVault (macOS full disk encryption); why: the file holds only your own practice text, on your own Mac. Runner up: SQLCipher, which adds a native build dependency.
- Settings (voice, scenario defaults) → stay in `config.toml`, not in this file; why: the Rust shell already reads them before the bot starts. Runner up: a `setting` table.
- Probe talks → `scripts/probe/run` sets `HISTORY_PATH=off`; why: synthetic turns would fill your history. Runner up: a `probe` flag column.

## Rationale

See [rationale.md](rationale.md).

## Feature design

**Data model sketch** (schema version 1; every table `STRICT`):

| Table | Column | Type | Null | Notes |
|---|---|---|---|---|
| `session` | `id` | INTEGER | no | primary key |
| | `started_at` | TEXT | no | UTC ISO 8601, when the window's client was ready |
| | `ended_at` | TEXT | yes | null while the talk runs |
| | `end_reason` | TEXT | yes | `stopped`, `internet`, `gemini_quota`, `gemini_key_invalid`, `gemini_error`, or `lost`; null while the talk runs |
| | `scenario_id` | TEXT | no | `free_talk` until feature 7 |
| | `scenario_name` | TEXT | no | `Free talk` until feature 7; copied at start |
| | `model` | TEXT | no | `Config.gemini_model` |
| | `voice` | TEXT | no | `Config.gemini_voice` |
| | `prompt` | TEXT | no | `persona.PERSONA_ID` (`persona_v5`) |
| `turn` | `id` | INTEGER | no | primary key |
| | `session_id` | INTEGER | no | foreign key to `session.id`, `ON DELETE CASCADE` |
| | `seq` | INTEGER | no | order the turn started in, from 1; `UNIQUE (session_id, seq)`; gaps allowed |
| | `speaker` | TEXT | no | `CHECK (speaker IN ('learner', 'tutor'))` |
| | `text` | TEXT | no | Gemini's transcript (yours) or output text (Sam's), never empty |
| | `at` | TEXT | no | UTC ISO 8601, when the turn started |
| | `interrupted` | INTEGER | no | 1 when Sam was cut off, else 0; always 0 for `learner` |
| `feedback` | `session_id` | INTEGER | no | primary key and foreign key to `session.id`, `ON DELETE CASCADE` |
| | `created_at` | TEXT | no | UTC ISO 8601 |
| | `status` | TEXT | no | `ready`, `too_short`, or `failed`, checked in code |
| | `model` | TEXT | no | the model that wrote the review |
| `feedback_item` | `id` | INTEGER | no | primary key |
| | `session_id` | INTEGER | no | foreign key to `feedback.session_id`, `ON DELETE CASCADE` |
| | `seq` | INTEGER | no | order in the review, from 1; `UNIQUE (session_id, seq)` |
| | `kind` | TEXT | no | `mistake`, `phrase`, or `vocabulary`, checked in code |
| | `quote` | TEXT | yes | what you said |
| | `better` | TEXT | no | the better version, or the phrase or word |
| | `note` | TEXT | yes | one short line on why |
| | `turn_id` | INTEGER | yes | foreign key to `turn.id`, `ON DELETE SET NULL`: the turn quoted |

Relationships: `session` 1 to N `turn`; `session` 1 to 0..1 `feedback`; `feedback` 1 to N `feedback_item`; `feedback_item` N to 0..1 `turn`. Index: `session (started_at DESC, id DESC)` for the newest first list. A scenario is not a table: the list lives in code (feature 7), and this spec fixes only the default, `free_talk` / `Free talk`, as `history.FREE_TALK`.

Connection settings on every open: `PRAGMA foreign_keys = ON`, `journal_mode = WAL` (a write ahead log, so a crash cannot leave a half written row), `synchronous = NORMAL`, `secure_delete = ON`.

**State transitions** (a session):

- `open` (`ended_at` null) → `ended` (`ended_at` and `end_reason` set) at Stop, at app quit (the bot's shutdown), or when Gemini ends the talk.
- `open` → `ended` with `end_reason` `lost` at the next bot start, for a session the last run never closed.
- `open` or `ended` with no `learner` turn → removed (at the end of that talk, or at the next start).
- Any → removed by `delete_session`.

No other transition exists: an ended session is never reopened, and a turn is never edited after its talk ends.

**API surface** (Python, in `bot/src/tutor_bot/history.py`; no HTTP route in this spec: feature 9 adds the window's routes on top of these, behind the existing token guard):

| Function | Key inputs | Key outputs | Called by | Key errors |
|---|---|---|---|---|
| `open_history(path)` | `Path` | `History` or `HistoryFailure(reason)` | `__main__` at start | a newer `user_version`, a file SQLite cannot open, a folder it cannot create: a failure value, never a raise |
| `History.recover(now)` | UTC time | how many sessions were closed and removed | `__main__`, right after open | none expected |
| `History.start_session(meta)` | `SessionMeta(started_at, scenario_id, scenario_name, model, voice, prompt)` | session id | `SessionRecorder` at client ready | write errors are logged, the talk goes on |
| `History.add_turn(session_id, seq, speaker, text, at, interrupted)` | as named | turn id | `SessionRecorder` | as above |
| `History.append_learner_text(turn_id, text)` | turn id, more words | none | `SessionRecorder` on a later transcript | as above |
| `History.end_session(session_id, ended_at, reason)` | as named | none; removes the session if it has no `learner` turn | `SessionRecorder` at the end of the talk | as above |
| `History.list_sessions(limit=50, before=None)` | page size (1 to 200), keyset cursor `(started_at, id)` | `SessionSummary` list: id, started_at, ended_at, scenario_name, learner turn count, has feedback | feature 9 | a limit out of range raises `ValueError` (a caller bug) |
| `History.get_session(session_id)` | id | `SessionRecord` (session, turns by `seq`, feedback and items) or `None` | features 8 and 9 | unknown id: `None` |
| `History.save_feedback(session_id, feedback)` | `Feedback(created_at, status, model, items)` | none; replaces the earlier one in one transaction | feature 8 | unknown session: `False` |
| `History.delete_session(session_id)` | id | `True` when a row was removed | feature 9 | unknown id: `False` |

Every `History` method runs its SQL on one worker thread (`concurrent.futures.ThreadPoolExecutor(max_workers=1)`) and is awaited from the event loop with `asyncio.wrap_future`; the connection never leaves that thread. When history is off or failed, `SessionRecorder` is not added to the pipeline at all.

**`SessionRecorder` contract** (an observer beside `GeminiTurnLog`, in `bot/src/tutor_bot/history.py`; its decisions live in pure helpers): it watches the same frames, first push only.

- At `on_client_ready` (passed in from `run_session`): `start_session`, with `started_at` now and the meta from `Config`, `history.FREE_TALK`, and `persona.PERSONA_ID`.
- `UserStartedSpeakingFrame` (downstream): opens your turn in memory with the next `seq` and `at` now. No row yet.
- `TranscriptionFrame` with text: goes to your open turn, or, when none is open, to your last turn (the late words of AC-2). The first text inserts the row (`add_turn`); later text calls `append_learner_text`, joined with one space.
- `BotStartedSpeakingFrame` (downstream): opens Sam's turn in memory with the next `seq` and `at` now.
- `TTSTextFrame` with text, as pushed by the audio output (when it plays): added to Sam's open turn.
- `InterruptionFrame` (downstream) while Sam speaks: marks Sam's open turn interrupted.
- `BotStoppedSpeakingFrame` (downstream): writes Sam's turn (`add_turn`) when it has text, then closes it.
- The end of `run_session` (in a `finally`): writes Sam's open turn if it has text, then `end_session` with the reason: the code `EngineErrorWatch` sent if it ended the talk, else `stopped`.

**Value sourcing**:

| Action | Value produced | Source |
|---|---|---|
| Start a session | `started_at` | the bot's UTC clock at `on_client_ready` |
| Start a session | `scenario_id`, `scenario_name` | `history.FREE_TALK` until feature 7 passes the chosen one |
| Start a session | `model`, `voice` | `Config.gemini_model`, `Config.gemini_voice` |
| Start a session | `prompt` | `persona.PERSONA_ID`, a new constant beside `PERSONA_V5` |
| Save your turn | `text` | `TranscriptionFrame.text` (Gemini's input transcript), stripped, joined with spaces |
| Save your turn | `at` | the bot's UTC clock at your `UserStartedSpeakingFrame` |
| Save Sam's turn | `text` | `TTSTextFrame.text` (Gemini's output transcript) as pushed by the audio output, stripped, joined with spaces |
| Save Sam's turn | `at` | the bot's UTC clock at `BotStartedSpeakingFrame` |
| Save Sam's turn | `interrupted` | an `InterruptionFrame` while Sam's turn is open |
| Order turns | `seq` | a counter in `SessionRecorder`, taken when a turn starts |
| End a session | `ended_at` | the bot's UTC clock in `run_session`'s `finally` |
| End a session | `end_reason` | the `engine_error` code from `EngineErrorWatch` (spec 0004), else `stopped` |
| Recover at start | `ended_at`, `end_reason` | the open session's last `turn.at`; `lost` |
| List sessions | length | derived: `ended_at` minus `started_at` |
| List sessions | local date | derived by the window from `started_at` and the Mac's time zone (feature 9) |
| `/health` | `history` | `on` when `open_history` returned a `History`, `off` when `HISTORY_PATH=off`, `failed` on a `HistoryFailure` |
| Open the file | path | `Config.history_path` from `HISTORY_PATH`, default `~/Library/Application Support/english-skills/history.sqlite3` |

**Key invariants**:
- A saved session has at least one `learner` turn (removed at the end, or at the next start, otherwise).
- `seq` is unique and grows within a session; turns are always read ordered by `seq`.
- A `turn.text` is never empty; a `learner` turn always has `interrupted` 0.
- A session has at most one `feedback`; every `feedback_item` belongs to a `feedback`.
- `ended_at` and `end_reason` are both null or both set.
- Schema changes only add tables and columns; a column is never renamed, retyped, or dropped, and `user_version` only grows.
- The file is written only by the bot, through one connection on one thread.

**Security model**: one user, one Mac. The file sits in your Library folder with mode 0600 inside a folder with mode 0700, so other accounts on the Mac cannot read it. It holds only practice text and the model and voice names: no API key, no spawn token, no audio. No new route is added by this spec, so nothing outside the bot can read it yet; feature 9's routes sit behind the existing spawn token, loopback host, and Tauri origin guard. Deleting a session overwrites its text in the file (`secure_delete`). At rest it relies on FileVault. Gemini already receives everything you say (spec 0004, free tier); this file adds no new copy outside your Mac.

**Configuration required**:
- `HISTORY_PATH`: where the history file lives. Default `~/Library/Application Support/english-skills/history.sqlite3`; `off` turns saving off (the probe); any other value must be an absolute path ending in `.sqlite3`, or the bot exits at start naming the two valid forms. Read and checked in `config.py` into `Config.history_path: Path | None`.

**Critical test scenarios**:
- Happy path: a 3 turn talk in the app, then Stop, leaves one session and 7 turns (greeting plus 3 of yours and 3 replies) in order, verifies **AC-1**.
- Late words: a transcript that arrives after `BotStartedSpeakingFrame` lands on your turn, verifies **AC-2**.
- Barge in: cutting Sam off stores a shorter reply with `interrupted` 1, verifies **AC-3**.
- Silent talk: Start then Stop with no words leaves no session, verifies **AC-4**.
- Engine end: a simulated `engine_error` (`internet`) ends the session with that reason, verifies **AC-5**.
- Crash: `kill -9` on the bot mid talk, then a new start, closes the session as `lost` with its turns kept, verifies **AC-6**.
- Newer file: `PRAGMA user_version = 2` on the file, then a start: no write, `"history": "failed"`, one error line, verifies **AC-7**.
- Off and bad path: `HISTORY_PATH=off` writes nothing; `HISTORY_PATH=history.db` exits at start, verifies **AC-8**.
- Store functions: list, get, save feedback twice, delete, verifies **AC-9**.
- Permissions: `stat` shows 0700 and 0600, and the file has no key text, verifies **AC-10**.

## Build plan

Skateboard: the first milestone is already a usable whole (every talk saved and readable with `sqlite3`); the next ones make it safe and checkable. One migration (schema version 1) covers the whole model, since every table is small and later features depend on all of it.

1. **The store, schema 1, and its tests.** New `bot/src/tutor_bot/history.py`: `MIGRATIONS` (a tuple of SQL scripts, index 0 is version 1 with the four tables and the index), `open_history` (folder 0700, file 0600, pragmas, version check, migrations in one transaction each), the worker thread, and every function in the API table; pure helpers for rows and the page cursor. New `bot/tests/test_history.py` on a `tmp_path` file. Satisfies **AC-7**, **AC-9**, **AC-10**.
2. **Config, health, and the probe.** `HISTORY_PATH` in `config.py` (parse and check, `Config.history_path`), `.env.example`, `__main__` opens history and runs `recover` before the server starts, `/health` gets `history` (`readiness.health_body` and its callers), `scripts/probe/run` exports `HISTORY_PATH=off`; tests in `test_config.py` and `test_readiness.py`. Satisfies **AC-6** (recover), **AC-7**, **AC-8**.
3. **Record each talk.** `SessionRecorder` and its pure helpers in `history.py`; `persona.PERSONA_ID`; `run_session` takes the `History` (or `None`), adds the recorder to the observers, starts the session in `on_client_ready`, and ends it in a `finally` with the reason from `EngineErrorWatch` (which keeps the code it sent). pytest feeds frame sequences for a plain turn, late words, a barge in, a silent talk, and an engine end. Satisfies **AC-1**, **AC-2**, **AC-3**, **AC-4**, **AC-5**, **AC-6**.
4. **Verify in the app.** Walk [verify.md](verify.md) in the built debug app. Satisfies **AC-1** to **AC-10**.

## Consequences

**Positive**:
- Every talk from the next build on is kept, so features 8 and 9 start with real sessions instead of an empty list.
- Features 6, 7, 8, and 9 add to one known shape: 7 fills `scenario_*`, 8 writes `feedback`, 9 reads and deletes.
- A crash or a Gemini drop loses at most the reply Sam was speaking.
- No new dependency: `sqlite3` ships with Python, and you can open the file with the `sqlite3` command to look.

**Negative / tradeoffs**:
- Your words are stored as Gemini transcribed them, and Gemini sometimes fixes your mistakes while transcribing (spec 0004 saw "I made" for "I make"). Feedback built on this text will miss some mistakes, and without audio there is no way to transcribe a saved talk again.
- Only the bot reads the file, so feature 9's history screen needs the bot running (it always is while the app is open) and new HTTP routes.
- A history failure only shows in the log and `/health` until feature 9 adds a window notice, so a broken history could go unnoticed for a while.
- Late words that Gemini sends after your next turn has already started land on that next turn (they belong to the last turn of yours when they arrive); Gemini flushes within about 0.5 s, so this should be rare.
- Release 1 no longer keeps nothing: talks are on disk from the next build, before any screen shows them.

**Neutral**:
- `persona.PERSONA_ID` is a new constant that feature 5 keeps in step with the prompt.
- The file grows a few KB per talk; years of practice stay in the low MB, so no cleanup job is needed.
- The scope's feature 3 moves to in progress; build order stays as the scope header sets it, but this one is cheap enough to build any time.

## Follow-up

- [x] Feature 9 (history, spec 0012, which says it on the History screen): add the window's routes on these functions (`GET /api/sessions`, `GET /api/sessions/{id}`, `DELETE /api/sessions/{id}`) and a window notice when `/health` says `history` is `failed`.
- [ ] Feature 8 (feedback): decide the review's items and the minimum talk length for `too_short`, and whether the Gemini transcript is good enough to find your mistakes (it fixes some while transcribing); storing audio would need a new spec.
- [ ] Feature 7 (scenarios): keep the scenario list in code and pass the chosen `(id, name)` to `start_session` instead of `FREE_TALK`.
- [ ] Feature 6 (live transcript): it can show the same turns `SessionRecorder` builds; reuse its pure helpers rather than a second rule for which turn late words belong to.
