# 0012. Session history: past talks in the window

**Date**: 2026-12-12
**Status**: In Progress

## Summary

A **History** button beside Start opens a list of your past talks, newest first, with the scenario, the date, and the length. Opening one shows its review and its transcript. You can delete a talk, and you can ask for the review of a talk that has none. Every talk is already saved (spec 0006), so this adds screens and four routes on the bot. The schema does not change.

The screens are the "History ·" row in Paper (English Skills · App UI, page Window states).

## Requirements

**User stories**:
- As the learner, I want to see my past talks, so I can reread what I said and what I should have said.
- As the learner, I want to delete a talk for good.
- As the learner, I want a review for a talk that ended without one.

**Acceptance criteria** (checked with pytest, the typecheck, and [verify.md](verify.md)):
- **AC-1 (the button)**: In Ready and Disconnected, History sits left of Start. It shows in no other state.
- **AC-2 (the list)**: The list shows every ended talk, newest first, 50 at a time with "Show older" after them. Each row has the scenario's name, the date and time on this Mac's clock ("Today", "Yesterday", "Thu 10 Dec", with the year when it is not this one), and the length in minutes ("under 1 min" below one).
- **AC-3 (nothing to list)**: With no talks it says "No talks yet." With `HISTORY_PATH=off` it says saving is turned off; when the file could not be opened it says so and names the log folder.
- **AC-4 (one talk)**: A row opens the talk with two tabs, Review (picked) and Transcript, drawn like after a talk. The transcript starts at the top.
- **AC-5 (the review's states)**: A saved review shows its items, "too short", or "could not be written" with Try again. A talk with none says "This talk has no review." with **Write the review**. While one is being written it shows the dots, and the items appear without leaving the screen.
- **AC-6 (delete)**: Delete asks "Delete this talk? This cannot be undone." with **Delete talk** and **Keep it** (focused, and placed where Delete was, so a double click deletes nothing). Delete talk removes the talk, its turns, and its review from the file and returns to the list. It also clears the finished talk on the main screen.
- **AC-7 (keyboard and VoiceOver)**: Rows and buttons work by keyboard with a visible focus. Esc goes back one step (the question, the talk, the list). Space never starts a talk on these screens. Back returns the focus to the row, or to the History button.
- **AC-8 (small window)**: At 360 × 480 the header and the bottom buttons stay on screen, and only the list, the review, or the transcript scrolls.
- **AC-9 (private)**: The routes sit behind the same token, host, and origin guard as the rest. The log gets ids and counts, never words.

## Decision

The bot reads and deletes through `History`, which already has `list_sessions`, `get_session`, and `delete_session`; the window draws the answers and keeps no copy. A talk still open (no `ended_at`) is left out of the list and answers 404, so nothing is deleted while it is being written.

| Route | Answers | Errors |
|---|---|---|
| `GET /api/sessions?before_at=&before_id=` | `sessions` (`id`, `started_at`, `ended_at`, `scenario_name`), `more` | 503 `history_off` or `history_failed` |
| `GET /api/sessions/{id}` | the same fields, `turns` (`seq`, `speaker`, `text`, `interrupted`), `review` (the shape of `/api/review`, or null) | 404, 503 |
| `DELETE /api/sessions/{id}` | 204 | 404, 503 |
| `POST /api/sessions/{id}/review` | 202 with the review as it stands; `GET` reports `working` until it is saved | 404, 503 (history, or why Gemini cannot be asked) |

- CORS gains `DELETE`.
- **Writing a review later** reuses `Reviews` (spec 0011) with the saved turns, the same model, rules, and 30 word minimum. A review already being written for that talk is not started twice.
- **Screens** reuse `ViewTabs`, `ReviewPanel`, and `Transcript`, over the talk view like the voice screen (spec 0009).

**The log keeps the words.** Deleting a talk removes it from the history file. `bot.log` still holds the `Gemini turn:` lines of that talk (spec 0004), which you chose to keep.

## Build plan

1. **The bot's routes.** `list_sessions` skips open talks; the four routes, their pure body builders, review writing from saved turns, `DELETE` in CORS; pytest. AC-2, AC-3, AC-5, AC-6, AC-9.
2. **The window.** The History button, the list, one talk, delete with its question, the empty and unavailable states, date and length text as pure functions. AC-1 to AC-6, AC-8.
3. **Keyboard, `design.md`, and verify.** AC-7, AC-8.

## Consequences

- Reviews and transcripts stay useful after the next Start.
- A deleted talk cannot be brought back.
- No search, no filter, no export, and no "delete all": add them if the list grows enough to need them.
- A past review is written from Gemini's transcript, with the limit spec 0011 already states.
