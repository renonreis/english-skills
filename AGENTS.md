# English Skills

A macOS only English tutor you talk to out loud: a Python voice bot behind a small Tauri window, with the conversation on Google's Gemini Live, so it needs the internet. Design: [spec 0004](docs/specs/0004-gemini-live-engine/index.md) for the engine, [spec 0001](docs/specs/0001-stack-architecture/index.md) for the window, the bot process, and the link between them (its local speech and chat models are gone).

## Stack

- **Language / Runtime**: Python 3.12 (bot, pinned by uv), TypeScript ~6.0 strict (window UI), Rust 2024 (window shell)
- **Framework**: Pipecat 1.17 voice pipeline on FastAPI and uvicorn; Tauri 2 window with React 19 on Vite 8
- **Key dependencies**: Gemini Live (`gemini-4-live`, through Pipecat's `google` extra; it hears, decides the turns, answers, and speaks), Pipecat SmallWebRTC client and transport, SQLite for the session history ([spec 0006](docs/specs/0006-data-model/index.md)), the macOS Keychain for the API key
- **Package manager**: uv (`bot/`), pnpm (`app/`), cargo (`app/src-tauri/`)

## Build approach

**Skateboard**: ship the smallest usable tutor first, then grow it release by release.

## Commands

```bash
# Install: the bot venv, the app's config.toml, the window's packages. The app asks for your Gemini
# API key when first opened; scripts/setup --key stores or replaces it from the terminal
scripts/setup && (cd app && pnpm install)
# Build and open the debug app (it spawns the bot; logs in ~/Library/Logs/english-skills/).
# build-app signs it so a rebuild keeps the microphone permission (spec 0008), and installs it in
# /Applications so Spotlight and launchers list it
scripts/build-app && open "/Applications/English Skills.app"
# Lint, format, and types (the pre-commit hooks; install them once with `uvx pre-commit install`)
uvx pre-commit run --all-files
# Test (CI runs these plus the window build and clippy on every push)
(cd bot && .venv/bin/pytest)
# Against real Gemini, with your key and its quota
scripts/probe/run              # app closed: synthetic voice turns and a latency summary
scripts/check-key-not-logged   # after talks: the API key is in no bot log
```

## Specs

Stored in `docs/specs/`. Format: `docs/specs/NNNN-title.md`, or `docs/specs/NNNN-title/index.md` with `rationale.md` and `verify.md` beside it.

## Rules

- Functional by default: logic (parsing, timing, text rules, config checks) lives in pure functions; I/O (audio, HTTP, processes, files) stays at the edges and is explicit. Pipecat processors, services, and observers are classes by framework contract: keep each thin, its state private, and its decisions in pure helpers you can test without a pipeline.
- No shared mutable state: module level names are constants, and settings come from the one frozen `Config` that `config.load()` builds at start.
- Fail early on config: every env value is parsed and range checked in `bot/src/tutor_bot/config.py` at start; a bad value exits with a message naming the valid range or choices.
- One error pattern: expected failures are values, not crashes. The bot reports them on `/health` as `status`, `missing`, and a `fix` command, and the window shows them; Rust commands return `Result<_, String>`. Exceptions are for bugs: log them, never swallow them in silence.
- Types: TypeScript strict as `app/tsconfig.json` sets it; Python type hints on public functions, checked by pyright in basic mode.
- Docstrings: every public module, class, and function in `bot/` and `scripts/` says what it does and why; TS and Rust exports get a one line doc comment.
- Layout: keep the scaffold. `bot/src/tutor_bot/` (voice pipeline), `app/src/` (React UI), `app/src-tauri/src/` (Rust shell), `scripts/` (setup, the app build, latency probes, the key log check), `docs/` (scope and specs). No new top level folder without a spec.
- Tests: pytest covers the bot's pure logic in `bot/tests/`; anything that needs the real app or a voice is proven by `/check verify` against the spec's `verify.md`.
- Network: the bot listens on `127.0.0.1` behind the spawn token. Google's Gemini is the only outside service (the Live session, the end of talk review in `review.py`, the model check in `readiness.py`, and the voice list in `voices.py`); never add a call to another one. The session history stays on this Mac, as text, with no audio.
- Secrets: the Gemini API key lives only in the Keychain. Never put it in an environment variable, a file, a process argument, or a log.

## Tooling

Chosen by /audit, installed by `/develop tooling`: Ruff (lint and format) and pyright basic for Python; Biome (lint and format) and `tsc --noEmit` for TypeScript; rustfmt for Rust, with clippy in CI; pre-commit run through `uvx pre-commit` for lint, format, and types; pytest for the bot; GitHub Actions on push, on an Ubuntu runner.

## Git

- integration: on
- branch prefix: feat/ (fix/ for bugs, docs/ for docs only changes)
- commit: per-milestone
- autonomy: full
- message: one plain imperative sentence, no type prefix, plus the agent's Co-Authored-By trailer

## Agent skills

- [gemini-live-api-dev](.claude/skills/gemini-live-api-dev/): `google-gemini/gemini-skills`, the Gemini Live API, its sessions, and its SDKs
- [init](.claude/skills/init/): `pipecat-ai/skills`, scaffolding and wiring a Pipecat bot
- [ollama](.claude/skills/ollama/): `balloob/llm-skills`, the Ollama API and model management (left from the local stack; nothing uses Ollama now)
- [tauri-v2](.claude/skills/tauri-v2/): `nodnarbnitram/claude-code-extensions`, Tauri 2 config, Rust commands, IPC, capabilities
- [uv](.claude/skills/uv/): `astral-sh/agent-plugins`, uv projects, dependencies, and scripts
- [vite](.claude/skills/vite/): `antfu/skills`, Vite 8 config, plugins, and the Rolldown migration

Declined: Agent Skills for GitHub Actions (`wshobson/agents`), Biome (`paulrberg/agent-skills`), Ruff (`laurigates/claude-plugins`), pyright, pytest, pre-commit · MCP servers: none (Tauri MCP and Ollama MCP offered and deferred, not declined)

## Context files

<!-- Nested AGENTS.md files are listed here as they are created -->

_Drafted by /audit from the repo, worth a quick human pass. Edit freely: once a line stops matching this draft, later runs treat it as curated and will flag rather than overwrite it._
