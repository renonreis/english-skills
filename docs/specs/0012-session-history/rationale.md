# 0012. Rationale: session history

## Context

Spec 0006 has saved every talk as text since 2026-12-09, and spec 0011 saves each review beside it. No screen reads them: once you press Start again, the last talk is gone from the window. The window is small (at least 360 × 480), and Ready already holds two choices above Start.

## Choices

| Question | Chosen | Instead of | Why |
|---|---|---|---|
| Where History opens from | beside Start, in the bottom row | a third row above Start; a header button | A third row takes height the small window does not have. The header has no room beside "small talk" and "Disconnected" at 360 wide. |
| Who reads the file | the bot, over new routes | the window or the Rust shell | The bot owns the file (spec 0006). One owner, one schema. |
| Delete | asked in place of the bottom buttons | a system dialog; delete at once with undo | It cannot be undone, and undo would need the talk kept somewhere. |
| A talk with no review | a button that writes it | show nothing | Talks cut off by a crash or a quit have none, and the writer already exists. |
