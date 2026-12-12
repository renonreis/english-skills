# Model

The tutor runs on one cloud model (spec 0004): Google's Gemini Live hears you, answers, and speaks. Nothing runs on your Mac but the bot process and the window.

| Setting | Value | Where it is set |
|---|---|---|
| Model | `gemini-4-live` | `gemini_model` in `config.toml` (`GEMINI_MODEL`); it must start with `gemini-` |
| Voice | `Kore` | `gemini_voice` in `config.toml` (`GEMINI_VOICE`); letters only |
| Language | `en-US` | `GEMINI_LANGUAGE` in `gemini.py` |
| Thinking | `MINIMAL` | `GEMINI_THINKING_LEVEL` in `gemini.py`; move it to `LOW` if verify finds the recasts worse |
| Context compression | sliding window from 8,000 tokens | `GEMINI_CONTEXT_TRIGGER_TOKENS` (4,000 to 32,000) |
| Turn detection | Gemini's server VAD, Google's defaults | nothing local decides turns |
| API version | `v1beta` | the SDK default `v1` answers 404 on the Live socket |
| API key | macOS Keychain, service `english-skills`, account `gemini_api_key` | the app's first run, or `scripts/setup --key` |

## Free tier

On the free tier Google may use what you say to improve its products, and human reviewers may read it. The window says so before you talk. A free tier limit ends the talk with a plain line in the window, and `/health` reports `gemini_quota` for 60 s.

## Changing the model or the voice

Edit `gemini_model` or `gemini_voice` in `~/Library/Application Support/english-skills/config.toml` (or run `GEMINI_VOICE=Puck scripts/setup`), then quit and open the app again. A model your key cannot use shows as `gemini_model` in the window.

## Before spec 0004

The tutor used to run Parakeet (speech to text), Qwen 3.5 4B (chat), and Phonon (voice) on a private Ollama server, about 9 GB of models. That design is in [spec 0001](../docs/specs/0001-stack-architecture/index.md) and in git history. `scripts/setup` prints the commands that delete those models when they are still on disk.
