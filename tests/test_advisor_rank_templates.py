"""Ranking, the cap, and the templates: numbers only from the facts, one next step, and no skill
named that Headroom does not ship (or Claude Code does not have built in)."""

import re

import pytest
from test_advisor_rules import make_inputs, make_profile, startup, tax

from headroom.advisor import fmt, rank, rules, templates
from headroom.advisor.findings import Finding


def f(rule_id, confidence=0.5, stake=None):
    return Finding(rule_id, {}, [], stake, confidence)


# ---------- rank ----------


def test_rank_sorts_by_confidence_then_stake_then_rule_id():
    ranked = rank.rank([
        f("b", 0.5, 10), f("a", 0.5, 10), f("c", 0.5, 99), f("n", 0.5, None), f("hi", 0.9, None),
    ])
    assert [x.rule_id for x in ranked] == ["hi", "c", "a", "b", "n"]


def test_rank_keeps_at_most_five():
    ranked = rank.rank([f(f"r{i}", i / 10) for i in range(8)])
    assert len(ranked) == 5 == rank.MAX_ADVICE
    assert ranked[0].rule_id == "r7"


def test_rank_of_nothing_is_nothing():
    assert rank.rank([]) == []


# ---------- fmt ----------


def test_num_uses_thousands_separators():
    assert fmt.num(1234567) == "1,234,567" and fmt.num(950) == "950"


def test_approx_rounds_big_values_and_says_about():
    assert fmt.approx(28_431) == "about 28,000"
    assert fmt.approx(1_234_567) == "about 1,200,000"
    assert fmt.approx(950) == "950"  # small values are exact
    assert fmt.approx(30_000) == "30,000"  # already round: no "about"


def test_short_rounds_big_counts_like_analytics():
    assert fmt.short(110_000) == "110k" and fmt.short(1_200_000) == "1.2M" and fmt.short(950) == "950"
    assert fmt.short(31_234) == "31.2k" and fmt.short(30_000) == "30k" and fmt.short(12_400) == "12.4k"
    assert fmt.short(999_999) == "1M" and fmt.short(99_960) == "100k"  # rounding up moves to the next unit
    assert fmt.short(2_500_000_000) == "2.5B" and fmt.short(0) == "0"


def test_short_rounds_halves_up_as_the_page_does():
    # JavaScript's Math.round goes half up; Python's round() would go half to even (12.2k).
    assert fmt.short(12_250) == "12.3k" and fmt.short(1_250_000) == "1.3M" and fmt.short(150_500) == "151k"
    assert fmt.short(12_350) == "12.4k" and fmt.short(99_950) == "100k" and fmt.short(999_500) == "1M"
    assert fmt.short(2.5) == "3" and fmt.short(12_249) == "12.2k"


# ---------- templates ----------

ALL = frozenset({"grill-me", "handoff", "caveman"})
ALLOWED_COMMANDS = {"grill-me", "handoff", "caveman", "clear", "headroom"}


def all_findings():
    inputs = make_inputs(
        make_profile(goal=(0.9, 27), context=(0.6, 18), done=(0.5, 15)),
        startup(median=31_234, share=44), tax(share=27, big=4),
    )
    return rules.detect(inputs)


def render(finding, skills=ALL):
    return templates.explain(finding, skills)


def text_of(item):
    return " ".join([item["headline"], item["why"], item["next_step"], *item["evidence"]])


def test_each_rule_family_gets_a_headline_why_and_exactly_one_next_step():
    found = all_findings()
    assert {x.rule_id for x in found} == {"missed-goal", "missed-context", "heavy-startup", "long-chats"}
    for finding in found:
        item = render(finding)
        assert item["headline"] and item["why"] and isinstance(item["next_step"], str) and item["next_step"]
        assert item["rule_id"] == finding.rule_id
        assert "\n" not in item["next_step"]  # one step, one line


@pytest.mark.parametrize("skills", [ALL, frozenset(), frozenset({"handoff"}), frozenset({"grill-me"})])
def test_rendered_text_quotes_only_numbers_that_are_in_the_facts(skills):
    for finding in all_findings():
        item = render(finding, skills)
        allowed = set()
        for v in finding.facts.values():
            if isinstance(v, int | float) and not isinstance(v, bool):
                allowed |= {str(v), fmt.num(int(v)), fmt.approx(int(v)).removeprefix("about "), fmt.short(v)}
        for found in re.findall(r"\d[\d,.]*[kMB]?", text_of(item)):
            assert found.rstrip(",.") in allowed, (finding.rule_id, found, text_of(item))
        if finding.tokens_at_stake:  # the card's corner number comes from the facts too
            assert fmt.short(finding.tokens_at_stake) in allowed, (finding.rule_id, finding.tokens_at_stake)


@pytest.mark.parametrize("skills", [ALL, frozenset(), frozenset({"handoff"}), frozenset({"grill-me"})])
def test_recommendations_name_only_shipped_skills_or_built_in_commands(skills):
    for finding in all_findings():
        text = text_of(render(finding, skills))
        for name in re.findall(r"(?<![\w/.])/([a-z][\w-]*)", text):
            assert name in ALLOWED_COMMANDS, (finding.rule_id, name)
        for name in re.findall(r"`([a-z][\w-]*)`", text):
            assert name in ALLOWED_COMMANDS | {"headroom"}, name


def test_missed_goal_suggests_grill_me_when_installed_else_headroom_skills():
    goal = next(x for x in all_findings() if x.rule_id == "missed-goal")
    assert "/grill-me" in render(goal, ALL)["next_step"]
    without = render(goal, frozenset())["next_step"]
    assert "headroom skills" in without
    assert "Goal" in render(goal)["headline"] or "goal" in render(goal)["headline"].lower()


def test_a_point_without_a_matching_skill_names_the_point_and_no_skill():
    ctx = next(x for x in all_findings() if x.rule_id == "missed-context")
    step = render(ctx)["next_step"]
    assert "context" in step.lower() and "/grill-me" not in step


def test_heavy_startup_names_the_project_and_files_to_trim():
    item = render(next(x for x in all_findings() if x.rule_id == "heavy-startup"))
    assert "shop" in item["next_step"] and "CLAUDE.md" in item["next_step"]
    assert "31.2k" in item["why"]


def test_long_chats_use_handoff_then_clear_and_fall_back_when_handoff_is_missing():
    long = next(x for x in all_findings() if x.rule_id == "long-chats")
    assert "/handoff" in render(long, ALL)["next_step"] and "/clear" in render(long, ALL)["next_step"]
    missing = render(long, frozenset())["next_step"]
    assert "/clear" in missing and "run /handoff" not in missing and "headroom skills" in missing


def test_no_emoji_or_marketing_words_in_the_text():
    for finding in all_findings():
        text = text_of(render(finding))
        assert not re.search(r"[\U0001F000-\U0001FFFF☀-➿]", text)
        assert "!" not in text
        for word in ("unlock", "supercharge", "boost", "powerful", "seamless"):
            assert word not in text.lower()


def test_an_unknown_rule_id_is_refused_not_given_filler():
    with pytest.raises(KeyError):
        templates.explain(Finding("made-up", {}, [], None, 0.5), ALL)


def test_a_point_missed_every_time_says_all_not_about_100_percent():
    from headroom.advisor.findings import Finding

    facts = {"point": "constraints", "label": "constraints", "missed": 24, "tasks": 24, "miss_pct": 100}
    item = templates.explain(Finding("missed-constraints", facts, ["x"], None, 1.0), frozenset())
    assert item["why"].startswith("All 24 scored tasks")
    assert "%" not in item["why"]


# ---------- the card's voice: number first, project names in quotes ----------


def tiers_startup():
    """The approved example: chats load 110k, 37% of all tokens, and "tiers" loads 120k."""
    start = startup(median=110_000, share=37, projects=[{"project": "tiers", "chats": 6, "median": 120_000}])
    return next(x for x in rules.detect(make_inputs(start=start)) if x.rule_id == "heavy-startup")


def test_startup_card_reads_number_first():
    item = render(tiers_startup())
    assert item["why"].startswith("Each chat loads ")
    assert "tokens before you type" in item["why"] and '"tiers"' in item["why"]
    assert "about " not in item["why"]
    assert item["why"] == 'Each chat loads 110k tokens before you type: 37% of all your tokens. "tiers" loads 120k.'
    assert item["next_step"] == 'Trim the CLAUDE.md and skills you rarely use in "tiers".'
    assert item["headline"] == "Every chat starts heavy"


def test_project_names_are_quoted_in_sentences():
    for finding in [*all_findings(), tiers_startup()]:
        project = finding.facts.get("project")
        if not project:
            continue
        item = render(finding)
        for text in (item["why"], item["next_step"]):
            bare = text.replace(f'"{project}"', "")
            assert project not in bare, (finding.rule_id, text)
        assert f'"{project}"' in item["why"]


def test_no_card_says_about_or_often():
    for finding in [*all_findings(), tiers_startup()]:
        item = render(finding)
        for text in (item["headline"], item["why"], item["next_step"]):
            assert not re.search(r"\b(about|often)\b", text, re.IGNORECASE), text


def test_one_task_carried_over_is_singular():
    item = render(Finding("long-chats", {"share": 30, "tax": 1, "big": 1, "big_at": 100_000, "tasks": 3}, [], 1, 0.5))
    assert "1 task carried over 100k tokens" in item["why"]


def test_every_finding_with_a_corner_number_has_it_in_its_facts():
    for finding in [*all_findings(), tiers_startup()]:
        if finding.tokens_at_stake:
            assert finding.tokens_at_stake in finding.facts.values(), finding.rule_id
    assert tiers_startup().facts["carried"] == tiers_startup().tokens_at_stake


def test_a_share_that_rounds_to_0_is_left_out():
    start = startup(median=110_000, share=0)
    item = render(next(x for x in rules.detect(make_inputs(start=start)) if x.rule_id == "heavy-startup"))
    assert "0%" not in item["why"] and item["why"].startswith("Each chat loads 110k tokens before you type.")
    long = Finding("long-chats", {"share": 0.4, "tax": 9, "big": 5, "big_at": 100_000, "tasks": 9}, [], 9, 0.5)
    why = render(long)["why"]
    assert "%" not in why and why == "5 tasks carried over 100k tokens of old work."


def test_long_chats_say_where_the_tokens_went():
    long = next(x for x in all_findings() if x.rule_id == "long-chats")
    assert render(long)["why"].startswith("27% of all your tokens went on re-reading earlier tasks in the same chat.")


def test_no_big_task_means_no_carried_over_sentence():
    # The rule fires on the share alone; "0 tasks carried over 100k tokens" says nothing.
    item = render(Finding("long-chats", {"share": 30, "tax": 9, "big": 0, "big_at": 100_000, "tasks": 12}, [], 9, 0.5))
    assert "carried over" not in item["why"]
    assert item["why"] == "30% of all your tokens went on re-reading earlier tasks in the same chat."


def test_no_big_task_leaves_the_count_out_of_the_evidence():
    found = rules.long_chats(make_inputs(tx=tax(share=30, big=0)))
    assert found and not any("carried over" in e for e in found[0].evidence)
