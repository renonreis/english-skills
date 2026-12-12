# English Skills

A small macOS app for practicing spoken English with a friendly tutor. You talk; the tutor answers out loud and, when you make a mistake, repeats your idea back the right way.

A Python voice bot (Pipecat) sends your voice to Google's Gemini Live, which hears you, answers, and speaks, behind a small Tauri window that owns the microphone and speaker. It needs the internet and a Gemini API key; on the free tier Google may use what you say to improve its products. Design: [spec 0001](docs/specs/0001-stack-architecture/index.md) and [spec 0004](docs/specs/0004-gemini-live-engine/index.md).

## Run it

You need macOS on Apple Silicon, [uv](https://docs.astral.sh/uv/), Rust, pnpm, and a Gemini API key from [Google AI Studio](https://aistudio.google.com/apikey).

1. Run the one time setup.

   ```bash
   scripts/setup
   ```

2. Build and open the app:

   ```bash
   (cd app && pnpm install) && scripts/build-app
   open "app/src-tauri/target/debug/bundle/macos/English Skills.app"
   ```

   `scripts/build-app` signs the app so that a rebuild keeps the microphone permission.

3. The first time, the window asks for the microphone, then for your API key, which it stores in your Keychain (`scripts/setup --key` replaces it from the terminal). Once it says "Ready", press Start talking and say hello.

Logs live in `~/Library/Logs/english-skills/`; the key never appears in them (`scripts/check-key-not-logged` checks). The model, the voice, and how to change them are in [bot/models.md](bot/models.md).

## Credits

- Voice engine: [Gemini Live](https://ai.google.dev/gemini-api/docs/live) by Google.
- Voice pipeline: [Pipecat](https://github.com/pipecat-ai/pipecat).
- The idea of a live voice mode came from [locally-uncensored](https://github.com/PurpleDoubleD/locally-uncensored); no code was copied from it.
