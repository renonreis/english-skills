# 0001. Rationale: local voice pipeline behind a thin Tauri window

## Context

You want a macOS app, only for yourself, to practice spoken English with a tutor that answers by voice in real time. It must run fully local and offline on an Apple M4 with 16 GB of RAM, on which Ollama, uv, Node, pnpm, Rust, and Swift are already installed.

A live voice conversation has hard forces. Latency: a pause much longer than a second and a half stops feeling like a conversation. Echo: with speakers on, the microphone hears the tutor's own voice, and without echo cancellation the tutor interrupts itself. Turn taking: a learner pauses mid sentence to find a word, so a naive silence timer cuts them off. Memory: speech recognition, a chat model, and speech synthesis all have to fit beside the rest of the Mac's work.

The inspiration is the live mode of `PurpleDoubleD/locally-uncensored`, which proves the shape works on a desktop. It is AGPL licensed, so this project reuses the same open libraries and ideas, never its code.

## Options considered

### Option 1: Pipecat bot over local WebRTC, inside a Tauri 2 window

A Python Pipecat pipeline (Silero VAD, Smart Turn v3, MLX Whisper, Ollama, Kokoro) talks to a React page in a Tauri window through Pipecat's SmallWebRTC transport. The window spawns and stops the bot.

**Pros**:
- Every pipeline stage is a ready Pipecat service, including barge in and Smart Turn.
- The web view owns the audio devices, so browser echo cancellation applies.
- Tiny native window; WebRTC brings Opus and a jitter buffer.

**Cons**:
- WKWebView echo cancellation is unverified and may fail.
- Two runtimes (Python and Rust/TypeScript) to maintain.

### Option 2: Pipecat bot over WebSocket, inside a Tauri 2 window (the locally-uncensored shape)

Same bot, but raw PCM audio and protobuf frames over a WebSocket.

**Pros**:
- Proven in a shipped desktop app; simpler to debug than WebRTC.

**Cons**:
- No jitter buffer or Opus; the client handles playback timing.
- Not the default client/server path in current Pipecat docs.

### Option 3: Pipecat bot inside an Electron window

Same bot, Chromium window instead of WKWebView.

**Pros**:
- Chromium's echo cancellation is well known and reliable.

**Cons**:
- An app of roughly 150 MB for what is a single small window.

### Option 4: Native Swift app

`AVAudioEngine` with voice processing (macOS echo cancellation), on device speech recognition, Ollama, and a local TTS, no Python.

**Pros**:
- Smallest and most native; system grade echo cancellation.

**Cons**:
- Turn detection, barge in, and speaking early all have to be written from scratch, which is most of the hard work.

## Rationale

Option 1 wins because the hard parts of a live conversation (turn taking, barge in, streaming each stage into the next) are exactly what Pipecat already solves, and the latency and memory forces are met by choosing Apple Silicon friendly pieces: Whisper on MLX uses the M4 GPU, a 4B chat model in Ollama answers quickly, and Kokoro is small enough to run on the CPU beside them. WebRTC over WebSocket was chosen because it is Pipecat's default client and server path, with the most documentation and client support; on loopback its jitter buffer brings little, so if WebRTC fails to connect inside WKWebView the WebSocket transport is the planned fallback.

Tauri over Electron trades a known echo cancellation for a much smaller app. That bet is made consciously: the echo spike runs first, and the agreed fallback is headphones, which is acceptable for a single user. A native Swift app would be the right call for a product shipped to others, but it would mean rebuilding what Pipecat already gives, so it is not worth it for a personal tool.

You lead the bot from the window (spawn at launch, health check, stop at quit) instead of a separate terminal command, so using the app is one click, while still not packaging Python, which only matters if the app is ever shared.

## References

**Project sources**:
- `docs/scope/scope.md`: product intent, Skateboard approach, Alpha workflow, offline requirement.
- The live mode of `PurpleDoubleD/locally-uncensored` (read 2026-12-02): Pipecat pipeline with Silero VAD `stop_secs=0.2`, Smart Turn, Whisper, Pocket TTS, webview owned audio for echo cancellation. Ideas only; AGPL code not reused.

**Practices & standards**:
- Stream every stage into the next (speak before the full reply is written) to keep voice latency low.
- Keep audio capture where the platform's echo cancellation lives.
- Boring, proven local tooling over custom audio code.

**Links** (web verified during the landscape check):
- pipecat-ai on PyPI: https://pypi.org/project/pipecat-ai/
- Pipecat SmallWebRTC transport: https://docs.pipecat.ai/server/services/transport/small-webrtc
- Pipecat Whisper STT (MLX): https://docs.pipecat.ai/api-reference/server/services/stt/whisper.md
- Ollama releases: https://github.com/ollama/ollama/releases
- Tauri releases: https://github.com/tauri-apps/tauri/releases
