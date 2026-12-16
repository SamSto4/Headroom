"""The advisor's three detectors: each fires at its threshold and not just below it, and stays
silent on empty or thin data. Made-up numbers only."""

from datetime import UTC, datetime

from headroom.advisor import rules
from headroom.advisor.inputs import Inputs
from headroom.memory.profile import Profile, PointStat

NOW = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)
POINTS = ("goal", "where", "context", "done", "example", "constraints", "plan")
LABELS = {"goal": "Goal", "where": "Where", "context": "Context", "done": "Finished product",
          "example": "Example", "constraints": "Constraints", "plan": "Plan"}


def make_profile(tasks=30, enough=True, **by_point):
    """A profile where `by_point` maps a point to (miss_rate, missed); the rest miss nothing."""
    stats = [
        PointStat(p, LABELS[p], *(by_point.get(p, (0.0, 0))), tasks) for p in POINTS
    ]
    return Profile(
        now="2026-12-09T12:00:00Z", half_life_days=14.0, rules_version=1, tasks=tasks,
        weighted_tasks=float(tasks), complex_tasks=tasks // 2, average=5.0, complex_average=4.0,
        enough_data=enough, points=stats, weakest=[], coach={},
    )


def startup(median=10_000, share=10, **more):
    return {"days": 7, "empty": False, "chats": 12, "continued": 0, "median": median, "largest": median * 2,
            "carried": 500_000, "total": 5_000_000, "share": share,
            "projects": [{"project": "shop", "chats": 6, "median": median + 1_000}], **more}


def tax(share=5, big=0, **more):
    return {"days": 7, "empty": False, "tasks": 9, "tax": 300_000, "total": 6_000_000, "share": share,
            "median_carried": 40_000, "big": big, "big_at": 100_000, "projects": [], **more}


EMPTY_STARTUP = {"days": 7, "empty": True, "chats": 0, "continued": 0, "median": None, "largest": None,
                 "carried": 0, "total": 0, "share": None, "projects": []}
EMPTY_TAX = {"days": 7, "empty": True, "tasks": 0, "tax": 0, "total": 0, "share": None,
             "median_carried": None, "big": 0, "big_at": 100_000, "projects": []}


def make_inputs(profile=None, start=None, tx=None, skills=("grill-me", "handoff", "caveman")):
    return Inputs(
        profile=profile or make_profile(), startup=start or EMPTY_STARTUP, tax=tx or EMPTY_TAX,
        skills=frozenset(skills), days=7, now=NOW,
    )


# ---------- missed-points ----------


def test_a_point_missed_at_the_threshold_is_reported_and_just_below_is_not():
    at = rules.missed_points(make_inputs(make_profile(context=(0.40, 3))))
    assert [f.rule_id for f in at] == ["missed-context"]
    assert rules.missed_points(make_inputs(make_profile(context=(0.39, 12)))) == []
    assert rules.missed_points(make_inputs(make_profile(context=(0.90, 2)))) == []  # too few misses


def test_missed_points_report_only_the_two_worst_one_finding_each():
    found = rules.missed_points(make_inputs(make_profile(
        goal=(0.5, 15), where=(0.9, 27), plan=(0.7, 21), done=(0.45, 13))))
    assert [f.rule_id for f in found] == ["missed-where", "missed-plan"]
    f = found[0]
    assert f.facts["point"] == "where" and f.facts["missed"] == 27 and f.facts["tasks"] == 30
    assert f.facts["miss_pct"] == 90
    assert f.tokens_at_stake is None
    assert f.evidence == ["missed Where in 27 of 30 tasks"]


def test_missed_points_confidence_rises_with_tasks_and_caps_at_one():
    few = rules.missed_points(make_inputs(make_profile(tasks=15, goal=(0.6, 9))))[0]
    many = rules.missed_points(make_inputs(make_profile(tasks=60, goal=(0.6, 36))))[0]
    assert few.confidence == 0.5 and many.confidence == 1.0


def test_missed_points_are_silent_without_enough_data():
    assert rules.missed_points(make_inputs(make_profile(tasks=6, enough=False, goal=(0.9, 5)))) == []
    assert rules.missed_points(make_inputs(make_profile(tasks=0, enough=False))) == []


# ---------- heavy-startup ----------


def test_heavy_startup_fires_at_median_threshold_not_below():
    assert rules.heavy_startup(make_inputs(start=startup(median=24_999, share=39))) == []
    f = rules.heavy_startup(make_inputs(start=startup(median=25_000, share=39)))
    assert [x.rule_id for x in f] == ["heavy-startup"]


def test_heavy_startup_fires_on_share_alone():
    assert rules.heavy_startup(make_inputs(start=startup(median=5_000, share=39))) == []
    assert len(rules.heavy_startup(make_inputs(start=startup(median=5_000, share=40)))) == 1


def test_heavy_startup_facts_and_stake():
    f = rules.heavy_startup(make_inputs(start=startup(median=30_000, share=45)))[0]
    assert f.facts == {"median": 30_000, "largest": 60_000, "share": 45, "chats": 12, "carried": 500_000,
                       "project": "shop", "project_median": 31_000}
    assert f.tokens_at_stake == 500_000
    assert 0 < f.confidence <= 1


def test_heavy_startup_is_silent_on_empty_data():
    assert rules.heavy_startup(make_inputs(start=EMPTY_STARTUP)) == []
    assert rules.heavy_startup(make_inputs(start=startup(median=99_000, empty=True))) == []


def test_heavy_startup_without_a_project_row_leaves_the_project_out():
    f = rules.heavy_startup(make_inputs(start=startup(median=30_000, projects=[])))[0]
    assert "project" not in f.facts and "project_median" not in f.facts


# ---------- long-chats ----------


def test_long_chats_fire_at_share_threshold_not_below():
    assert rules.long_chats(make_inputs(tx=tax(share=19, big=2))) == []
    f = rules.long_chats(make_inputs(tx=tax(share=20, big=2)))
    assert [x.rule_id for x in f] == ["long-chats"]


def test_long_chats_fire_on_big_carry_count_alone():
    assert rules.long_chats(make_inputs(tx=tax(share=1, big=2))) == []
    assert len(rules.long_chats(make_inputs(tx=tax(share=1, big=3)))) == 1


def test_long_chats_facts_and_stake():
    f = rules.long_chats(make_inputs(tx=tax(share=25, big=4)))[0]
    assert f.facts == {"share": 25, "tax": 300_000, "big": 4, "big_at": 100_000, "tasks": 9}
    assert f.tokens_at_stake == 300_000
    assert f.evidence  # at least one plain line


def test_long_chats_are_silent_on_empty_data_or_a_missing_share():
    assert rules.long_chats(make_inputs(tx=EMPTY_TAX)) == []
    assert rules.long_chats(make_inputs(tx=tax(share=None, big=0))) == []


def test_every_threshold_sits_in_one_block_at_the_top():
    names = ("MISSED_RATE", "MISSED_MIN", "MISSED_MAX", "STARTUP_MEDIAN", "STARTUP_SHARE", "TAX_SHARE", "TAX_BIG")
    assert all(hasattr(rules, n) for n in names)


def test_detect_runs_all_three():
    inputs = make_inputs(make_profile(goal=(0.9, 27)), startup(median=30_000), tax(share=30))
    assert {f.rule_id for f in rules.detect(inputs)} == {"missed-goal", "heavy-startup", "long-chats"}


# ---------- fixes ----------


def test_the_quoted_share_is_the_raw_one_next_to_the_raw_counts():
    """A recent run of misses lifts the weighted rate to 0.6, but 3 of 10 is quoted as 30%."""
    found = rules.missed_points(make_inputs(make_profile(tasks=10, context=(0.60, 3))))
    assert found[0].facts["miss_pct"] == 30


def test_chats_with_no_project_name_are_never_named_other():
    s = startup(median=40_000, projects=[{"project": "Other", "chats": 6, "median": 41_000}])
    facts = rules.heavy_startup(make_inputs(start=s))[0].facts
    assert "project" not in facts
