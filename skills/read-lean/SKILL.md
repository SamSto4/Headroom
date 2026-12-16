---
name: read-lean
description: Read only what the task needs: search first, read the lines that matter, filter logs. Use on big files, logs and targeted edits.
---

# read-lean

Every file read stays in the chat and is paid for again on every later turn. Read with a purpose.

- **Search first**: find the name, error or string with a search before opening files.
- **Check size**: count a file's lines before reading it. Over 300 lines, read only the part the search pointed to, with some lines around it.
- **Logs and command output**: filter them (the error lines, the last 50 lines, the failing test) instead of reading them whole.
- **Generated and vendored files** (build output, lock files, minified code): do not read them unless the task is about them.
- **Do not reread**: a file already read this chat is still there; reread only the part that changed.

When the task is to understand a whole module or design, reading files in full is right: partial reads miss things there. Say which kind of task it is when you choose.
