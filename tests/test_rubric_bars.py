"""Scoring v5: bars of 0-5 per point, the graded score, and what memory fills in.

The labelled examples are four graded website prompts (tests/fixtures/graded_prompts.jsonl); the
mod checks the same file through mod/hooks/golden-cases.ts (GRADED).
"""

import json
from pathlib import Path

import pytest

from headroom.rubric import RULES
from headroom.rubric.engine import add_line, decide, known_bars, score, score10_of, shown_score

ROOT = Path(__file__).resolve().parent.parent
GRADED = [
    json.loads(line)
    for line in (ROOT / "tests" / "fixtures" / "graded_prompts.jsonl").read_text(encoding="utf-8").splitlines()
    if line.strip()
]


@pytest.mark.parametrize("case", GRADED, ids=[c["id"] for c in GRADED])
def test_the_website_prompts_get_their_graded_score(case):
    s = score(case["prompt"])
    bars = {p: s.points[p].bars for p in RULES.points}
    assert case["score_min"] <= s.score10 <= case["score_max"], (s.score10, bars)
    assert [p for p in RULES.points if bars[p] > 0] == case["covered"], bars
    for point, most in case["bars_max"].items():
        assert bars[point] <= most, (point, bars)
    assert s.covered == len(case["covered"])
    assert decide(case["prompt"]).verdict == case["verdict"]
    assert [p for p in RULES.points if s.points[p].met] == case["met"]


NEGATIVES = [c for c in GRADED if c["id"].startswith("graded-not-")]


@pytest.mark.parametrize("case", NEGATIVES, ids=[c["id"] for c in NEGATIVES])
def test_a_trigger_rule_never_meets_a_point_in_a_labelled_negative(case):
    """Scoring v5: 'can you run 3 tests', 'add a toggle to generate images', 'fix the
    budget: field' and the like must not turn a hold into a tip."""
    text = case["prompt"]
    for point, pattern in RULES.bars.met_by.items():
        assert not pattern.search(text), (point, pattern.search(text))


def test_the_score_is_mostly_coverage_and_a_little_depth():
    """score10 = 10 x (0.8 x covered/7 + 0.2 x bars/35), one decimal."""
    assert score10_of({}) == 0.0
    assert score10_of({"goal": 1}) == 1.2
    assert score10_of({"goal": 2}) == 1.3
    assert score10_of({"goal": 1, "where": 1, "context": 1}) == 3.6
    assert score10_of({p: 1 for p in RULES.points}) == 8.4
    assert score10_of({p: 5 for p in RULES.points}) == 10.0
    # A bar past 5 or below 0 counts as 5 or 0.
    assert score10_of({"goal": 9, "where": -2}) == score10_of({"goal": 5})


def test_bars_are_zero_to_five_and_zero_means_not_covered():
    for text in [
        "x",
        "Let's make a web page.",
        "build it: don't, only, never, must, without, at most 3 " * 10,
        "Add a dark mode toggle to src/settings/page.tsx since users currently read at night. "
        "Done when the tests pass. Make it look like the Stripe page. "
        "Do not touch the theme file. First outline the steps, then build it.",
    ]:
        s = score(text)
        bars = [s.points[p].bars for p in RULES.points]
        assert all(0 <= b <= 5 for b in bars)
        assert s.covered == sum(1 for b in bars if b > 0)
        assert s.bars == sum(bars)
        assert s.score10 == score10_of({p: s.points[p].bars for p in RULES.points})
        # A point with a bar is a point the rules meet.
        assert all(s.points[p].met for p in RULES.points if s.points[p].bars > 0)


def test_a_bare_request_has_no_goal_bar_but_keeps_its_verdict():
    """'I want to build a website' scores 0/10; the hold is the same as before (fewer than 3 points)."""
    for text in ["I want to build a Website", "Let's make a web page.", "build an app", "Please create a new website!"]:
        s = score(text)
        assert s.points["goal"].met, text  # the v4 rule still meets Goal: verdicts don't move
        assert s.points["goal"].bars == 0 and s.score10 == 0.0, text
        assert decide(text).verdict == "hold"
        # One meaning for the user: Goal is still to say, so it is named first.
        assert s.missing[0] == "goal" and s.covered == 0, text
        assert add_line(s).startswith(f"{RULES.labels['goal'].lower()} ("), text
    # Anything specific about the thing to build gives Goal its bar.
    for text in ["build a settings page", "I want to build a website for my coding portfolio", "make a web page for the bakery"]:
        assert score(text).points["goal"].bars >= 1, text


def test_each_further_detail_of_a_point_adds_a_bar():
    one = score("Add a toggle. Do not touch the theme file.").points["constraints"]
    more = score("Add a toggle. Do not touch the theme file, only use CSS, no new dependencies, keep it under 50 lines.")
    assert one.bars == 1
    assert more.points["constraints"].bars >= 4
    # A trigger word from the list adds a bar only to a point that is already met.
    assert score("build a settings page with good performance").points["constraints"].bars == 0
    assert score("build a settings page; don't add deps, performance matters").points["constraints"].bars == 2


def test_a_trigger_word_with_a_real_object_meets_its_point():
    """Trigger words count when they say something: 'Audience: ...', 'the budget is $50'."""
    assert score("build a quiz page. Audience: 8th graders who are new to algebra").points["context"].met
    assert score("build a quiz page. The budget is $50 a month for hosting").points["constraints"].met
    assert score("build a quiz page. Expected output: a single HTML file").points["done"].met
    assert score("build a quiz page and deploy it to Netlify").points["where"].met
    assert score("build a quiz page; I have 12 questions written already").points["context"].met
    # A bare trigger word does not, nor a platform in a story or a request to export.
    assert not score("build a quiz page for my audience").points["context"].met
    assert not score("build a quiz page with a nice format").points["done"].met
    assert not score("Background: we just moved from Firebase to Supabase.").points["where"].met
    assert not score("Model it on Vercel's account page.").points["where"].met
    assert not score("Users must be able to export their data as CSV.").points["done"].met


def test_memory_tops_bars_up_and_counts_in_the_shown_score():
    """Memory and project info fill bars and count in the number, shown separately."""
    s = score("Let's make a web page for the bakery")
    own = {p: s.points[p].bars for p in RULES.points}
    assert own["where"] == 0
    known = known_bars(s, {"where": 2, "context": 1, "goal": 1})
    # Only what the prompt lacks: Goal already has its own bar, so memory adds nothing there.
    assert known["where"] == 2 and known["context"] == 1 and known["goal"] == max(0, 1 - own["goal"])
    assert shown_score(s, {"where": 2, "context": 1}) == score10_of(
        {p: own[p] + known[p] for p in RULES.points if p != "goal"} | {"goal": own["goal"]}
    )
    assert shown_score(s, {"where": 2}) > s.score10
    # No memory, or memory below what the prompt already gives: the prompt's own score.
    assert shown_score(s, {}) == s.score10
    assert shown_score(s, {"goal": own["goal"]}) == s.score10
    # Never more than 5 bars on a point, prompt and memory together.
    full = score("Add a toggle. Do not touch the theme file, only use CSS, no new dependencies, keep it under 50 lines.")
    assert full.points["constraints"].bars + known_bars(full, {"constraints": 5})["constraints"] == 5
    assert known_bars(full, {"constraints": 99, "speed": 3}) == known_bars(full, {"constraints": 5})


def test_memory_never_changes_the_verdict():
    """Hold, tip and quiet stay the prompt's own: decide() has no memory input at all (`level` is
    the person's answer in the tour, which sets the hold threshold, not memory)."""
    import inspect

    assert list(inspect.signature(decide).parameters) == ["text", "claude_last", "project", "rules", "level"]


def test_the_rule_file_lists_trigger_words_for_every_point():
    bars = RULES.raw["bars"]
    assert bars["max"] == 5
    assert bars["covered_percent"] + bars["bars_percent"] == 100
    for section in ("triggers", "met_by", "details", "specifics"):
        assert set(bars[section]) <= set(RULES.points), section
    assert set(bars["triggers"]) == set(RULES.points)
    for name, pattern in [*bars["triggers"].items(), *bars["met_by"].items(), ("bare_goal", bars["bare_goal"])]:
        assert pattern["why"].strip(), name
    for section in (bars["details"], bars["specifics"], RULES.raw["vague"]):
        for point, patterns in section.items():
            for pattern in patterns:
                assert pattern["why"].strip(), point


def test_a_number_is_a_finished_product_detail_only_with_a_unit_or_a_limit():
    """Scoring v5: a plain number, a port, an address or a list marker is no measure."""
    base = "build a settings page. Done when the tests pass"

    def done(extra):
        return score(f"{base}{extra}").points["done"].bars

    plain = done(".")
    assert done(" and it loads in under 200 ms with 3 pages.") == plain + 2
    assert done(" in < 200 ms.") == plain + 1
    assert done(" on localhost:3000 and 10.0.0.1.") == plain
    assert done(" for 3.") == plain
    # A numbered list is a plan, not a measure of the result.
    assert done(".\n1. read the code\n2. add the page\n3. run it") == plain
    assert score(f"{base}.\n1. read the code\n2. add the page").points["plan"].bars >= 1


EMOJI = "\U0001f600"


def test_an_emoji_counts_as_two_characters_as_in_the_mod():
    """Scoring v5: JavaScript counts UTF-16 units, so a limit like {0,60} must see an
    emoji (one character outside the BMP) as two in Python too."""
    # 31 emoji are 62 units: past the 60 the experience rule allows, so no Context from it.
    long = "I've been building " + EMOJI * 31 + " sites for 5 years. Build a page in src/a.ts"
    short = "I've been building " + EMOJI * 29 + " for 5 years. Build a page in src/a.ts"  # 60 units
    assert not score(long).points["context"].met and decide(long).verdict == "hold"
    assert score(short).points["context"].met
    # Matches come back as ordinary text, emoji whole, never half of one.
    s = score(f'Build a page like "{EMOJI}" in src/a.ts, e.g. "x{EMOJI}"')
    found = [m for p in RULES.points for m in s.points[p].matches]
    assert found and not any(0xD800 <= ord(c) <= 0xDFFF for m in found for c in m)
