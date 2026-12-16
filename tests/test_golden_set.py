"""Checks that the golden prompt set follows the verdict rules in tests/fixtures/README.md."""
import json
import re
from pathlib import Path

import pytest

FIXTURE = Path(__file__).parent / "fixtures" / "golden_prompts.jsonl"
POINTS = ["goal", "where", "context", "done", "example", "constraints", "plan"]
BUILD_VERBS = ["build", "make", "create", "add", "implement", "write", "fix", "refactor",
               "migrate", "set up", "redesign", "convert", "rewrite", "integrate"]
PATH_RE = re.compile(r"(?<!\S)(?!/)[\w.-]*/[\w./-]*|\b[\w-]+\.(?:py|ts|tsx|js|md|html|css|csv|sql|json|png)\b")

CASES = [json.loads(line) for line in FIXTURE.read_text(encoding="utf-8").splitlines() if line.strip()]


def is_complex(prompt: str) -> bool:
    text = prompt.lower()
    words = len(prompt.split())
    verb = any(re.search(rf"\b{re.escape(v)}\b", text) for v in BUILD_VERBS)
    paths = len(set(PATH_RE.findall(prompt)))
    return words >= 25 or verb or paths >= 2


def test_ids_unique():
    ids = [c["id"] for c in CASES]
    assert len(ids) == len(set(ids))


def test_every_verdict_is_covered():
    assert {c["expected"]["verdict"] for c in CASES} == {"bypass", "pass", "silent", "nudge", "hold"}


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_case_follows_rules(case):
    exp = case["expected"]
    if exp["role"] != "task":
        assert exp["verdict"] == ("hold" if exp["role"] == "vague_rejection" else "bypass")
        assert exp["points"] is None and exp["met"] is None
        if exp["role"] == "slash":
            assert case["prompt"].startswith("/")
        return
    pts = exp["points"]
    assert list(pts) == POINTS
    met = sum(pts.values())
    assert exp["met"] == met
    assert exp["score_10"] == round(met / 7 * 10, 1)
    assert len(exp["missing"]) == 7 - met
    assert exp["complex"] == is_complex(case["prompt"].removesuffix("!!").strip())
    if case["prompt"].endswith("!!") or not exp["complex"]:
        expected = "pass"
    elif met < 3:
        expected = "hold"
    elif met <= 4:
        expected = "nudge"
    else:
        expected = "silent"
    assert exp["verdict"] == expected
