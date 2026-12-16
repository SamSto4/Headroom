"""The labelled examples: 5 GOOD, 5 ALRIGHT and 5 BAD sentences for each of the 7 points.

Each sentence is scored on its own, for ITS point (tests/fixtures/rubric_examples.jsonl):
- BAD: the point is not met (0 bars);
- ALRIGHT: met, with 1 or 2 bars;
- GOOD: met, with at least 2 bars (3+ is the target), and on average more bars than ALRIGHT.

What separates the tiers is specificity: concrete objects, named tools and files, numbers, scope
words ("exclusively", "without modifying"), measurable criteria ("all tests pass") and an order
("first ... then ... before"). The rules are written to generalise, not to list these sentences,
so a few stay unmet: KNOWN_MISSES names each with a reason (at most 2 per tier per point, none
for BAD). The mod checks the same file through mod/hooks/golden-cases.ts (EXAMPLES).
"""

import json
from pathlib import Path

import pytest

from headroom.rubric import RULES
from headroom.rubric.engine import example_for, score

ROOT = Path(__file__).resolve().parent.parent
EXAMPLES = [
    json.loads(line)
    for line in (ROOT / "tests" / "fixtures" / "rubric_examples.jsonl").read_text(encoding="utf-8").splitlines()
    if line.strip()
]
TIERS = ("good", "alright", "bad")

# Examples the rules leave out on purpose, one line each on why. The TypeScript twin
# (mod/hooks/examples.test.ts) lists the same ids.
KNOWN_MISSES: dict[str, str] = {
    "done-alright-4": "'Add filters to the component.' asks for a feature with no result to check; "
    "if every 'add X' met Finished product, it would be the same point as Goal.",
}


def _bars(row: dict) -> int:
    return score(row["text"]).points[row["point"]].bars


def _meets_its_tier(row: dict) -> bool:
    bars = _bars(row)
    return {"bad": bars == 0, "alright": 1 <= bars <= 2, "good": bars >= 2}[row["tier"]]


def test_the_fixture_has_5_of_each_tier_for_every_point():
    assert len(EXAMPLES) == 105
    for point in RULES.points:
        for tier in TIERS:
            assert len([r for r in EXAMPLES if r["point"] == point and r["tier"] == tier]) == 5, (point, tier)
    assert len({r["id"] for r in EXAMPLES}) == len(EXAMPLES)


def test_known_misses_are_few_and_never_bad():
    rows = {r["id"]: r for r in EXAMPLES}
    assert set(KNOWN_MISSES) <= set(rows)
    for point in RULES.points:
        for tier in ("good", "alright"):
            assert len([i for i in KNOWN_MISSES if rows[i]["point"] == point and rows[i]["tier"] == tier]) <= 2
    assert not [i for i in KNOWN_MISSES if rows[i]["tier"] == "bad"]
    # A known miss really misses: when the rules start meeting it, take it off the list.
    assert [i for i in KNOWN_MISSES if _meets_its_tier(rows[i])] == []


@pytest.mark.parametrize("row", [r for r in EXAMPLES if r["id"] not in KNOWN_MISSES], ids=lambda r: r["id"])
def test_each_example_gets_its_tier_of_bars(row):
    point = score(row["text"]).points[row["point"]]
    if row["tier"] == "bad":
        assert not point.met and point.bars == 0, (row["text"], point.matches)
    elif row["tier"] == "alright":
        assert point.met and 1 <= point.bars <= 2, (row["text"], point.bars, point.matches)
    else:
        assert point.met and point.bars >= 2, (row["text"], point.bars, point.matches)


@pytest.mark.parametrize("point", RULES.points)
def test_good_beats_alright_on_average(point):
    def mean(tier: str) -> float:
        rows = [r for r in EXAMPLES if r["point"] == point and r["tier"] == tier]
        return sum(_bars(r) for r in rows) / len(rows)

    assert mean("good") > mean("alright"), (mean("good"), mean("alright"))


# These must not meet Goal, Constraints, Finished product, Example or Context.
VAGUE_ASKS = [
    "Make my application better.",
    "Keep it simple.",
    "Don't make mistakes.",
    "Make it look good.",
    "Make it like Apple.",
    "This is for a project I'm working on.",
]


@pytest.mark.parametrize("text", VAGUE_ASKS)
def test_a_vague_ask_meets_none_of_the_points_it_sounds_like(text):
    s = score(text)
    for point in ("goal", "constraints", "done", "example", "context"):
        assert not s.points[point].met, (text, point, s.points[point].matches)


def test_the_rule_file_carries_the_labelled_examples():
    """rules.json "examples" holds the fixture's sentences per point and tier, so the product can show one."""
    examples = RULES.raw["examples"]
    assert set(examples) - {"_about"} == set(RULES.points)
    for point in RULES.points:
        for tier in TIERS:
            assert examples[point][tier] == [r["text"] for r in EXAMPLES if r["point"] == point and r["tier"] == tier]


def test_example_for_gives_a_good_example_and_wraps_around():
    for point in RULES.points:
        good = RULES.raw["examples"][point]["good"]
        assert example_for(point) == good[0]
        assert [example_for(point, n) for n in range(len(good))] == good
        assert example_for(point, len(good) + 1) == good[1]
        assert example_for(point, -1) == good[-1]
    with pytest.raises(KeyError):
        example_for("speed")


def test_a_named_product_or_site_alone_counts_as_an_example_but_a_brand_does_not():
    """'like Hacker News.' counts; 'Make it like Apple.' stays BAD (its label)."""
    for text in ("Build a landing page for my app like Linear.", "Build a landing page for my app like Hacker News.",
                 "Build the pricing page like Stripe."):
        assert score(text).points["example"].bars >= 1, text
    for text in ("Make it like Apple.", "Make it like Google.", "Build a landing page like Apple."):
        assert score(text).points["example"].bars == 0, text
