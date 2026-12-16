"""Checks the benchmark examples follow the 0-2 quality scale and the mod's verdict rules."""
import json
from pathlib import Path

import pytest

FIXTURE = Path(__file__).parent.parent / "benchmarks" / "prompt_quality.jsonl"
POINTS = ["goal", "where", "context", "done", "example", "constraints", "plan"]
EXAMPLES = [json.loads(line) for line in FIXTURE.read_text(encoding="utf-8").splitlines() if line.strip()]
COUNTS = {"bypass": 3, "follow_up": 1, "ineffective": 2, "partial": 2, "strong": 4}


def test_category_counts_and_variety():
    cats = [e["category"] for e in EXAMPLES]
    assert {c: cats.count(c) for c in COUNTS} == COUNTS
    assert len({e["task_type"] for e in EXAMPLES}) >= 8


@pytest.mark.parametrize("e", EXAMPLES, ids=[e["id"] for e in EXAMPLES])
def test_example_is_consistent(e):
    assert e["output_is_synthetic"] is True
    mod = e["mod"]
    if e["category"] == "bypass":
        assert e["rubric"] is None and e["quality"] is None
        assert mod["verdict"] == "bypass" and len(e["prompt"].split()) < 10 and e["context"]["claude_last"]
        return
    rub = e["rubric"]
    assert list(rub) == POINTS
    applicable = [r["score"] for r in rub.values() if r["score"] != "n/a"]
    assert all(s in (0, 1, 2) for s in applicable)
    q = e["quality"]
    assert q["earned"] == sum(applicable) and q["possible"] == 2 * len(applicable)
    assert q["percent"] == round(100 * q["earned"] / q["possible"])
    assert q["class"] == ("poor" if q["percent"] < 50 or q["critical_failure"] else "partial" if q["percent"] < 80 else "strong")
    if e["category"] == "follow_up":
        assert mod["role"] == "vague_rejection" and mod["verdict"] == "hold" and e["improved_prompt"]
        return
    yes = {k: rub[k]["score"] in (1, 2) for k in POINTS}  # partly met counts for the mod
    assert mod["points_yes"] == yes and mod["met"] == sum(yes.values())
    assert mod["score_10"] == round(mod["met"] / 7 * 10, 1)
    met = mod["met"]
    assert mod["verdict"] == ("hold" if met < 3 else "nudge" if met <= 4 else "silent")
    if e["category"] in ("ineffective", "partial"):
        assert e["improved_prompt"]
    if e["category"] == "partial":
        assert e["improved_output"] and e["how_agent_improved"]
