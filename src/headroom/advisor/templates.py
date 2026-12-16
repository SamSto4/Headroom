"""Fixed wording, one template per rule family. Numbers come only from `Finding.facts`, through
`fmt`. A skill is named only if it ships in `skills/` (caveman, grill-me, handoff) or is built in."""

from __future__ import annotations

from headroom.advisor import fmt
from headroom.advisor.findings import Finding

GRILL_POINTS = ("goal", "plan", "where")  # points `/grill-me` helps settle before a build


def _quoted(name: str) -> str:
    """A project name inside a sentence, in straight quotes so "tiers" never reads as a typo."""
    return f'"{name}"'


def _missed(f: Finding, skills: frozenset[str]) -> tuple[str, str, str]:
    x = f.facts
    label = x["label"].lower()
    head = f"{x['label']} left out"
    if x["missed"] == x["tasks"]:
        why = f"All {fmt.num(x['tasks'])} scored tasks left out the {label}."
    else:
        why = f"{fmt.num(x['missed'])} of {fmt.num(x['tasks'])} tasks left out the {label} ({fmt.num(x['miss_pct'])}%)."
    if x["point"] in GRILL_POINTS:
        if "grill-me" in skills:
            step = f"Run /grill-me before the next build, so the {label} is settled first."
        else:
            step = f"Run `headroom skills` to install /grill-me, then use it before a build to settle the {label}."
    else:
        step = f"Add one line on the {label} before you send a task. Plan and write has a step for it."
    return head, why, step


def _startup(f: Finding, skills: frozenset[str]) -> tuple[str, str, str]:
    x = f.facts
    why = f"Each chat loads {fmt.short(x['median'])} tokens before you type"
    why += f": {fmt.num(x['share'])}% of all your tokens." if fmt.num(x["share"]) != "0" else "."
    if "project" in x:
        why += f" {_quoted(x['project'])} loads {fmt.short(x['project_median'])}."
        step = f"Trim the CLAUDE.md and skills you rarely use in {_quoted(x['project'])}."
    else:
        step = "Trim the CLAUDE.md and skills you rarely use in the biggest project."
    return "Every chat starts heavy", why, step


def _long(f: Finding, skills: frozenset[str]) -> tuple[str, str, str]:
    x = f.facts
    parts = []
    if fmt.num(x["share"]) != "0":  # a share that rounds to 0 says nothing
        parts.append(f"{fmt.num(x['share'])}% of all your tokens went on re-reading earlier tasks in the same chat.")
    if x["big"]:  # the rule can fire on the share alone; "0 tasks carried over" says nothing
        parts.append(f"{fmt.num(x['big'])} task{'' if x['big'] == 1 else 's'} carried over {fmt.short(x['big_at'])} tokens of old work.")
    why = " ".join(parts)
    if "handoff" in skills:
        step = "When the subject changes, run /handoff, then /clear."
    else:
        step = "When the subject changes, run /clear. Run `headroom skills` to install /handoff, which keeps the thread."
    return "Old chats carry weight into new tasks", why, step


def explain(f: Finding, skills: frozenset[str]) -> dict:
    """The advice item for a finding. An unknown rule id raises KeyError: no filler advice."""
    family = "missed" if f.rule_id.startswith("missed-") else f.rule_id
    headline, why, step = {"missed": _missed, "heavy-startup": _startup, "long-chats": _long}[family](f, skills)
    return {"rule_id": f.rule_id, "headline": headline, "why": why, "next_step": step,
            "evidence": list(f.evidence), "tokens_at_stake": f.tokens_at_stake, "confidence": f.confidence}
