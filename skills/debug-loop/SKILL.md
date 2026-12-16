---
name: debug-loop
description: Stop guessing fixes. After two failed attempts, restate the problem, find the cause, then change one thing. Use when a fix keeps failing.
---

# debug-loop

Two fixes have failed. Stop changing code until the cause is known.

1. **Restate**: in two lines, what should happen, what happens instead, and the exact command or step that shows it.
2. **List what was tried**: each attempt and why it did not work, so nothing is tried twice.
3. **Find the cause**: read the error in full, then the code it points to. Check one guess at a time with a print, a test or a smaller input. Say which guess the evidence supports.
4. **Fix one thing**: the smallest change that addresses the cause. Run the command from step 1 again.
5. **Still failing**: say so plainly, show what you learned, and ask the user before trying a different approach.

Rules:
- No new fix without a reason from the evidence.
- Never silence the error (skip a test, catch and ignore, loosen a check) to make it pass.
- Keep the user's working code: undo failed attempts before the next one.
