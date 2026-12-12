# 0010. Rationale: practice scenarios

## Context

Every talk today is free talk: one prompt (`PERSONA_V5`, spec 0005) and one greeting request. Feature 7 asks that you pick a scenario first, that Sam open in that role and stay in it, and that free talk stay the default.

Three things were already in place. Spec 0006 saves `scenario_id` and `scenario_name` on every session and left a follow up: keep the list in code and pass the chosen pair to `start_session`. The header has a mode tag that says `free talk`, which spec 0003 and `docs/design.md` reserved for this feature. And the offer that starts a talk is a plain HTTP request that both Pipecat libraries let carry extra data.

Two forces shape the design. `PERSONA_V5` tells Sam about their own life (an American who works in a bakery), which contradicts a part like a hiring manager. And the window is small (at least 360 × 480) while a voice picker (feature 12) is about to add a second choice before Start.

Onboarding (feature 11) and end of session feedback (feature 8) are being built in parallel and touch the same window, so this design adds a self contained block and changes no existing state or message.

## Options considered

### Option 1: The bot owns the scenarios; the window sends the chosen id with the offer (chosen)

A `scenarios.py` module holds name, part, and opening. `/health` lists id, name, and tag; the window draws them in a dropdown; the offer carries the id; the bot builds the prompt before the Gemini session opens.

**Pros**:
- One copy of the list, next to the prompts, testable with pytest.
- The window holds no prompt text and needs no change for a new scenario.
- The part is in the system instruction from the first moment, so Sam opens in it.

**Cons**:
- `/health` carries data that is not health.
- The prompt is now assembled from parts, not one constant.

### Option 2: One prompt for all, and the scenario only in the opening request

Keep `PERSONA_V5` as the system instruction and say "Let's practice a job interview, you are the interviewer" as the first request.

**Pros**:
- The smallest change: one string per scenario.

**Cons**:
- The bakery life stays and fights the part.
- A first message is weaker than the system instruction, and context compression (spec 0004) can drop old messages in a long talk while it keeps the system instruction, so Sam would drift out of the part.

### Option 3: Change the part in a running session

Let the picker work during a talk, updating the instruction mid session.

**Pros**:
- Switch scenes without Stop.

**Cons**:
- A new message path and mid session update to build and test.
- One session row holds one scenario (spec 0006), so a mixed talk could not be saved truthfully.
- The done line only asks for a choice before starting.

## Picker design

1. **A dropdown row above Start** (chosen). One line, native keyboard and VoiceOver behavior, and a second row can follow for the voice.
2. **A list of five cards on the Ready screen.** Shows everything at once, but five rows are about 160 px, which does not fit 360 × 480 with the wave, the state, and a later voice choice, and does not fit at all beside the transcript after a talk.
3. **The header tag as the dropdown.** Costs no height, but the header at 360 px has no room for long names, and none for a second choice.

## Rationale

Option 1 puts the part where Gemini holds it for the whole talk. That is the difference between "opens in the role" and "stays in it", which is the done line. Option 2 is smaller, but its weakness is exactly that line. Option 3 builds something nobody asked for and breaks the saved shape.

Replacing the "About you" paragraph, instead of appending the part after the rules, keeps the rules that were verified in real talks word for word and removes the only paragraph that contradicts a part. Keeping free talk byte for byte means feature 5 needs no second verify.

The opening is an instruction instead of a fixed sentence because Gemini Live speaks its own words: asking it to quote a line usually works, but nothing enforces it, and the bot cannot check before you hear it.

Sending the list from the bot costs one field. Writing the ids twice would cost nothing today and a mismatch later, in an app with no test runner on the window side.

The smallest window decided the last detail. After a talk the stack, the picker, the engine error line, and Start share 360 × 480; letting the stack shrink to 96 px there keeps everything on screen without touching the live layout of spec 0007.

## References

**Project sources** (verifiable, in this repo):
- `docs/scope/scope.md`, feature 7
- spec 0006 (`scenario_id`, `scenario_name`, the follow up for feature 7) · spec 0005 (`PERSONA_V5`) · spec 0004 (context compression, the greeting) · spec 0007 (the compact layout, AC-6) · spec 0003 and `docs/design.md` (the header tag, keyboard rules)
- `bot/src/tutor_bot/gemini.py` (`gemini_service`, `GREETING_REQUEST`, `session_meta`) · `bot/src/tutor_bot/server.py` (`offer`) · `app/src/App.tsx` (the Space handler, `connect`)
- Pipecat 1.17 `SmallWebRTCRequest.request_data` (accepts `requestData`) · `@pipecat-ai/small-webrtc-transport` 1.11.4, which sends `webrtcRequestParams.requestData` in the offer body

**Practices & standards**:
- Pick from a fixed list by id; never put client text into a prompt.
- Keep decisions in pure functions and I/O at the edges (`AGENTS.md`, `## Rules`).
