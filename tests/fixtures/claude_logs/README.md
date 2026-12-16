# Made-up Claude Code logs

Everything here is **made up**: no real chat ever goes in this repo. The files copy the *shape* of Claude Code's logs (`~/.claude/projects/<project folder>/<chat id>.jsonl`, sub-agents in `<chat id>/subagents/`) so the tests can prove Headroom reads them correctly. Copied from Pompy (an earlier project) for the port of its log reader; the changes are a 1-hour cache count on reply `msg_a1` and, in `sess-beta`, made-up usage-limit records.

- `projects/`: two fake chats in two projects, plus one sub-agent file (its prompts are skipped; its token numbers count toward its chat).
- `expected.json`: the **answer key**: which records are real prompts, which are skipped and why, and the chats, events, replies and token counts the reader must produce.

Real logs are mostly *not* things the user typed. These files mix the hard cases:

| Case | Example | Counted as a prompt? |
|---|---|---|
| Typed prompt | plain text, `promptSource: typed` | ✅ `typed` |
| Desktop / IDE prompt | text blocks with an injected `<ide_opened_file>` block | ✅ `typed` (injected block removed) |
| Pasted text | `<pasted_content>` wrapper | ✅ `typed`, `has_paste` |
| Image + text | image block + `[Image: …]` marker | ✅ `typed`, `has_image` |
| Slash command | `<command-name>/compact</command-name>` | ✅ `command` |
| Shell command | `<bash-input>npm test</bash-input>` | ✅ `bash` |
| Accepted suggestion | `promptSource: suggestion_accepted` | ✅ `suggestion` |
| Queued prompt | `promptSource: queued` | ✅ `typed` |
| Older-version prompt | no `promptSource` | ✅ `typed` |
| Tool result | `tool_result` block | ❌ |
| Tool rejected | `tool_result` with `is_error` + rejection text | ❌ → event `tool_rejected` |
| Interrupt | `[Request interrupted by user…]` | ❌ → event `interrupt` |
| Compaction summary | `isCompactSummary` | ❌ → event `compaction` |
| Injected reminders | `isMeta`, `<system-reminder>`, `<local-command-caveat>` | ❌ |
| Shell output | `<bash-stdout>` | ❌ |
| Text the app inserted | `textNotTyped: true` (wake notices, relays) | ❌ |
| Agent / system turns | `promptSource: system`, peer or task-notification origin, `host_synthetic` | ❌ |
| Sub-agent turns | `isSidechain`, or files in `subagents/` | ❌ |
| Usage limit reached | made-up reply with `error: rate_limit` and `quotaLimits.status: rejected` in the user's chat; the `isMeta` note `[Usage limit reached…` | ❌ → a row in `limit_hits` (the limit's name and reset time kept) |
| Other limit lines | a sub-agent's copy (`isSidechain`), the `system` notice, the auto-continuation after the reset, another API error, a `rate_limit` error that is not the user's limit (a busy server) | ❌ |

Rules found in real data after these files were written are unit-tested in `tests/test_parse.py` (artifact comments, the app's pull-request note, closing paste tags with an id, non-English text). A Windows folder (`C:\Users\…`) is tested in `tests/test_ingest.py`.

Claude's reply text is in these files but Headroom does **not** store it: only token numbers.
