# Models

Exact ids the bot uses by default (spec 0001). Change them with the env vars in `.env.example`; `scripts/setup` downloads them.

| Role | Id | Size | Where it comes from | Env var |
|---|---|---|---|---|
| Speech to text | `mlx-community/whisper-large-v3-turbo-q4` | 464 MB | Hugging Face, runs on the GPU through MLX | `WHISPER_REPO` |
| Chat | `qwen3.5:4b` | 4.0 GB on disk | Ollama, called with `reasoning_effort: "none"` (thinking off) | `LLM_MODEL` |
| Text to speech | Kokoro v1.0 ONNX, voice `af_heart` | 310 MB + 27 MB voices | GitHub `thewh1teagle/kokoro-onnx`, cached in `~/.cache/pipecat/kokoro-onnx` | `TTS_VOICE` |
| Voice activity | Silero VAD | bundled | inside `pipecat-ai` | `VAD_*` |
| Turn end | Smart Turn v3 (`smart-turn-v3.2-cpu`) | bundled | inside `pipecat-ai` | none |

## Why Qwen 3.5 4B and not Gemma 4 E4B

Spec 0001 named Gemma 4 E4B (thought to be about 3 GB) with Qwen 3.5 4B as the fallback. On Ollama, `gemma4:e4b` is about 9.6 GB because it carries its audio and vision encoders, which breaks the memory ceiling (AC-7) on a 16 GB Mac. The engineer chose the fallback on 2026-12-02.

Qwen 3.5 thinks before answering by default: 11 s for a five word reply, versus 0.44 s with `reasoning_effort: "none"` (measured 2026-12-02 on the M4).
