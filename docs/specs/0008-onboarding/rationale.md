# 0008. Rationale: first run in the window

## Context

Since the Gemini pivot (spec 0004) a new setup needs two things before a talk: the microphone and an API key. The key step lives in `scripts/setup`, which runs `security`'s hidden prompt in a terminal. The microphone is asked for only when you press Start, with no explanation, and macOS shows a text written for the old offline app ("Audio stays on this Mac").

The forces:
- **A secret crosses the window.** A key typed in a web view has to reach the Keychain without passing a log, a file, an argument list, or an environment variable.
- **Who owns the item matters.** macOS lets the program that created a Keychain item read it silently. The bot reads with `/usr/bin/security`, so an item created by the app itself would make macOS ask you to allow `security` to read it.
- **macOS owns the microphone answer.** It is kept per app signature. This Mac has no signing certificate, and a debug build is signed only by the linker, so each rebuild looks like a new app.
- **Nothing to test the window with.** The window has no test runner, so decisions belong in small pure functions, and whatever can be tested in Rust or Python should live there.

## Options considered

### Option 1: The shell reads the permission and stores the key; the window draws the steps

A Rust command asks macOS for the permission state without prompting; another writes the key into `security -i` on its input. The window shows the steps. The bot drops its cached check when told to.

**Pros**:
- The key goes window, shell, `security`: no network hop and no Python.
- The item is created by `security`, exactly as `scripts/setup` creates it, so the bot reads it as before.
- The window knows about the microphone before any talk, including a block made in System Settings.
- The command builder is pure and tested with `cargo test`.

**Cons**:
- A small macOS only piece in the shell (`objc2-av-foundation`, already in Tauri's dependency family).

### Option 2: The bot stores the key through a new route

The window posts the key to the bot on the loopback link and the bot runs `security`.

**Pros**:
- The logic sits beside the key reading, with pytest.

**Cons**:
- The key crosses an HTTP server that logs requests and holds the history; one careless log line would carry it.
- The bot gains a route that writes a secret, open to anything with the spawn token.

### Option 3: The app writes the Keychain itself with the Security framework

**Pros**:
- No child process.

**Cons**:
- The item would belong to the app, so the bot's `security` read makes macOS ask for your login password. With an ad hoc signed debug build, it would ask again after rebuilds.

### Option 4: Keep the terminal step and only explain it

**Pros**:
- No code touches the key.

**Cons**:
- It fails the scope's "Done when": the window must take the key.

## The rebuilt debug app

| Choice | Asked after a rebuild | Cost |
|---|---|---|
| Leave the linker signature | every time | none, but it breaks "never ask again" for the person who builds the app |
| Ad hoc signature with a requirement naming only the bundle identifier (chosen) | no | another app claiming that identifier would count as this one |
| A self signed certificate made by setup | no | setup would have to add a trusted certificate to your Keychain |
| An Apple developer certificate | no | a paid account |

## Rationale

Option 1 keeps the key on the shortest path and creates the Keychain item the same way setup did, so nothing about reading it changes. A check against macOS with a test service and a fake key showed that `security -i` takes the command on its input, reports a failed command in its exit status, and lets `security find-generic-password -w` read the item with no prompt.

For the permission, only macOS knows the current answer, so the app reads it instead of remembering it. The signature rule is the one change that makes "never ask again" true across rebuilds without asking you to create or buy a certificate, and its cost only matters to someone who can already run code on your Mac.

## References

**Project sources** (in this repo):
- spec 0004 (the Keychain item, the model check, the 5 s cache) · spec 0003 and `docs/design.md` (screen frame, Notice, TalkButton) · spec 0001 (spawn token, loopback)
- `scripts/setup` · `bot/src/tutor_bot/keychain.py` · `app/src/App.tsx`

**Practices**:
- Pass secrets to a child process on its input, never in its arguments.
- Ask for a system permission after saying why, at the moment it is needed.
