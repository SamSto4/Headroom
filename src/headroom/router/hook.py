"""`headroom route-hint`: a Claude Code UserPromptSubmit command hook.

Reads the hook's JSON on stdin and, when the router is confident, prints one line of
`additionalContext` for Claude. The line is ADVICE: Headroom does not hand the task off and
never switches a model; Claude decides whether to delegate. Every decision is logged to
`<Headroom data folder>/route-log.jsonl` with the prompt's length, never its text.
Any error means silence and exit 0 (fail open): this hook must never block a prompt.
"""

from __future__ import annotations

import json
import sys
from datetime import UTC, datetime

from headroom.router import config as rconfig
from headroom.router import engine


def hint_line(s: engine.Suggestion) -> str:
    """The one line Claude sees. Plain text, no newline."""
    weight = "a light hint" if s.level == "consider" else "a hint"
    skill = ""
    if s.skill_hint and (rconfig.claude_dir() / "skills" / s.skill_hint).is_dir():
        skill = f" The `{s.skill_hint}` skill may help."
    why = "; ".join(r.split(": ", 1)[-1] for r in s.reasons if not r.startswith("note:"))[:200]
    return (
        f"Headroom's model router gives {weight} (advisory only: Headroom does not hand off automatically and never changes your model). "
        f"This task looks {s.tier} ({why}). "
        f"The `{s.agent}` agent fits it ({s.model}, {s.effort} effort).{skill} "
        "If you would delegate, say \"delegating to "
        f"{s.agent}\"; otherwise say \"inline because <reason>\". "
        "Keep it inline if the user will steer (visual feedback, quoted replies, back-and-forth). "
        "If a tier agent finds the job too hard it should return ESCALATE."
    )


def _log(row: dict) -> None:
    try:
        folder = rconfig.data_dir()
        folder.mkdir(parents=True, exist_ok=True)
        with (folder / "route-log.jsonl").open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    except Exception:
        pass  # a log that cannot be written never stops a prompt


def main(stdin=None, stdout=None) -> int:
    stdin = stdin or sys.stdin
    stdout = stdout or sys.stdout
    try:
        data = json.loads(stdin.read())
        if not isinstance(data, dict) or not isinstance(data.get("prompt"), str):
            return 0
        prompt = data["prompt"]
        row = {"ts": datetime.now(UTC).isoformat(timespec="seconds"), "session_id": data.get("session_id"), "prompt_len": len(prompt)}
        try:
            s = engine.decide(prompt, data.get("transcript_path"), data.get("cwd"), data)
        except Exception as error:
            _log({**row, "error": type(error).__name__})
            return 0
        _log({**row, "tier": s.tier, "model": s.model, "effort": s.effort, "agent": s.agent, "level": s.level,
              "confidence": s.confidence, "abstain_reason": s.abstain_reason, "reasons": s.reasons, "skill_hint": s.skill_hint})
        if s.level:
            stdout.write(json.dumps({"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": hint_line(s)}}))
    except Exception:
        return 0
    return 0
