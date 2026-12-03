# English Skills

A small macOS app for practicing spoken English with a friendly tutor, fully offline. You talk; the tutor answers out loud and, when you make a mistake, repeats your idea back the right way.

Everything runs on your Mac: a Python voice bot (Pipecat) listens, thinks, and speaks, behind a small Tauri window that owns the microphone and speaker. Design: [spec 0001](docs/specs/0001-stack-architecture/index.md).

## Run it

You need macOS on Apple Silicon, [uv](https://docs.astral.sh/uv/), [Ollama](https://ollama.com) 0.40.9 or newer (the tutor's voice runs on it), Rust, and pnpm.

1. Install Ollama, then run the one time setup (downloads about 9 GB of models). You do not need to keep Ollama running: the app starts its own private Ollama server and stops it when you quit. If you set up before the tutor's voice moved to Phonon (2026-12-03), run setup again once: it pulls the voice and records the engines in the app's config.

   ```bash
   scripts/setup
   ```

2. Build and open the app:

   ```bash
   cd app && pnpm install && pnpm tauri build --debug
   open "src-tauri/target/debug/bundle/macos/English Skills.app"
   ```

3. Wait for "Ready", press Start talking, and say hello.

Logs live in `~/Library/Logs/english-skills/`. The models and how to switch them are in [bot/models.md](bot/models.md).

## Credits

- Speech to text: Parakeet TDT 0.6B v2 by NVIDIA, CC-BY-4.0 ([model card](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v2)), through [parakeet-mlx](https://github.com/senstella/parakeet-mlx).
- Text to speech: Phonon 31M English and its English voices by Gradium, Apache 2.0 ([model](https://huggingface.co/gradium/phonon-31m-en)), served by Ollama (`phonon:latest`). Fallback: [Kokoro](https://huggingface.co/hexgrad/Kokoro-82M) through kokoro-onnx.
- Voice pipeline: [Pipecat](https://github.com/pipecat-ai/pipecat).
- The idea of a live voice mode came from [locally-uncensored](https://github.com/PurpleDoubleD/locally-uncensored); no code was copied from it.
