"""The v1 skill pack and its nudge catalog stay small, valid and consistent."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "skills"
SKILLS = {"caveman", "handoff", "grill-me", "debug-loop", "done-when", "read-lean", "scope-lock", "compress-memory",
          "small-task"}
# Skills whose nudge needs a metric the mod does not compute yet (the new nudges are
# the next piece of work). Each leaves this set when its catalog entry ships.
AWAITING_NUDGE = {"debug-loop", "done-when", "read-lean", "scope-lock", "compress-memory", "small-task"}
# The closed list of metrics a nudge rule may use. Adding one needs a code change.
METRICS = {"window_use_ratio", "context_fill", "topic_changed", "complex_prompt_missing_plan"}
OPS = {">=", ">", "<=", "<", "=="}


def _front_matter(skill):
    text = (ROOT / skill / "SKILL.md").read_text(encoding="utf-8")
    m = re.match(r"---\n(.*?)\n---\n", text, re.S)
    assert m, f"{skill}: no front matter"
    return dict(line.split(": ", 1) for line in m.group(1).splitlines())


def test_pack_is_exactly_the_agreed_skills():
    found = {p.name for p in ROOT.iterdir() if p.is_dir()}
    assert found == SKILLS


def test_descriptions_are_25_words_or_fewer():
    for skill in SKILLS:
        fm = _front_matter(skill)
        assert fm["name"] == skill
        assert len(fm["description"].split()) <= 25, skill


def test_nudge_catalog_is_valid():
    catalog = json.loads((ROOT / "nudges.json").read_text(encoding="utf-8"))
    ids = set()
    for n in catalog["nudges"]:
        assert n["id"] not in ids
        ids.add(n["id"])
        assert n["skill"] in SKILLS
        assert 0 <= n["holdout"] <= 1
        assert n["cooldown_prompts"] >= 1 and n["max_per_session"] >= 1
        assert len(n["message"].split()) <= 20
        cond = n["when"]
        assert cond["metric"] in METRICS
        if cond["metric"] in {"window_use_ratio", "context_fill"}:
            assert cond["op"] in OPS and isinstance(cond["value"], (int, float))
        else:
            assert cond["op"] == "==" and cond["value"] is True
    assert {n["skill"] for n in catalog["nudges"]} == SKILLS - AWAITING_NUDGE  # every other skill has a trigger


def test_context_fill_nudge_is_data_only_at_70_percent():
    """A long chat suggests /handoff then /clear at 70% full. Catalog entry only, no mod code."""
    catalog = json.loads((ROOT / "nudges.json").read_text(encoding="utf-8"))
    entry = next(n for n in catalog["nudges"] if n["id"] == "handoff-on-context-fill")
    assert entry["skill"] == "handoff"
    assert entry["when"] == {"metric": "context_fill", "op": ">=", "value": 0.7}
    assert "/handoff" in entry["message"] and "/clear" in entry["message"]
    ids = [n["id"] for n in catalog["nudges"]]
    assert ids.index("handoff-on-topic-change") < ids.index("handoff-on-context-fill")  # a new topic's message wins


def test_every_skill_is_short_and_plain():
    """Small versions: a skill is read whole when it runs, so it stays short; no
    exclamation marks; nothing loaded from the internet."""
    for skill in SKILLS:
        text = (ROOT / skill / "SKILL.md").read_text(encoding="utf-8")
        assert len(text.splitlines()) <= 30, skill
        assert len(text.split()) <= 320, skill
        assert "!" not in text.replace("!=", ""), skill
        assert "http://" not in text and "https://" not in text, skill
        assert text.startswith(f"---\nname: {skill}\n"), skill


def test_handoff_gives_a_resume_prompt():
    text = (ROOT / "handoff" / "SKILL.md").read_text(encoding="utf-8")
    assert "resume prompt" in text and "HANDOFF.md" in text
