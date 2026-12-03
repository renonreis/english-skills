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

## Speech model spike (2026-12-03)

### Context

The budget revision left one lever for the 1.5 s goal: a voice that plays while it generates. The engineer also asked for something that feels like a live voice assistant (one model that hears and speaks, with no separate chat model). Ollama 0.40 added speech models, and its library now carries two candidates that run on the private server the bot already owns. The pass bar was set before measuring: an end to end model replaces the cascade (Parakeet, chat model, Kokoro) only if it recasts at least 8 of 10 seeded mistakes, keeps the median at or under 1.5 s, and still gives a transcript of the learner's words. Only Apache licensed checkpoints were allowed. Every number below was measured on the M4 with a load average between 2.5 and 3.3, on the engineer's own Ollama (0.40.13).

### Evidence: Phonon against Kokoro

Same sentence ("Oh, you went to the park yesterday? That sounds lovely. What did you do there?", 15 words), median of 3 to 5:

| Voice | Whole reply synthesized | While the chat model generates | Plays before it finishes | Memory |
|---|---|---|---|---|
| Kokoro (`af_heart`, CPU) | 0.97 s | slower (0.65 to 0.68 s for 8 words, earlier revision) | no | part of the bot |
| Phonon (`phonon:latest`, voice `default`, GPU) | 0.12 s | 0.28 s (worst 0.29 s) | yes, streamed PCM | runner 274 to 348 MB over 60 replies, no upward trend |

Shorter inputs were faster still (5 and 6 words: 0.05 to 0.09 s for 2 s of audio). Five voices were saved as samples and the engineer picked Freya by ear.

### Evidence: LFM3-Audio-2B (`lfm3-audio:2b`, 2.1B, nvfp4, MLX runner)

How Ollama 0.40.13 exposes it, checked by logging the CLI's requests through a local proxy: audio goes in through the chat API (base64 WAV in a message's `images` field) and text comes out; speech comes out only through `/v1/audio/speech` from text. `ollama run --voice` with this model reads the prompt aloud; it does not chat by voice. The interleaved voice to voice mode the model card describes is not reachable through Ollama's API today, so "end to end" here means audio in, text out, then a separate voice. Loaded size 2.6 GB; first text 0.12 s after the audio is sent (median of 10, warm), against 0.49 s for the current chat model on the transcript plus about 0.17 s for Parakeet. Its own transcription endpoint gave the learner's words in 0.23 s, but changed two of ten ("I am agree" became "I agree", "twenty five" became "25").

Recasts, same system prompt for both models, 10 sentences spoken with the macOS voice Samantha:

| Mistake | LFM3-Audio-2B | Current chat model (`qwen3.5:4b-q4_K_M`) |
|---|---|---|
| Yesterday I go to the park | echoed corrected ("went") | ignored |
| I am living here since two years | echoed uncorrected | partial ("you have been here") |
| She don't like coffee | asked "Is that correct?" | ignored |
| I have twenty five years old | echoed uncorrected | recast ("you are twenty five") |
| We discussed about the project | echoed uncorrected | avoided the phrase |
| I didn't went to work | echoed corrected | recast |
| My brother is more tall than me | echoed uncorrected | corrected out loud |
| I am agree with you | echoed corrected | ignored |
| There is many people | echoed corrected | corrected out loud |
| I need to do a decision | echoed corrected ("decide") | ignored |
| **Correct form present** | **5 of 10**, by repeating the learner's sentence | **3 natural recasts**, 5 if out loud corrections count |

### Options considered

- **Phonon replaces Kokoro, Kokoro stays as fallback (chosen)**: removes synthesis from the critical path, flat memory, runs on the server the bot already owns. Con: a second runner and a weeks old Ollama feature; two TTS paths to keep alive.
- **Phonon only, drop Kokoro**: one less dependency. Con: no way back without a code change if an Ollama upgrade breaks speech.
- **Keep Kokoro**: no change. Con: the 1.5 s goal stays out of reach.
- **LFM3-Audio-2B in place of Parakeet and the chat model**: about 0.5 s sooner to first text and one model less. Con: 5 of 10 recasts against a bar of 8, mostly by parroting the sentence; no voice to voice mode through Ollama; a second call for the transcript, which also changes some mistakes. Rejected for now; retested after the prompt work of feature 5.
- **Moshi, Qwen2.5-Omni, MiniCPM-o**: not measured. Moshi is truly full duplex but takes no tutor persona; the Omni models are larger (about 6 to 8 GB for 7B at 4 bit) and their speech output on MLX is unverified. Not worth a download while a 2 GB candidate in the existing server failed on correction quality rather than speed.

### Rationale

The cascade's slow parts were Kokoro (CPU, nothing plays until a chunk is done) and the chat model; Phonon removes the first at almost no memory cost and inside the process tree the bot already manages, so the change is small and the fallback is one variable. The end to end model looked like the live assistant the engineer asked for, but its speed came with worse corrections, which are the product. The spike also showed that the current chat model misses most recasts with today's prompt; that is a conversation design problem for feature 5, recorded there with the same 10 sentences as its check, and the end to end model gets a fair second look once that prompt exists. The voice comes from `phonon:latest` (the 31M English checkpoint plus Gradium's 40 voice pack, Apache 2.0 per its license layer); `phonon:31m-en` turned out to carry only the `default` voice, found during the build (2026-12-03), so setup checks the license after each pull instead of pinning that tag.

## Turn end revision (2026-12-03)

### Context

`/check verify` of this spec measured 11 turns of the engineer's own voice in the app. Ten met the budget; one took 3.74 s against the 2.5 s ceiling. Its line showed the transcript at +0.14 s but the turn end at +3.02 s, so nothing in the pipeline was slow: the turn itself ended late. `/debug` traced it to Smart Turn, and the fix is a spec decision (which turns the budget covers), not a code bug. The same run found that the `Turn timing` line had no transcript text, so the "your mistake is kept" check could not be read from it; that was a logging gap, fixed in code (commit 8c52aa6).

### Evidence: the held turn is Smart Turn's designed wait

- Pipecat 1.17 builds `TurnAnalyzerUserTurnStopStrategy(LocalSmartTurnAnalyzerV3())` when the bot gives no stop strategy, and `SmartTurnParams.stop_secs` defaults to `STOP_SECS = 3` (`pipecat/audio/turn/smart_turn/base_smart_turn.py`). When Smart Turn judges the audio unfinished, the turn ends only after 3000 ms of silence.
- Reproduced at `LOG_LEVEL=DEBUG` with Kokoro sentences that end in a filler ("I think that, um,", "My favorite food is, uh..."): the log shows `EndOfTurnState.INCOMPLETE`, then `End of Turn complete due to stop_secs. Silence in ms: 3000.0`. Those turns took 3.64, 3.66, 3.75 and 4.02 s from the start of silence (the engineer's own was 3.74 s), with the reply 0.44 to 0.82 s after the turn end.
- A held turn has a deterministic marker: at each pause Smart Turn pushes a `MetricsFrame` with `TurnMetricsData(is_complete=...)` through the user aggregator, and the silence wait pushes none, so a turn whose last prediction said unfinished ended on the wait. With Parakeet the gap shows it too (turn end about 2.9 s after the transcript), but not with Whisper: its transcripts are not finalized, so its finished turns end on the 2.5 s transcript timer and a gap rule would call them held (found by the cross check of this revision). Corrected in the Smart Turn wait revision: Whisper's transcripts are finalized and its finished turns end at about 1.1 s; the prediction rule never depended on this claim.
- Smart Turn is not stable on borderline audio: the same Kokoro clip ("...and then,") was judged complete in one run and unfinished in the next.

### Options considered

- **A. Keep the 3 s wait; the budget counts finished turns, held turns have their own bound (chosen)**: the learner is never cut off while looking for a word. Held turns are counted and bounded (the same 2.5 s ceiling once the wait is taken out, about 4 s in all) instead of failing the ceiling. Con: a finished sentence that Smart Turn misjudges waits about 4 s, and the budget alone no longer shows a rise in held turns (the held count does).
- **B. Lower `stop_secs` (for example 1.0 to 1.5 s) so every turn fits the 2.5 s ceiling**: one rule for every turn, and misjudged sentences cost less. Con: any pause longer than the new wait ends the turn while the learner is still searching for a word, which is exactly what learners do most and the reason Smart Turn is in the stack; the tutor would then answer half a sentence.

### Rationale

The latency budget exists to keep the pipeline fast; a held turn is not the pipeline being slow, it is the tutor choosing to wait, and for a language learner that patience matters more than a second saved. Measuring held turns apart keeps both promises honest: finished turns still answer to the 2.0 s and 2.5 s budget, and held turns to the same ceiling once the wait is taken out, so the fallback voice is judged by one standard (a fixed 1.0 s bound after the turn end, the first draft, was stricter than the budget itself and would have failed Kokoro). The wait is set in code so a Pipecat upgrade cannot change it silently. Two follow ups keep the cost visible: counting how often a finished sentence gets held (from the heard text now on the timing line), which reopens option B if it passes 2 in 10, and a "still listening" cue in feature 5 so the 3 s reads as patience.

## Context checkpoint fix (2026-12-03)

### Context

The AC-7 run (11 minutes, 32 synthetic voice turns through the probe client, the whole pipeline) stayed under 9 GB (4.66 GB at most), but the private `llama-server` grew about 50 MB every turn, 1.12 to 2.64 GB, and swap rose 0.55 GB, with the RAM prompt cache still off. `/debug` traced it.

### Evidence

- Qwen 3.5 is a hybrid model (recurrent layers next to attention). A recurrent state cannot be rolled back, so llama.cpp saves a copy of it, a context checkpoint, to reuse the prompt prefix on the next turn: the runner logs `created context checkpoint N of 32 (... size = 50.251 MiB)`, two per turn (end of the prompt and end of the reply), up to 32 per slot (`--ctx-checkpoints`, env `LLAMA_ARG_CTX_CHECKPOINTS`). The growth did not depend on the tokens each turn added, and it stopped at the cap.
- A turn restores only the newest checkpoint at the end of the previous prompt; the one after the reply does not match, because the chat template renders the reply again.
- Chat only, 32 turns with growing history, the bot's own server settings, first text measured by the client (two runs each where shown):

| Checkpoints | `llama-server` | First text, median |
|---|---|---|
| 32 (default) | 1105 to 2635 MB | 0.40 s, 0.67 s |
| 4 | 1105 to 1207 MB | 0.40 s, 0.42 s |
| 2 | 1105 to 1176 MB | 0.49 s, 0.30 s |
| 0 | 1055 to 1081 MB | 4.51 s (worst 8.87 s): the whole prompt every turn |

- Run to run noise in first text (0.3 to 0.7 s) is larger than any difference between 2, 4, and 32.
- Cancelled replies (half the sentence sent, cancelled after its first text, then the full sentence) at turns 10, 20, and 30 caused no full reprocessing at 2, 4, or 32.
- Voice run with the cap at 4: runner 1.12 to 1.19 GB, total 3.08 to 3.17 GB, swap fell 0.12 GB, finished turns median 0.98 s, and the bot log shows `Ollama runner context checkpoints are capped`.

### Options considered

- **Cap at 4 (chosen)**: flat at about 1.2 GB, same first text, room for two cancelled replies in a row.
- **Cap at 2**: also flat and passed the cancelled reply test, with less room.
- **Keep the default of 32**: 1.6 GB more after 32 turns, which pushes a 16 GB Mac into swap.
- **No checkpoints (0)**: the flattest, but every turn processes the whole prompt again, seconds per turn by turn 30.

### Rationale

The checkpoints are what keep the chat model fast on a long conversation, so they stay; only the newest one is used, so keeping 32 costs 1.6 GB for nothing. Four keeps the speed, flattens the runner, and leaves a margin for barge in. Like the prompt cache, the setting only works as an environment variable on the server, and the bot checks that the runner reports it.

## Smart Turn wait revision (2026-12-03)

### Context

`/check verify` of the turn end revision measured your own voice in the app: three sessions, 19 turns, load average 2.8 to 3.7 at the start. The pipeline met the budget with room to spare: 12 finished turns, median 0.88 s and worst 1.06 s; the probe gave median 0.88 to 0.96 s and worst 1.17 to 1.19 s. But Smart Turn held 7 of the 19 turns, and the heard text shows that 6 of them were sentences you had finished: 6 of 18 finished sentences, past the 2 in 10 line the turn end revision set for coming back to the wait. Each of those took 3.7 to 3.9 s in all for an answer that was ready about 1 s after you stopped. The same run showed that the turn end revision was wrong about how Whisper ends a turn.

### Evidence

- Held turns of your voice (heard text, then the time from the start of your silence to the first audio): "Oh I'm good." 3.66 s; "I should run the end. Full stack." 3.76 s; "It's okay. I'm looking for Some new jobs" 3.76 s; "I found some o someone send send uh my May he resume it so? Waiting for the answer." 3.75 s; "I don't know why I think it's India. 10 more applications Uh for n so what? Until so now nothing So I don't know." 3.90 s; "No, I don't try it just yet." 3.67 s; and one open sentence, "I work in with uh software. development so", 3.78 s. With the wait taken out they took 0.78 to 1.03 s.
- Smart Turn also judged two open sentences complete, so the tutor answered at once: "I'm looking for" and "The". The wait plays no part in those.
- Smart Turn's wait is a silence count that starts at the VAD stop and starts over when the VAD reports speech again: `TurnAnalyzerUserTurnStopStrategy` passes the VAD speaking state to `append_audio`, which resets `_silence_ms` on speech (Pipecat 1.17). A pause in the middle of a sentence ends the turn only when it lasts the whole wait.
- The user aggregator broadcasts each VAD event as two frames, one upstream and one downstream (`broadcast_frame`), so an observer that counts VAD events has to take one direction (found by the cross check of this revision).
- How long your pauses inside a sentence are is not in the log: the timing line counts from the last VAD stop only. Several held lines join more than one segment ("It's okay. I'm looking for…", "…India. 10 more applications…"), so you did pause and go on, but not for how long.
- Whisper: Pipecat 1.17's `SegmentedSTTService.push_frame` marks every segment's transcript final unless you spoke again before it arrived, and the MLX Whisper service is a segmented service. The probe showed `stt_final +1.11s` with the turn ending at the same moment, on the finished line. The prediction rule for the held tag stays right; only the reason given against a timing rule was wrong.

### Options considered

- **A. Keep 3.0 s and rely on feature 5's "still listening" cue**: the most patient; any pause under 3 s is safe. Con: about 1 in 3 of your finished sentences waits about 3.7 to 3.9 s, and a cue explains a wait without shortening it.
- **B. 2.0 s, and log the pauses you resume after (chosen)**: misjudged sentences wait about 2.6 to 2.9 s, and a pause under 2 s is still allowed. Con: a pause of 2 s or more mid sentence now cuts you off, and how often your pauses get that long has not been measured; the log closes that gap in the next session, though only for pauses you resumed: a pause that ended the turn shows only in the heard text.
- **C. 1.5 s**: misjudged sentences wait about 2.2 to 2.4 s. Con: a learner's search for a word often passes 1.5 s, so the tutor would answer half sentences more often, the very failure Smart Turn is in the stack to prevent.
- **D. A newer Smart Turn model, or an end of turn check that also reads the transcript**: could cut both kinds of misjudgment. Con: no newer model ships with Pipecat 1.17, and Parakeet ends a segment with a period even mid sentence ("software. development so"), so punctuation alone is not a reliable signal; it is real design work, kept as a follow up.

### Rationale

The wait trades two failures: answering half a sentence (the wait too short) against making you wait for nothing (too long). Your own voice moved the evidence: at 3 s the second failure hit a third of your finished sentences, while nothing measured shows that your pauses need 3 s. 2.0 s takes a second off every misjudged turn and still covers a long pause, and logging the pauses you resume after turns the next voice session into the measurement that says whether 2.0 s is safe (raise it to 2.5 s if a pause comes within 0.5 s of the wait). The budget moves to 1.5 s and 2.0 s because the latency update said it would once the default engines reached it, and they did with about 0.6 s to spare. The fallback engines keep the earlier budget: Whisper alone takes about 1.1 s and Kokoro measured a worst of 2.45 s, and a fallback exists to keep the tutor working, not to be fast.

## Smart Turn wait raise (2026-12-03)

### Context

`/check verify` of the Smart Turn wait revision ran the 2.0 s wait with your voice: one session, 6 turns (5 finished, 1 held), load average 2.7 at the start. The budget held with room to spare: median 0.90 s, worst 0.94 s, and the held turn 0.99 s with the wait taken out (2.81 s in all). But the new `longest pause` field caught what the revision was built to catch: in "we were watching a presentation about um … Uh checking", you stopped 1.91 s to find a word and spoke again 0.09 s before the wait would have ended the turn. The Smart Turn wait revision wrote the rule for this: a pause within 0.5 s of the wait raises it to 2.5 s.

### Evidence

- The line: `Turn timing (held): stt_final +0.16s, turn_end +1.98s, …, bot_speaking +2.61s; longest pause 1.91s (1 resumed)`. With the default VAD settings the logged pause equals your real silence. Another turn resumed after 0.36 s.
- "Now is a presentation. about how a security": Smart Turn judged it complete at once (`turn_end +0.15s`) and the tutor answered; you confirmed it cut you off. The wait plays no part there; it is the open sentence case (Follow-up).
- Parakeet heard "hacking" as "checking", "marketing people" as "Martin people", and "bug hunting" as "buggy hunting" (you confirmed the words).
- About 10 sentences gave 6 turns: a sentence you add after a turn ends, before the tutor speaks, joins the next line's heard text, so 10 finished turns asked for about 15 sentences.

### Options considered

- **A. 2.5 s (chosen)**: the step the Smart Turn wait revision committed to. A misjudged finished sentence waits about 3.1 to 3.4 s; a pause up to 2.5 s is safe. Con: half a second more on every misjudged turn, and one near miss is thin evidence.
- **B. Keep 2.0 s and rely on feature 5's "still listening" cue**: finished sentences stay quick. Con: a cue does not stop a cut, and your word searches already reach 2 s.
- **C. 3.0 s, Pipecat's default**: the safest against cuts. Con: the cost that started the Smart Turn wait revision (6 of 18 finished sentences held, each waiting 3.7 to 3.9 s).

### Rationale

Being cut off while you look for a word is the failure Smart Turn is in the stack to prevent, and one session already showed a pause 0.09 s from the wait, so the wait takes the half second the earlier revision set aside. You chose to stop there: if a pause comes near 2.5 s again, one number has run out of room (3 s was measured too slow on finished sentences), and the next step is option D of the Smart Turn wait revision, a better end of turn signal. The voice check now asks for at least 10 turns of any kind with at least 3 word searches instead of 10 finished turns: what this change can break is the wait, and the finished turn latency already has three sessions of your voice behind it.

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
- Ollama library, Phonon (tags, licenses, Apple Silicon only): https://ollama.com/library/phonon
- Ollama library, LFM3-Audio: https://ollama.com/library/lfm3-audio
- Ollama speech guide (`/v1/audio/speech`, streamed PCM at 24 kHz): https://docs.ollama.com/capabilities/speech
- Ollama OpenAI compatibility (speech and transcription fields): https://docs.ollama.com/api/openai-compatibility
