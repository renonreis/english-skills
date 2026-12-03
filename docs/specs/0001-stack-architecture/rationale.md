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

## Latency update (2026-12-02)

### Context

The scaffold reached 2.5 to 3.5 s from the end of speech to the first audio, against a 1.5 s budget (after `/debug` fixed turns that ended before the transcript arrived). Per turn: VAD silence 0.2 s, Whisper turbo about 1.1 s (it always encodes a 30 s window, so short clips cost the same), first chat text 0.3 s, then the whole first sentence plus Kokoro 1.0 to 2.0 s. The engineer chose to measure STT candidates before deciding, to speak at the first comma with Kokoro, and to keep 1.5 s as the target with 2.0 s as the ceiling.

### Evidence: speech to text on the M4

15 clips: five learner sentences with typical Brazilian mistakes ("Yesterday I go", "She don't like", "I have twenty five years", "People is", "explain me"), each spoken by Kokoro in a native voice (`am_michael`) and two Portuguese voices speaking English (`pm_alex`, `pf_dora`). Exact means the words match the reference, mistakes included; the only misses were "three" written as "3".

| Engine | Median per clip | Max | Exact | GPU memory (weights + cache) | Notes |
|---|---|---|---|---|---|
| Whisper large-v3-turbo q4 (MLX) | 1.11 s | 1.15 s | 14/15 | 0.47 + 0.81 GB | today's engine |
| Parakeet TDT 0.6B v2 (`parakeet-mlx`, bf16) | 0.16 s | 0.29 s | 14/15 | 1.28 + 1.14 GB | 4.6 GB on disk; 0.26 s for 10 s of speech, 0.66 s for 30 s, 1.0 s for 45 s |
| Moonshine medium streaming (ONNX, CPU) | 0.28 s | 0.36 s | 10/15 | CPU | dropped "heavy", wrote "higher" for "heavy" |

### Evidence: text to speech

| Measure | Result |
|---|---|
| Kokoro, CPU, "Oh, you went to the park," | 0.40 s for 1.5 s of audio |
| Kokoro, CPU, the full sentence | 1.02 s for 4.0 s of audio |
| Kokoro, CoreML provider | no faster than CPU (CoreML takes 1038 of 2256 graph nodes) |

### Options considered

- **Parakeet TDT 0.6B v2 (chosen)**: seven times faster than Whisper turbo with the same accuracy, and it keeps learner mistakes. Costs: English only, 0.8 GB more GPU memory, a 4.6 GB download, a small custom STT service (Pipecat's Parakeet service calls NVIDIA's hosted API, not a local model), and CC-BY-4.0 credit.
- **Keep Whisper turbo**: best known accent handling, but its 1.1 s alone leaves no room for the 1.5 s target. Kept as the `STT_ENGINE=whisper` fallback.
- **Moonshine medium**: built into Pipecat and on the CPU, but it changed words in 2 of 15 clips. A tutor that mishears you corrects the wrong thing.
- **Pocket TTS (streaming)**: starts audio while synthesizing and is what locally-uncensored uses, but it brings PyTorch and a different voice; the comma rule with Kokoro already brings the first audio near 0.4 s.
- **Kokoro on CoreML**: measured, no gain.
- **Relax the target to 2.0 s**: kept as the ceiling, not the goal.

### Rationale

Transcription was the only stage over budget by itself, and Parakeet removes almost all of it without losing the learner's mistakes, which the product needs to recast them. Speaking at the first comma was already in this spec; the scaffold missed it. Together the planned split is about 1.3 s. The accent check used synthetic voices, so your own voice is the last check, with Whisper one env var away.

## Memory and first chunk fix (2026-12-02)

### Context

After the latency update the probe still showed turns of 2.1 to 3.0 s, and Ollama's model runner grew with every conversation (4.1 to 6.0 GB over 3 sessions, 11 GB once), which threatens AC-7. `/debug` measured both before this decision. Repro scripts lived in the session scratch folder (`klen.py`, `kst.py`, `ollama_req.py`, `ollama_mem.py`, `prompt_ab.py`, `ttft.py`); the method is recorded below so it can be run again.

### Evidence: Kokoro is not slower inside the bot

Kokoro's first audio, timed inside the bot and alone, for chunks of similar length. Inside the bot the first audio equals Kokoro's own compute time, so nothing waits on the event loop.

| First chunk | Alone | Inside the bot |
|---|---|---|
| 5 words ("Oh, that sounds like fun!") | 0.46 s | 0.43 s |
| 7 words, ends at a comma | 0.48 s | 0.70 s |
| 14 words, no comma | 0.98 s | 1.17 s |
| 19 words | 1.49 s | (not seen) |

Ruled out, one at a time: Silero running (0.54 s against 0.57 s alone), Parakeet loaded (0.58 s), Ollama generating at the same time (0.64 s, +12%), Smart Turn's threads right before (0.94 s against 0.91 s). Kokoro synthesizes the whole chunk before it plays any of it, about 65 ms per word. In the probe, the slowest turn was 0.48 s to first chat text, 0.49 s more to finish a long first sentence, then 1.17 s of Kokoro: 2.14 s.

### Evidence: the prompt does not shorten the first chunk

20 learner sentences, first chunk cut by the speaking early rule, `qwen3.5:4b`:

| Prompt | Median words | Max | Over 8 words | Meta text |
|---|---|---|---|---|
| Today's prompt | 6 | 18 | 3 of 20 | 1 of 20 |
| Plus "start with a short reaction and a comma, never add notes" | 5 | 11 | 4 of 20 | 2 of 20 |

### Evidence: memory of the chat model runner

Footprint of the runner process (`footprint -p`), requests sent straight to Ollama with the tutor prompt.

| Build and setting | 30 identical requests | 30 distinct requests | 6 sessions of 6 turns |
|---|---|---|---|
| `qwen3.5:4b` (MLX, nvfp4) | 4.06 to 4.37 GB, flat | 4.06 to 7.67 GB | 4.06 to 7.89 GB, linear |
| `qwen3.5:4b-q4_K_M` (GGUF, llama.cpp), defaults | | 1.06 to 1.22 GB, flat | 1.22 to 3.42 GB, linear (cap 8 GB) |
| `qwen3.5:4b-q4_K_M`, `LLAMA_ARG_CACHE_RAM=0` | | | 1.10 to 1.36 GB, flat after the first session |

Qwen 3.5 is a hybrid model (part of its layers keep a running state instead of a plain attention cache). Ollama 0.40.13's MLX runner saves a snapshot of that state for each distinct prompt and never drops one; it exposes no setting to limit it. Ollama runs GGUF models on llama.cpp's `llama-server`, whose RAM prompt cache (`--cache-ram`, default 8192 MiB) does the same up to 8 GB; it reads `LLAMA_ARG_CACHE_RAM` from its environment, and 0 turns it off. Unloading and reloading the MLX model takes 0.8 to 2.8 s.

### Evidence: chat latency, one 20 turn session

| Build | First text, turns 1 to 5 | Turns 16 to 20 | Worst | Stream speed |
|---|---|---|---|---|
| `qwen3.5:4b` (MLX) | 0.38 s | 0.36 s | 0.52 s | 27 chunks/s |
| `qwen3.5:4b-q4_K_M`, cache off | 0.51 s | 0.53 s | 0.78 s | 22 chunks/s |

### Options considered

- **First chunk, cap at 8 words (chosen)**: a hard limit on what Kokoro must synthesize before the first sound, independent of how the model phrases things. Con: the cut can land mid phrase.
- **First chunk, cap at 6 words**: about 0.1 s faster, but cuts more replies mid sentence.
- **First chunk, prompt the tutor to open with a reaction and a comma**: measured, no gain (table above).
- **Faster Kokoro (CoreML or MLX)**: CoreML was measured no faster in the latency update; the MLX port was not measured and needs a new dependency.
- **Memory, GGUF on llama.cpp with the RAM cache off (chosen)**: flat memory and a smaller runner. Cons: 0.13 s slower first text, and it depends on an environment variable reaching Ollama's internal runner.
- **Memory, keep MLX and unload between sessions**: keeps the faster model, but the growth inside one session (about 100 MB per turn) still breaks AC-7 after about 20 turns.
- **Memory, a model that is not hybrid**: not measured; a plain attention cache may behave better, but it changes the tutor's model and quality again.
- **Ollama, you set the variable on your own Ollama**: no new process to manage, but the app could not guarantee it and it would change your other apps that use that Ollama.
- **Ollama, the bot starts its own private server (chosen)**: the setting always holds, the app needs only Ollama installed, and the server stops with the app. Con: one more process tree to manage.
- **Ollama, the bot runs `llama-server` directly with `--cache-ram 0`**: no reliance on an environment variable passing through Ollama, and no second Ollama server. Cons: the bot must find the GGUF blob inside Ollama's store and pass the chat template and runner flags Ollama picks today, which is more internal detail than one environment variable.
- **Meta text, markdown filter now and prompt wording in feature 5 (chosen)**: removes the symbols that sound worst today without guessing at prompt wording that measured no better.

### Rationale

Both problems were measured before choosing. Turn latency depends on the length of the first chunk, not on anything slowing Kokoro, so a hard cap is the only lever that bounds it whatever the model writes. Memory growth comes from the runner's prompt cache, so the fix belongs where that cache lives: the GGUF runner can turn it off, the MLX runner cannot. Turning it off costs nothing measurable per turn (first text stays near 0.5 s through turn 20), because within one conversation the server still reuses its current context. The 0.13 s the GGUF build costs is paid out of what the cap saves. Owning the Ollama server is what makes the cache setting reliable; it also removes a manual step from using the app.

## Budget revision (2026-12-02)

### Context

With the memory fix built (GGUF model on the private Ollama, 8 word first chunk), the probe still missed the 1.5 s target, and the numbers swung widely with what else ran on the Mac. The spec's follow up said to measure the MTP build before changing anything else.

### Evidence: the probe with the fix built

| Run | Median | Worst | Machine |
|---|---|---|---|
| GGUF, 8 word cap, 3 sessions | 1.7 s (plus 0.2 s VAD: about 1.9 s) | 2.45 s | quiet |
| GGUF, single runs | 1.99 s and 4.27 s | 2.01 s and 4.69 s | the second under load |
| MTP build, single runs | 2.30 s and 2.41 s | 2.43 s and 3.02 s | moderate load |

Inside the bot, Kokoro took 0.77 to 0.90 s for an 8 word chunk (0.51 s alone). Alone, Kokoro was 0.51 s; while any chat model generated on the GPU it was 0.65 s (GGUF) or 0.68 s (MLX).

### Evidence: the MTP build is not faster

20 turn session on the main Ollama, two runs each, same machine state:

| Build | First text, turns 1 to 5 | Turns 16 to 20 | Stream speed |
|---|---|---|---|
| `qwen3.5:4b-q4_K_M` | 0.53 to 0.84 s | 0.75 to 0.79 s | 13 chunks/s |
| `qwen3.5:4b-mtp-q4_K_M` | 0.71 to 0.75 s | 0.77 to 0.78 s | 11 to 12 chunks/s |

### Evidence: Kokoro threads do not help under load

Measured with the machine busy (load average 16 on 10 cores, swap nearly full), median of 6:

| Kokoro session | Alone, 5 words | Alone, 8 words | Chat generating, 5 words | Chat generating, 8 words |
|---|---|---|---|---|
| Default (all cores) | 0.72 s | 0.82 s | 2.71 s | 3.87 s |
| 4 threads | 0.77 s | 0.89 s | 2.50 s | 5.66 s |
| 4 threads, no spinning | 0.74 s | 0.86 s | 2.01 s | 2.26 s |
| 2 threads | 1.01 s | 1.16 s | 2.52 s | 2.79 s |

No setting helps both alone and under load; the load itself dominates.

### Options considered

- **Revise the budget to 2.0 s median and 2.5 s ceiling, measured on a quiet Mac (chosen)**: matches what this stack does today and still feels like a conversation for a learner. Con: gives up the 1.5 s goal for Release 1.
- **Keep 1.5 s and 2.0 s**: the feature cannot be done until a bigger change lands (streaming TTS or a smaller model). Con: blocks verification on unmeasured work.
- **Keep 1.5 s, measured only on a quiet Mac**: still about 0.4 s short today.
- **First chunk cap 6 words (chosen)**: about 0.2 s less on long openings. Con: more mid phrase cuts. 5 words saves a little more but breaks most openings; 8 keeps prosody but costs the 0.2 s.
- **MTP build**: measured, no faster.
- **Kokoro thread settings**: measured, no consistent gain.
- **Smaller chat model (`qwen3.5:2b-q4_K_M`, 1.9 GB)**: likely faster and lighter on the GPU, but may recast mistakes less well; not measured, recorded as a follow-up.
- **Streaming TTS**: the only lever that removes synthesis from the critical path; a bigger change with new dependencies and its own memory cost; recorded as a spike.

### Rationale

Every remaining second is in stages that share the Mac's CPU and GPU with the rest of the system: Kokoro on the CPU, the chat model on the GPU, and whatever you have open. The cheap levers are measured and spent (MTP, threads) or taken (the cap down to 6). Reaching 1.5 s needs a different TTS design, which deserves its own measured spike rather than another tweak. Measuring on a quiet Mac, defined by a load average anyone can read, keeps the check repeatable.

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
- parakeet-mlx: https://github.com/senstella/parakeet-mlx
- Parakeet TDT 0.6B v2 model card (CC-BY-4.0, Open ASR average WER 6.05%): https://huggingface.co/nvidia/parakeet-tdt-0.6b-v2
- Parakeet TDT 0.6B v3 MLX weights: https://huggingface.co/mlx-community/parakeet-tdt-0.6b-v3
- Pipecat text to speech (text aggregation modes): https://docs.pipecat.ai/pipecat/learn/text-to-speech.md
- Ollama library, Qwen 3.5 tags (MLX, GGUF, and MTP builds): https://ollama.com/library/qwen3.5/tags
- llama.cpp host memory prompt cache (`--cache-ram`): https://github.com/ggml-org/llama.cpp/pull/16391
