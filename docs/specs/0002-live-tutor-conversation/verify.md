# Verify: Live tutor conversation · spec 0002
_Steps derived from spec 0002 acceptance criteria. `/check verify` runs these; `/test` locks the durable ones. Run `scripts/setup` once first, so `config.toml` names `Hadley`._

## Commands
- [ ] `(cd bot && .venv/bin/pytest)` → tests for `ends_open`, `merge_continuation`, `shape_history`, `content_words`, `ends_closed`, `is_repeat_request`, `last_reply`, `tutor_instructions`, `stretch` (length and fades), the `TTS_SPEED` range, and Kokoro's speed setting pass → AC-1, AC-4, AC-7, AC-8, AC-9, AC-10, AC-13
- [ ] `TTS_SPEED=1.2` on bot start → the bot exits naming the 0.7 to 1.0 range → AC-1
- [ ] `scripts/probe/chat_check` (app closed) → recasts at least 6 of 10 in each of 3 runs, meta talk 0, reply words median at most 20 and max at most 40, no reply with more than two `?` → AC-3, AC-5
- [ ] `scripts/probe/run` on a quiet Mac (load average under 4) → finished turns median at most 1.5 s, worst at most 2.0 s → AC-2
- [ ] Bot log after start → `ollama ps` on the private server shows `CONTEXT 8192` for the chat model → AC-10

## UI / manual
- [ ] Open the app and talk for at least 10 turns with a few real mistakes ("Yesterday I go…", "She don't like…") → Sam's voice is Hadley, slower than before, and you understand it without asking to repeat; each `Tutor said` line is one or two sentences, at most 40 words, with at most one new question (a recast said as a question does not count); at least 8 of 10 replies repeat a content word from your previous turn; at least one in three turns with a mistake comes back recast, never explained; then `scripts/probe/summary ~/Library/Logs/english-skills/bot.log <turns>` → finished turns median at most 1.5 s, worst at most 2.0 s → AC-1, AC-2, AC-3, AC-4, AC-5, AC-12
- [ ] In the same session, ask Sam a question ("What do you like to cook?") → Sam answers it before asking anything → AC-4
- [ ] Say "Sorry, can you repeat?" → Sam says "Sure." and the same words as the reply before, noticeably slower, starting at once; the log shows no chat request for that turn → AC-7
- [ ] Say a finished sentence and stop ("No, I don't try it just yet."); whenever a line starts `Turn timing (held, released):`, Sam answered about 1 s after your last word instead of about 3 s; across the session, note any released turn where you had not finished (Follow-up) → AC-13
- [ ] Say a sentence with a name Parakeet tends to mishear (check the `heard` text) → Sam guesses it or asks about that one word, and does not recast it → AC-6
- [ ] Say "I'm looking for", pause about 1.5 s, then finish the sentence → one reply answers the whole sentence; the line starts `Turn timing (held, open ending):`; the window received `turn_held` with `open_ending`, then `turn_resumed` when you went on (bot log or the client's server message log) → AC-8, AC-11
- [ ] Say "I'm looking for" and stay quiet → Sam answers after about 2.5 s → AC-8
- [ ] Say a short half sentence, and go on as soon as Sam starts talking → Sam stops; the log shows `Tutor said (interrupted)` and `Merged a continuation: "<both parts>"`; the next reply answers both parts → AC-9
- [ ] Talk for 10 minutes (or play 10 minutes of synthetic turns with `scripts/probe/client.py`) → bot plus private Ollama footprint under 9 GB, `llama-server` flat after the first turns → AC-2, AC-10
- [ ] Optional: start the bot with `TTS_ENGINE=kokoro` and talk 3 turns → Kokoro `af_heart` speaks at 0.85x → AC-1
