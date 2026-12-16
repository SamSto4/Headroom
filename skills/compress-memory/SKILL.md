---
name: compress-memory
description: Shrink CLAUDE.md and other always-loaded files, with a backup and the user's yes. Use when every chat starts heavy or usage is high.
---

# compress-memory

CLAUDE.md and other always-loaded files are read at the start of every chat. Every line in them is paid for again and again.

1. **Measure**: list the always-loaded files (CLAUDE.md in the project and in `~/.claude`, and any files they import) with their size in words.
2. **Propose cuts**, kept apart:
   - **Remove**: rules that are out of date, repeated, or only matter for one rare task (suggest moving those into a skill instead).
   - **Shorten**: the same meaning in fewer words. Keep every command, path, name and number exactly.
3. **Show the result**: the new text and the words saved. Change nothing yet.
4. **Only after the user says yes**: copy each file to `<name>.backup.md` next to it, then write the shorter version.

Rules:
- Never drop a safety rule, a secret-handling rule or anything the user marked as required.
- If unsure whether a line still matters, keep it and ask.
