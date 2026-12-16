"""The person's level: a small weight on the number, beginners held less and shown
GOOD examples, experts given shorter tips. No level (null) is exactly as before (docs/rubric.md
'User level')."""

import json
from pathlib import Path

import pytest

from headroom.analytics import holds, moments, nudges
from headroom.rubric.engine import (
    add_line,
    decide,
    level_factor,
    level_rule,
    level_score,
    score,
    shown_score,
    tip_line,
)
from headroom.rubric.rules import RULES

# 3 points met, 3.7/10 (the graded website prompts): a tip at every level.
PORTFOLIO = "I want to build a website for my coding portfolio in which I have 3 projects and deploy it to Vercel"
# 2 points met, 2.5/10: held with no level, a tip for levels 1 and 2.
TOGGLE = "add a toggle to generate images in src/gallery.tsx"
# A bare request: Goal met for the verdict, but no bar, so 0/10.
BARE = "I want to build a Website"


def test_the_rule_file_gives_each_level_its_settings():
    assert {n: (lv.score_factor, lv.hold_below, lv.examples, lv.short_tip) for n, lv in RULES.levels.items()} == {
        1: (1.10, 2, True, False),
        2: (1.05, 2, True, False),
        3: (1.00, 3, True, False),
        4: (0.95, 3, False, True),
    }
    assert "_about" in RULES.raw["levels"]


@pytest.mark.parametrize("level, factor", [(None, 1.0), (1, 1.10), (2, 1.05), (3, 1.0), (4, 0.95)])
def test_level_factor(level, factor):
    assert level_factor(level) == factor


def test_no_level_is_as_before():
    rule = level_rule(None)
    assert (rule.score_factor, rule.hold_below, rule.examples, rule.short_tip) == (
        1.0,
        RULES.limits["hold_below"],
        True,
        False,
    )


@pytest.mark.parametrize(
    "value, level, shown",
    [
        (3.7, 1, 4.1),  # 4.07
        (3.7, 2, 3.9),  # 3.885
        (3.7, 3, 3.7),
        (3.7, 4, 3.5),  # 3.515
        (3.7, None, 3.7),
        (2.5, 1, 2.8),  # 2.75: half rounds up, in whole numbers, as in the mod
        (4.5, 1, 5.0),  # 4.95
        (3.0, 2, 3.2),  # 3.15
        (1.0, 4, 1.0),  # 0.95
        (9.0, 1, 9.9),
        (9.5, 1, 10.0),  # 10.45: never past 10
        (10.0, 2, 10.0),
        (10.0, 4, 9.5),
        (0.0, 1, 0.0),  # 0 stays 0
        (0.0, 4, 0.0),
    ],
)
def test_level_score(value, level, shown):
    assert level_score(value, level) == shown


def test_every_score_and_level_stays_between_0_and_10():
    for tenths in range(101):
        for level in (None, 1, 2, 3, 4):
            got = level_score(tenths / 10, level)
            assert 0 <= got <= 10
            assert got == round(got, 1)
            if level is None or level == 3:
                assert got == tenths / 10


def test_shown_score_weights_memory_too():
    result = score(PORTFOLIO)
    assert shown_score(result, {}) == result.score10 == 3.7
    assert shown_score(result, {}, level=1) == 4.1
    assert shown_score(result, {}, level=4) == 3.5
    with_memory = shown_score(result, {"constraints": 2})
    assert with_memory > 3.7
    assert shown_score(result, {"constraints": 2}, level=1) == level_score(with_memory, 1)


def test_the_verdict_and_score_ignore_the_level_except_for_the_hold():
    for level in (None, 1, 2, 3, 4):
        d = decide(PORTFOLIO, level=level)
        assert d.verdict == "nudge"
        assert d.score.score10 == 3.7  # the prompt's own score, as logged
        assert d.level == level


@pytest.mark.parametrize("level, verdict", [(None, "hold"), (1, "nudge"), (2, "nudge"), (3, "hold"), (4, "hold")])
def test_hold_below_per_level(level, verdict):
    d = decide(TOGGLE, level=level)
    assert d.score.met == 2
    assert d.verdict == verdict


def test_one_point_is_held_at_every_level():
    for level in (None, 1, 2, 3, 4):
        d = decide(BARE, level=level)
        assert (d.verdict, d.score.met, d.score.score10) == ("hold", 1, 0.0)
        assert shown_score(d.score, {}, level=level) == 0.0


def test_a_strong_prompt_is_quiet_at_every_level():
    text = "\n".join(
        [
            "Fix the login bug in src/auth/login.ts: users get logged out after 5 minutes.",
            "It is for our internal admin tool; today the session cookie expires too early.",
            "Done means a session lasts 8 hours and the login tests pass.",
            "For example, like the refresh flow in src/auth/refresh.ts.",
            "Don't touch the database schema. First write a plan, then make the change.",
        ]
    )
    for level in (None, 1, 2, 3, 4):
        assert decide(text, level=level).verdict == "silent"


def test_a_small_task_passes_and_carries_the_level():
    for level in (None, 1, 4):
        d = decide("rename getUser to fetchUser in src/api/user.ts", level=level)
        assert (d.verdict, d.level) == ("pass", level)
    assert decide("yes", level=4).level is None  # not scored: no level


def test_a_vague_rejection_is_held_at_every_level():
    for level in (None, 1, 2, 3, 4):
        d = decide("no, that's wrong", "Here is the new header. Does it look right?", level=level)
        assert (d.verdict, d.role) == ("hold", "vague_rejection")


def test_experts_get_a_short_tip():
    result = score(PORTFOLIO)
    assert tip_line(result, level=4) == "3.5/10. Tip: add finished product and constraints."
    assert add_line(result, level=4) == "finished product and constraints"


def test_everyone_else_gets_the_full_tip():
    result = score(PORTFOLIO)
    full = "add finished product (what does done look like for the website) and constraints (what must not change around it)."
    assert tip_line(result) == f"3.7/10. Tip: {full}"
    assert tip_line(result, level=3) == f"3.7/10. Tip: {full}"
    assert tip_line(result, level=2) == f"3.9/10. Tip: {full}"
    assert tip_line(result, level=1) == f"4.1/10. Tip: {full}"
    assert add_line(result, level=1) == add_line(result)


def test_examples_are_shown_to_all_but_experts():
    assert [level_rule(level).examples for level in (None, 1, 2, 3, 4)] == [True, True, True, True, False]
    assert [level_rule(level).short_tip for level in (None, 1, 2, 3, 4)] == [False, False, False, False, True]


def test_no_level_changes_nothing_on_the_labelled_prompts():
    rows = [json.loads(line) for line in (Path(__file__).parent / "fixtures" / "graded_prompts.jsonl").read_text().splitlines() if line.strip()]
    for row in rows:
        before, after = decide(row["prompt"]), decide(row["prompt"], level=None)
        assert before == after
        if before.score is not None:
            assert shown_score(before.score, {}) == before.score.score10
            assert tip_line(before.score) == tip_line(before.score, level=None)


def test_a_mod_log_entry_with_a_level_reads_fine(tmp_path):
    folder = tmp_path / "mod-log"
    folder.mkdir()
    base = {"session": "s", "kind": "task", "met": 2, "missing": ["context"], "rules_version": RULES.version}
    lines = [
        {**base, "t": "2026-12-09T10:00:00Z", "event": "hold", "score10": 2.5, "level": 4},
        {**base, "t": "2026-12-09T10:01:00Z", "event": "sent_edited", "verdict": "nudge", "score10": 3.7, "level": 4},
        {**base, "t": "2026-12-09T10:02:00Z", "event": "tip", "score10": 3.7, "level": 1},
    ]
    (folder / "s.jsonl").write_text("".join(json.dumps(x) + "\n" for x in lines), encoding="utf-8")
    entries = holds.read(folder)
    assert [e["level"] for e in entries] == [4, 4, 1]
    summary = holds.summarize(entries)
    assert summary["holds"] == 1
    assert summary["edited"] == 1


def test_every_reader_of_the_mod_log_takes_an_entry_with_a_level(tmp_path):
    folder = tmp_path / holds.LOG_DIR
    folder.mkdir()
    base = {"kind": "task", "met": 2, "missing": ["context"], "rules_version": RULES.version, "level": 1}
    lines = [
        {**base, "t": "2026-12-09T10:00:00Z", "event": "hold", "score10": 2.5},
        {"t": "2026-12-09T10:01:00Z", "event": "sent_same", "via": "enter"},
        {**base, "t": "2026-12-09T10:02:00Z", "event": "tip", "score10": 3.7},
        {"t": "2026-12-09T10:03:00Z", "event": "nudge", "nudge_id": "plan-first", "skill": "grill-me", "shown": True},
    ]
    (folder / "s.jsonl").write_text("".join(json.dumps(x) + "\n" for x in lines), encoding="utf-8")
    found = moments.find(None, moments.read_log(tmp_path), days=None)
    assert found["held"]["count"] == 1
    assert found["held"]["rows"][0]["score10"] == 2.5  # the prompt's own score, as logged
    assert [e["event"] for e in nudges.read(folder)] == ["nudge"]
