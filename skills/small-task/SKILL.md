---
name: small-task
description: Hand small, clear jobs to a helper on a cheaper model; the main chat keeps the user's model. Use for searches, lookups, simple edits.
---

# small-task

The user picked the main chat's model, and that choice stands. Small jobs do not need it.

Send a job to a helper agent on a cheaper model (Haiku, or Sonnet if the main chat is Opus) when it is:
- a search or lookup ("where is X defined", "which files use Y");
- a short summary of files or output;
- a simple, fully described edit in one or two files.

Keep it in the main chat when it needs judgment, design, debugging, or the whole conversation's context.

How:
- Give the helper everything it needs in its brief: the goal, the files, and what to return. It cannot see this chat.
- Ask for a short answer (a list, file and line numbers, a yes or no), not whole files.
- Check what it returns before acting on it.
