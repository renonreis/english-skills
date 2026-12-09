# 0006. Session history in one SQLite file the bot writes: rationale

## Context

The tutor keeps nothing today. Each talk with Sam lives only in the bot's memory and in the `Gemini turn:` log lines, which rotate away after 15 MB. Three later releases need past talks: the live transcript (feature 6) shows the turns, end of session feedback (feature 8) reviews them, and session history (feature 9) lists, opens, and deletes them. Practice scenarios (feature 7) add which role Sam played. If each of those releases invents its own storage, the second one has to reshape what the first one saved.

The forces are those of a single user desktop app. One person, one Mac, no account, no sync. The bot (Python, Pipecat) sees every frame of a talk: your transcript, Sam's output text, interruptions, and how a talk ends. The window (React in Tauri) may close at any moment, and the bot may be killed with the app. The audio pipeline is sensitive to stalls: anything that blocks the event loop delays Sam's voice. The project rules ask for pure functions for logic, one frozen `Config`, failures as values on `/health`, and no new outside service.

Two facts shape what is worth storing. Gemini's input transcript sometimes fixes your grammar as it transcribes (spec 0004 measured "I made" for "I make"), so the text is not a perfect record of your mistakes. And the free tier already sends your voice to Google; a local copy adds no new exposure outside the Mac, but voice audio on disk would be a new kind of personal data.

You settled four things in the design conversation: keep text only, no audio; keep every talk until you delete it; scenarios are a fixed list in the app's code; and start saving from the next build, so history and feedback begin with real data. You confirmed the four table model (session, turn, feedback, feedback item, with the scenario copied onto the session).

Not deciding now means feature 6 or 9 picks a store under the pressure of its own screen, and feature 8 finds no saved talks to review.

## Options considered

### Option 1: One SQLite file, owned and written by the bot

The bot opens `history.sqlite3` in the app's Application Support folder with Python's built in `sqlite3`, writes each turn as it lands from an observer beside the turn log, and exposes a small Python API that later features call (and that feature 9 wraps in HTTP routes).

**Pros**:
- The writer already has every value it needs, so no new channel carries transcripts anywhere.
- Foreign keys and cascades make "delete a session" one statement, and transactions make a crash leave whole rows only.
- No new dependency; the file opens with the `sqlite3` command for inspection.

**Cons**:
- The window can only read history through the bot, so feature 9 needs new routes.
- SQL schema changes need care: SQLite cannot alter a `CHECK` or drop a column cheaply, so the rules must stay additive.

### Option 2: One JSON file per session

The bot writes `sessions/<started_at>.json` with the session, its turns, and later its feedback, rewriting the file as the talk grows.

**Pros**:
- The simplest thing to read by eye or by any tool, and the window could read it straight from disk through Tauri's file API.
- Deleting a session is deleting a file.

**Cons**:
- Rewriting a growing file on every turn risks a half written file on a crash unless every write goes through a temporary file and a rename.
- Listing sessions means opening every file; paging and counts are code, not a query.
- Feedback items pointing at turns, and later queries across sessions (the deferred progress over time), become hand written joins.

### Option 3: SQLite owned by the Rust shell, fed by the window

The window, which already receives transcripts through the Pipecat client, sends each turn over Tauri IPC to Rust, which writes it with a Tauri SQL plugin.

**Pros**:
- History is readable while the bot is down, and feature 9's screen talks to Rust directly.
- The window sees exactly what it shows, which keeps the live transcript and the stored one alike.

**Cons**:
- A turn reaches disk only if the window is alive and the IPC call lands; closing the window mid reply loses it.
- The window would have to learn turn boundaries and interruptions the bot already knows, duplicating spec 0005's rules in TypeScript.
- A new Rust plugin and its capability set, against a bot that already has a built in database driver.

## Rationale

The bot is where the facts are. It already decides what a turn is, when Sam was cut off, and why a talk ended (specs 0004 and 0005); storing from there means one source of truth instead of a second copy of those rules in the window. That decides between Options 1 and 3: Option 3 would also make saving depend on the window surviving, the opposite of the crash safety a practice log needs.

Between SQLite and JSON files, the model you confirmed is relational: turns belong to sessions, feedback items point at turns, and deleting a session must take everything with it. SQLite gives that with foreign keys and one transaction per write, and with write ahead logging a killed bot leaves whole rows only. JSON files would need temporary file swaps for every turn and hand written listing and paging, which grows as feature 9 lands. SQLite is also boring in the right way: it ships with Python, needs no server, and the file can be opened with one command when something looks wrong.

The cost is that the window reads through the bot. That is acceptable because the bot runs for as long as the app is open (spec 0001), and feature 9 already needs the bot's token guarded HTTP surface for other things. Keeping schema changes additive, with a version number the bot refuses to go past, is what lets features 6 to 9 land without rewriting saved talks, which is this feature's done line.
