# 0010. Practice scenarios: pick the scene before you press Start

**Date**: 2026-12-12
**Status**: In Progress

## Summary

Before you press Start you pick what to practice: Free talk, Job interview, Work meeting, Small talk, or Ordering at a café. The choice gives Sam a part to play (hiring manager, coworker, party guest, person behind the counter), Sam opens the scene, and stays in it until you press Stop. Sam still recasts your mistakes (says your sentence back correctly inside the reply) in every scene. Free talk is selected every time you open the app and behaves exactly as today. The bot owns the list of scenarios and their prompts; the window shows one dropdown above the Start button, and the saved history records which scenario each talk used.

## Requirements

**User stories**:
- As the learner, I want to pick a situation before I start, so I practice the English I actually need.
- As the learner, I want Sam to open the scene and stay in the part, so it feels like the real situation.
- As the learner, I want my mistakes still recast during a scene.
- As the learner, I want free talk without picking anything.

**Acceptance criteria** (checked with pytest, the typecheck, and the steps in [verify.md](verify.md)):
- **AC-1 (the picker)**: In Ready and Disconnected, a control labeled Scenario sits above the Start button and lists, in this order: Free talk, Job interview, Work meeting, Small talk, Ordering at a café. It is not shown in any other state.
- **AC-2 (free talk is the default)**: When the app opens, Free talk is selected, and Start without touching the control runs free talk. Your choice holds through Stop, a dropped connection, and Restart the tutor while the app stays open; quitting and opening the app selects Free talk again.
- **AC-3 (prompt and opening)**: A talk's `system_instruction` is `persona.persona_prompt(scenario.scene)` and its first request is `scenario.opening`, both as written under Feature design. For free talk they are byte for byte today's `PERSONA_V5` and greeting request.
- **AC-4 (opens in the part)**: In each of the four scenarios, Sam's first turn opens that scene as that character: a hiring manager asks which job you want, a coworker asks for your update, a guest says hello and asks how you know the host, the person behind the counter asks what you would like.
- **AC-5 (stays in the part)**: In a talk of at least 6 of your turns in each scenario, including one remark that has nothing to do with the scene, every reply of Sam's fits the part, the off scene remark gets a short answer in character and a step back into the scene, and Sam never talks about the practice itself.
- **AC-6 (the tutor's rules still hold)**: In the scenario talks, at least one in three of your turns with a grammar or word choice mistake is recast in Sam's next reply, no reply is over 40 words, and no reply says "correct", "mistake", or "grammar".
- **AC-7 (saved with the talk)**: A saved session has the chosen `scenario_id` and `scenario_name`, and `prompt` `persona_v5`.
- **AC-8 (the window says which scene, once)**: In Ready and Disconnected the Scenario dropdown names it, so the header tag and the state label are not shown. In every other state, and on the voice and past talks screens, the header tag shows the selected scenario's short name (`free talk`, `interview`, `meeting`, `small talk`, `café`), and in Connecting the state label shows its full name. While a talk is live the tag is the talk's own scenario.
- **AC-9 (a bad or missing choice)**: An offer with no scenario runs free talk. An offer with a scenario id the bot does not know gets HTTP 422 naming the valid ids, and no talk starts. The log line that starts a session names the scenario id.
- **AC-10 (keyboard and small window)**: The control is reached with Tab, named "Scenario" to VoiceOver, and opened and changed with the keyboard; Space on it opens the list and does not start a talk. At 360 × 480 with no talk turns on screen, the header, the picker, and Start are all visible without scrolling; after a talk, with the engine error line showing, they still are and the stack is at least 96 px tall.

## Decision

**Chosen option**: Option 1: The bot owns the scenarios; the window sends the chosen id with the offer.

A new `bot/src/tutor_bot/scenarios.py` holds the five scenarios. `/health` lists them, the window shows them in a dropdown, and the offer carries the chosen id, from which the bot builds the prompt and the opening request.

**Decided for you** (change any of these at review):
- The list → the scope's five: `free_talk`, `job_interview`, `work_meeting`, `small_talk`, `cafe_order`; why: they are what feature 7 names, and each practices a different kind of English. Runner up: add travel or phone call.
- Opening line → each scenario gives Gemini an instruction for how to open, and Gemini words it; why: it sounds natural and differs a little every time, like today's greeting. Runner up: a fixed line Sam says word for word, which Gemini Live may not follow exactly.
- Who Sam is → the name Sam and your chosen voice stay in every scene; only the part changes. In small talk Sam keeps the bakery and Chicago life; in the other scenes that paragraph is replaced by the scene. Runner up: a new name per scene.
- Staying in the part → an off scene remark gets a short answer in character; a question about a word gets one short explanation; the way out is Stop, then pick Free talk. Runner up: drop the part when you ask Sam to.
- Scene details → none to fill in: in the interview Sam asks which job you want, in the meeting what you work on. Runner up: a text field for the job or project.
- End of a scene → Sam never ends the talk; after the café order is done, Sam chats as the person behind the counter until you press Stop. Runner up: Sam says goodbye and the bot stops the talk.
- Remembering the choice → not saved to disk; every app launch starts on Free talk; why: the done line asks that free talk stays the default. Runner up: remember it like the voice.
- Where the list lives → in the bot, sent in `/health`; why: one copy, next to the prompts, and no new route or loading state. Runner up: the same five ids written again in TypeScript.
- How the choice travels → `requestData.scenario` on the WebRTC offer; why: both Pipecat libraries already carry it, and it arrives before the talk is built. Runner up: a query parameter on the offer URL.
- Building the prompt → the shared rules stay one text, and the scene takes the place of the "About you" paragraph; why: a hiring manager who also works in a bakery contradicts itself. Runner up: append the part to the end of `PERSONA_V5`.
- The picker → one native dropdown row above Start; why: one line high, keyboard and VoiceOver come from macOS, and the voice picker can add a second row under it. Runner up: five cards, which do not fit 360 × 480 beside a second choice.
- Header tag → a short name per scenario; why: "ordering at a café" does not fit beside the status pill at 360 px. Runner up: cut the long name with an ellipsis.
- The `prompt` column → stays `persona_v5` for every scenario, with `scenario_id` telling the part; why: the shared rules did not change. Runner up: an id per scenario prompt.
- After a talk, the stack may shrink to 96 px (it stays at least 160 px while connecting and live); why: the picker needs a row at the smallest window. Runner up: hide the wave after a talk.

**Implementation skills**: `gemini-live-api-dev` (`google-gemini/gemini-skills`, `.claude/skills/gemini-live-api-dev/`) · `init` (`pipecat-ai/skills`, `.claude/skills/init/`) · `tauri-v2` (`nodnarbnitram/claude-code-extensions`, `.claude/skills/tauri-v2/`)

## Rationale

See [rationale.md](rationale.md).

## Feature design

**Data model sketch**: no new table or column; spec 0006 already has `session.scenario_id` and `session.scenario_name`. The scenario itself is a constant in code:

| Field | Type | Notes |
|---|---|---|
| `id` | string | stable, saved in the history, sent on the offer |
| `name` | string | shown in the picker and the state label; copied into the session |
| `tag` | string | short name for the header |
| `scene` | string or none | the part Sam plays; none for free talk |
| `opening` | string | the first request sent to Gemini |

`FREE_TALK` moves from `history.py` to `scenarios.py` as a `Scenario`, and `GREETING_REQUEST` moves from `gemini.py` to become its `opening`.

| `id` | `name` | `tag` |
|---|---|---|
| `free_talk` | Free talk | free talk |
| `job_interview` | Job interview | interview |
| `work_meeting` | Work meeting | meeting |
| `small_talk` | Small talk | small talk |
| `cafe_order` | Ordering at a café | café |

**Prompt** (in `persona.py`). `PERSONA_V5` is split at its paragraph breaks into `PERSONA_INTRO` (the first paragraph), `ABOUT_SAM` (the "About you" paragraph), and `PERSONA_RULES` (from "How you talk:" to the end). `persona_prompt(scene)` joins `PERSONA_INTRO`, `scene` or else `ABOUT_SAM`, and `PERSONA_RULES` with a blank line, so `persona_prompt(None) == PERSONA_V5`, which does not change.

**Scenes and openings** (constants in `scenarios.py`, text exactly as below). Each `scene` is the paragraph listed here, a blank line, then `ROLE_PLAY_RULES`.

`ROLE_PLAY_RULES`:

```text
Role play rules:
- You are playing a part in a scene so the learner can practice. Stay in your part for the whole talk. Do not comment on the practice or the scene.
- If the learner talks about something outside the scene, answer in one short sentence as your character, then bring them back to it.
- If the learner asks what a word means, explain it in one short, simple sentence, then go on with the scene.
- When one point is done, your question may move to the next part of the scene instead of a detail of the last answer.
- The learner's real life is their own: never invent their job, plans, or past. Ask.
```

`job_interview`:

```text
scene:   The scene: a job interview. You are Sam, a friendly hiring manager. The learner is the candidate. Find out what job they want, then ask the questions a real interviewer asks for it, one at a time: their experience, what they do well, a hard problem they solved, why they want this job, and what they want to ask you.
opening: Start the scene: thank me for coming in and ask which job I am applying for.
```

`work_meeting`:

```text
scene:   The scene: a short weekly team meeting at work. You are Sam, a coworker who runs the meeting. The learner is on your team. Ask, one at a time, what they finished, what they are working on now, what is in their way, and when it will be ready. Sometimes give a short update of your own or suggest a next step.
opening: Start the meeting: greet me and ask for my update on this week.
```

`small_talk`:

```text
scene:   The scene: small talk at a friend's party. You are Sam, a guest the learner has just met. You are an American who lives in Chicago and works in a small bakery. You like cooking, old movies, and weekend hikes. Keep it light: how they know the host, the food, weekends, hobbies, movies, the weather.
opening: Start the scene: say hi, tell me your name, and ask how I know the host.
```

`cafe_order`:

```text
scene:   The scene: a café in Chicago. You are Sam, the person behind the counter. The learner is a customer. Take the order one step at a time: what they want, the size, anything to eat, for here or to go, their name, then the price in dollars and how they want to pay. When the order is done, wish them a good day; if they keep talking, chat with them as the person behind the counter.
opening: Start the scene: welcome me to the café and ask what I would like.
```

**State** (window, `App.tsx`; nothing on disk):

```
app opens ─▶ scenarioId = free_talk
ready, disconnected ─(you pick)─▶ scenarioId = picked
Start ─▶ the talk takes scenarioId; the picker is hidden until the talk ends
Restart the tutor ─▶ scenarioId kept; an id the new list lacks falls back to free_talk
```

**API surface**:

| Item | Where | Key inputs | Key outputs | Called by | Key errors |
|---|---|---|---|---|---|
| `Scenario`, `SCENARIOS`, `FREE_TALK` | `bot/src/tutor_bot/scenarios.py` | none | the five, free talk first | the bot | none |
| `scenario_for(request_data)` | `scenarios.py` (pure) | the offer's `request_data` | `FREE_TALK` when it is absent or has no `scenario` key; the named one | `offer` | `None` for an unknown id or a `request_data` that is not an object |
| `scenario_choices()` | `scenarios.py` (pure) | none | `[{id, name, tag}]` in order | `/health` | none |
| `GET /health` | `server.py` | token, as today | today's body plus `scenarios` | the window | as today |
| `POST /api/offer` | `server.py` | today's body plus optional `requestData: {"scenario": id}` | as today | the window | 422 `{"detail": "unknown scenario; use one of: …"}` before any connection is made |
| `persona_prompt(scene)` | `persona.py` (pure) | scene or `None` | the system instruction | `gemini_service(config, api_key, scenario)` | none |
| `run_session(..., scenario)`, `session_meta(config, now, scenario)` | `gemini.py` | the `Scenario`; `session_meta` defaults to `FREE_TALK` | the talk and its saved row | `offer` | none |
| `parseScenarios(data)` | `app/src/live.ts` | `health.scenarios` | the list, or free talk alone when missing or malformed | the health poll | never throws |
| `ChoiceRow` | `app/src/ui/ChoiceRow.tsx` | label, options, value, `onChange` | one labeled native `select` | `App` | none |

`request_data` is an object where each choice before Start is one key: this spec reads `scenario` only and ignores the rest, so the voice picker can add its own key beside it.

**Screen** (`App.tsx`, `App.css`):
- A block `.es-choices` sits between `main` and the actions row, shown in `ready` and `disconnected` (with or without turns on screen). It holds one `ChoiceRow` per choice: a mono caps label on the left, the dropdown filling the rest, `--es-choice-height` 32 px, `--tq-space-2` between rows and above Start. Scenario is the first row; a voice row goes under it. After a talk, while there is something to read back, the two share one row and the Scenario label is for VoiceOver only.
- The header tag shows the selected scenario's `tag`, except in Ready and Disconnected, where the dropdown is on screen.
- The state label in `connecting` shows the selected scenario's `name`; `ready` and `disconnected` have no label; live labels stay YOU and TUTOR.
- The window's Space handler leaves Space alone when a `select` has focus, as it already does for another button. Start keeps taking focus as today; choosing an option does not move focus.
- In `ready` and `disconnected` the transcript's minimum height is 96 px; while connecting and live it stays 160 px (spec 0007, AC-6).

**Value sourcing**:

| Action | Value produced / displayed | Source |
|---|---|---|
| Picker | the options and their order | `health.scenarios`, from `scenario_choices()` |
| Picker | the selected one | `scenarioId` in `App`, `free_talk` at app start |
| Header tag, state label | `tag`, `name` | the list entry for `scenarioId` |
| Start | `requestData.scenario` | `scenarioId` |
| Session | the system instruction | `persona_prompt(scenario.scene)` |
| Session | the opening request | `scenario.opening`, added to the context at `on_client_ready` |
| Session | Sam's words | Gemini, from the two above |
| Saved session | `scenario_id`, `scenario_name` | the `Scenario` passed to `run_session` |
| Saved session | `prompt` | `persona.PERSONA_ID` |
| Log | the scenario id | the `Session started on …` line in `run_session` |
| 422 | the valid ids | `SCENARIOS` |

**Key invariants**:
- A talk has exactly one scenario, fixed when the offer arrives; nothing changes it mid talk (a reconnect to Gemini keeps the same settings).
- Free talk's prompt and opening are unchanged from spec 0005.
- Every prompt is built from constants in the repository; nothing the window sends is put into a prompt, only an id that picks one.
- The window holds no prompt text.

**Security model**: unchanged. The same token, loopback host, and origin guard cover the offer and `/health`. The id is checked against a fixed list. No personal details are in any scene. On the free tier, Google may use what you say, in a scene too.

**Configuration required**: none.

**Critical test scenarios**:
- Default: open the app, press Start; the talk is today's free talk, verifies **AC-2**, **AC-3**.
- Each scene: pick it, talk 6 turns with one off scene remark and a few planted mistakes, verifies **AC-4**, **AC-5**, **AC-6**, **AC-7**.
- Keep the choice: Stop, Start again, Restart the tutor, then quit and reopen, verifies **AC-2**.
- Bad id: `POST /api/offer` with `scenario` `nope`, verifies **AC-9**.
- Keyboard at 360 × 480: Tab to the picker, change it with the keyboard, verifies **AC-10**.
- Pure logic in pytest: `persona_prompt`, `scenario_for`, `scenario_choices`, `session_meta`, verifies **AC-3**, **AC-7**, **AC-9**.

## Build plan

Approach: Skateboard. The first two steps already give a usable whole (pick a scene and talk in it); the rest makes it look right and proves it.

1. **Scenarios in the bot.** New `scenarios.py`; split `persona.py` and add `persona_prompt`; `gemini_service` and `run_session` take the scenario; `session_meta` gains it (default `FREE_TALK`); `server.py` lists them on `/health`, reads `request.request_data`, and answers 422; remove `history.FREE_TALK` and `gemini.GREETING_REQUEST`. New `bot/tests/test_scenarios.py`. Satisfies **AC-3**, **AC-7**, **AC-9**.
2. **The picker in the window.** `parseScenarios`, `ChoiceRow`, `scenarioId`, `requestData` on connect, the Space rule, the tag and label. Satisfies **AC-1**, **AC-2**, **AC-8**.
3. **The look.** Draw the Ready and Disconnected picker (default size and 360 × 480) in Paper ("English Skills · App UI"), match `App.css` and the tokens to it, and update `docs/design.md` (screen pattern, components, header tag). Satisfies **AC-10**.
4. **Verify in the app.** Walk [verify.md](verify.md): one talk per scenario. Satisfies **AC-4**, **AC-5**, **AC-6**.

## Consequences

**Positive**:
- A new scenario is one constant and a pytest case: no window change.
- Free talk, the verified behavior, is untouched.
- History and feedback already get the scenario name.

**Negative / tradeoffs**:
- Staying in the part rests on Gemini following the prompt; a long off scene push may break it. If verify shows that, try more examples in the scene before any code.
- The shared recast examples are free talk ones ("Was the water warm?"); Gemini could echo their style in a scene.
- Changing scene means Stop and Start, which is a new talk and a new history entry.
- One more row above Start: at the smallest window after a talk, the stack you read back is smaller, and with the voice row the space is used up.
- Each verify talk counts against the free tier limits.

**Neutral**:
- `/health` carries a list that is not about health; it saves a route and a second loading state.
- Editing a scene's text does not change the `prompt` id of saved sessions.

## Follow-up

- [ ] Feature 12 (voice picker): add its row under Scenario with `ChoiceRow`, send its key in `requestData`, and check AC-10 again at 360 × 480 with two rows.
- [ ] Feature 8 (feedback): decide whether the review reads `scenario_id` (for example, interview phrases).
- [ ] If AC-4 or AC-5 falls short, add examples to that scene, then re verify that scene only.
- [ ] If a scene's text changes often and feedback needs to know which version ran, give scenes their own prompt id.
