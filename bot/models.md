# Models

Exact ids the bot uses by default (spec 0001). Change them with the env vars in `.env.example`; `scripts/setup` downloads them.

| Role | Id | Size | Where it comes from | Env var |
|---|---|---|---|---|
| Speech to text (default) | `mlx-community/parakeet-tdt-0.6b-v2` | 4.6 GB on disk, about 1.3 GB in GPU memory | Hugging Face, runs on the GPU through `parakeet-mlx` (bf16) | `STT_ENGINE=parakeet`, `PARAKEET_REPO` |
| Speech to text (fallback) | `mlx-community/whisper-large-v3-turbo-q4` | 464 MB | Hugging Face, runs on the GPU through MLX; setup downloads it only when selected | `STT_ENGINE=whisper`, `WHISPER_REPO` |
| Chat | `qwen3.5:4b-q4_K_M` (GGUF) | 3.3 GB on disk | Ollama's llama.cpp runner, in the bot's private Ollama server with the RAM prompt cache off; called with `reasoning_effort: "none"` (thinking off) | `LLM_MODEL` |
| Text to speech (default) | `phonon:latest` (Gradium Phonon 31M English plus its English voice pack), voice `Freya` | 112 MB on disk, about 0.2 to 0.35 GB loaded | Ollama (0.40.9 or newer, Apple Silicon), in the bot's private Ollama server next to the chat model, streamed through `/v1/audio/speech` | `TTS_ENGINE=phonon`, `TTS_MODEL`, `TTS_VOICE` |
| Text to speech (fallback) | Kokoro v1.0 ONNX, voice `af_heart` | 310 MB + 27 MB voices | GitHub `thewh1teagle/kokoro-onnx`, cached in `~/.cache/pipecat/kokoro-onnx`; setup downloads it only when selected | `TTS_ENGINE=kokoro`, `TTS_VOICE` |
| Voice activity | Silero VAD | bundled | inside `pipecat-ai` | `VAD_*` |
| Turn end | Smart Turn v3 (`smart-turn-v3.2-cpu`) | bundled | inside `pipecat-ai` | none |

## Why Qwen 3.5 4B and not Gemma 4 E4B

Spec 0001 named Gemma 4 E4B (thought to be about 3 GB) with Qwen 3.5 4B as the fallback. On Ollama, `gemma4:e4b` is about 9.6 GB because it carries its audio and vision encoders, which breaks the memory ceiling (AC-7) on a 16 GB Mac. The engineer chose the fallback on 2026-12-02.

Qwen 3.5 thinks before answering by default: 11 s for a five word reply, versus 0.44 s with `reasoning_effort: "none"` (measured 2026-12-02 on the M4).

## Why the GGUF build and not the MLX one (spec 0001, memory fix)

Ollama's MLX runner keeps a snapshot of Qwen 3.5's running state for every distinct prompt and never frees it: about 100 MB per turn, 4.1 to 7.9 GB over 6 short sessions (measured 2026-12-02). The GGUF build runs on llama.cpp, whose RAM prompt cache can be turned off with `LLAMA_ARG_CACHE_RAM=0`; then the runner stayed at 1.36 GB. It answers about 0.13 s later (0.51 s first text against 0.38 s). The bot starts its own Ollama server so that setting always holds. After upgrading from the MLX build, run `scripts/setup` again once, so `config.toml` names the new model.

## Why Parakeet and not Whisper (spec 0001, latency update)

Whisper large-v3-turbo always encodes a 30 s window, so every turn cost about 1.1 s before the tutor could start. Parakeet TDT 0.6B v2 transcribed the same learner sentences in 0.16 s (median, M4) with the same accuracy, and kept the learner's mistakes ("I go", "she don't") so the tutor can recast them. It is English only. If it mishears you, set `STT_ENGINE=whisper` and run `scripts/setup`.

## Why Phonon and not Kokoro (spec 0001, speech model spike)

Kokoro synthesizes a whole chunk on the CPU before any of it plays: 0.97 s for a 15 word reply, slower while the chat model generates. Phonon runs on the GPU inside the bot's private Ollama and streams as it generates: the same reply took 0.12 s alone and 0.28 s while the chat model generated, and its runner stayed flat over 60 replies (measured 2026-12-03 on the M4). Freya is only in `phonon:latest` (`phonon:31m-en` is the same checkpoint with just the `default` voice). The 40M checkpoints are noncommercial, so `scripts/setup` stops if the pulled tag's license is not Apache 2.0. Freya was picked by ear among five voices; `ollama show phonon:latest` lists all 40. To go back to Kokoro, run `TTS_ENGINE=kokoro scripts/setup`.

## Credits

Phonon 31M English is by Gradium, released under Apache 2.0 (https://huggingface.co/gradium/phonon-31m-en). Parakeet TDT 0.6B v2 is by NVIDIA, released under CC-BY-4.0 (https://huggingface.co/nvidia/parakeet-tdt-0.6b-v2). The MLX conversion is by the mlx-community, and `parakeet-mlx` (Apache-2.0) is by senstella.
