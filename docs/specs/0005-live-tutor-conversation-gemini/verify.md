# Verify: Live tutor conversation on Gemini · spec 0005 · 2026-12-09 · verified 2026-12-09 on main 4618c1e
_Steps derived from spec 0005 acceptance criteria. `/check verify` runs these in the built debug app (`cd app && pnpm tauri build --debug`) with a real free tier key and real speech. Free tier: say nothing personal in a talk. Latency, barge in, pauses, failures, and long talks are spec 0004's verify, not repeated here._

## UI / manual (real app, real voice)
- [x] Start, hold a talk of at least 10 turns → Sam speaks in `Kore` at Gemini's normal pace (no slowed or stretched sound) → AC-2
- [x] Over the talk, make three mistakes ("I go to the park yesterday", "she don't like it", "I am very interesting in music") → at least one comes back said correctly at the start of Sam's next reply; no reply says "correct", "mistake", or "grammar" → AC-3
- [x] Ask Sam a question ("What do you bake on weekends?") → Sam answers it before asking anything; the other replies react to what you just said → AC-4
- [x] At three points, say "Can you repeat that?", "Can you say that more slowly?", "Sorry, I don't understand" → at least 2 of 3 times Sam asks its last question again in fewer, simpler words and adds nothing new → AC-5
- [x] Say a sentence with a Brazilian city name or a rare word ("I grew up in Curitiba") → Sam guesses it or asks about that one word, and does not recast it as a mistake → AC-6
- [x] Say a sentence with a 1.5 to 2 s pause in the middle → the window stays in listening (YOU) through the pause, never shows "Still listening", then goes to the tutor when Sam answers → AC-7 (Verified 2026-12-09: Gemini's server VAD ended the turn during a pause of about 2 s and Sam began to answer; the engineer judged it fine and chose no change. Tolerance to pauses stays with spec 0004.)
- [x] While Sam speaks, cut in with a sentence of about 5 s ("No wait, I wanted to say that my cat sleeps under my desk every afternoon") → Sam stops, answers it, and the headphones notice does not show; repeat twice more → AC-8

## Commands
- [x] `grep "Gemini turn:" ~/Library/Logs/english-skills/bot.log | tail -15` → for the talk above, every `said:` is at most 40 words and has at most one question that is not a recast; count the recasts against the turns with a mistake in `heard:` (at least one in three) → AC-2, AC-3
- [x] `grep -c "Echo suspected" ` on the talk's part of `bot.log` → 0 after the three barge ins → AC-8
- [x] `grep -rn "PERSONA_V4" bot/src` → no hits; `grep -rnE "turn_held|turn_resumed|turn-held|turn-resumed|\"held\"" app/src` → no hits → AC-1, AC-7
- [x] `(cd bot && .venv/bin/pytest)`, `uvx pre-commit run --all-files`, and `(cd app && pnpm exec tsc --noEmit)` → pass (the session prompt, `echo_suspected` cases) → AC-1, AC-7, AC-8
