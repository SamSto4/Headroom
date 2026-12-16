---
name: handoff
description: Write a ten-line state summary so /clear or a new chat is safe. Use before /clear or when switching tasks.
---

# handoff

Write a summary a fresh chat can continue from. Ten lines or fewer, plain words. Save it to `HANDOFF.md` in the project root (overwrite the old one), then give the user a one-line resume prompt and tell them it is safe to `/clear`.

Include, in this order:
1. **Goal**: what we are trying to do, in one line.
2. **Done**: what is finished, with file paths.
3. **State**: what is half-done or broken right now, and the exact command that shows it.
4. **Decisions**: choices made and the reason, so they are not re-argued.
5. **Next**: the single next step, then anything after it.
6. **Watch out**: traps, files not to touch, anything the user told you never to do.

Then, outside the file, give the **resume prompt**: one line the user pastes into the new chat, such as "Read HANDOFF.md and continue with the Next step." Add the next step in a few words.

Use it when the subject changes, when the chat is long, when coming back to a chat after a break (its cache has gone cold, so resuming re-reads everything), and at the end of a session.

Rules:
- Facts only. No guesses presented as facts; mark unknowns "unknown".
- Never write secrets, tokens or passwords into the file.
- Do not paste long code or logs. Point to the file and line instead.
- If the summary needs more than ten lines, the task is too big: say so and list what to split off.
