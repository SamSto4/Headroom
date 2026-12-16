"""`headroom profile`: the user profile (made-up store and hold log; counts and point names only)."""

import json
from datetime import UTC, datetime, timedelta

import pytest
from test_holds import entry, sample, write

from headroom import cli, store
from headroom.analytics import holds
from headroom.memory import MIN_TASKS, build_profile
from headroom.memory.profile import report, weight
from headroom.rubric import RULES

NOW = datetime(2026, 12, 4, 12, 0, tzinfo=UTC)
PROMPT_TEXT = "a made-up prompt that must never be printed"
EVIDENCE = "made-up evidence words that must never be printed"


def _add(conn, n, days_ago, met_points=(), verdict="nudge", role="task", version=RULES.version):
    """One typed prompt `days_ago` days before NOW and its score; `met_points` are the points it met."""
    uuid = f"u{n}"
    ts = None if days_ago is None else (NOW - timedelta(days=days_ago)).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    conn.execute(
        "INSERT INTO prompts (uuid, session_id, ts, kind, text, own_text) VALUES (?,?,?,?,?,?)",
        (uuid, "s1", ts, "typed", PROMPT_TEXT, PROMPT_TEXT),
    )
    is_task = role == "task"
    met = len(met_points)
    conn.execute(
        """INSERT INTO prompt_scores (uuid, session_id, rules_version, verdict, role, met, score10,
               goal, "where", context, done, example, constraints, plan, evidence)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            uuid, "s1", version, verdict, role,
            met if is_task else None,
            round(met / 7 * 10, 1) if is_task else None,
            *[(int(p in met_points) if is_task else None) for p in RULES.points],
            json.dumps({p: [EVIDENCE] for p in met_points}),
        ),
    )


ALL_BUT = {p: [q for q in RULES.points if q != p] for p in RULES.points}


@pytest.fixture
def conn(tmp_path):
    c = store.connect(tmp_path / store.DB_NAME)
    yield c
    c.close()


def test_weight_halves_every_half_life():
    assert weight(0) == 1
    assert weight(14) == 0.5
    assert weight(28) == 0.25
    assert weight(7, half_life_days=7) == 0.5
    assert weight(-3) == 1  # a clock running ahead: counts as sent now


def test_a_14_day_old_miss_counts_half(conn):
    _add(conn, 1, 0, ALL_BUT["where"])  # today, missed Where: weight 1
    _add(conn, 2, 14, RULES.points)  # 14 days ago, met everything: weight 0.5
    _add(conn, 3, 14, ALL_BUT["done"])  # 14 days ago, missed Finished product: weight 0.5
    _add(conn, 4, 0, ["goal"], verdict="pass")  # today, a small task, met only Goal
    _add(conn, 5, 1, role="reply", verdict="bypass")  # not a task: left out
    p = build_profile(conn, NOW)

    assert (p.tasks, p.weighted_tasks, p.complex_tasks) == (4, 3.0, 3)
    rates = {s.point: s.miss_rate for s in p.points}
    assert rates["where"] == round(2 / 3, 3)  # today's two misses: (1 + 1) / 3
    assert rates["done"] == round(1.5 / 3, 3)  # half of one old miss plus today's: (0.5 + 1) / 3
    assert rates["goal"] == 0
    missed = {s.point: s.missed for s in p.points}
    assert (missed["where"], missed["done"], missed["goal"]) == (2, 2, 0)
    assert {s.tasks for s in p.points} == {4}
    # Weighted averages: (6*1 + 10*0.5 + 8.6*0.5 + 1.4*1) / 3, and the same without the small task.
    assert p.average == round((8.6 + 5.0 + 4.3 + 1.4) / 3, 1)
    assert p.complex_average == round((8.6 + 5.0 + 4.3) / 2, 1)


def test_weakest_order_and_priority_tie_break(conn):
    # Example and Constraints are missed equally: rules.json priority puts Constraints first,
    # though Example comes first in the rubric's own order.
    for n in range(3):
        _add(conn, n, 2, ["goal", "where", "done", "context", "plan"])
    _add(conn, 9, 2, ["goal", "where", "done", "example", "constraints"])
    p = build_profile(conn, NOW)

    assert RULES.points.index("example") < RULES.points.index("constraints")
    assert p.weakest == ["constraints", "example", "context", "plan"]
    assert "goal" not in p.weakest  # never missed: left out
    assert [s.point for s in p.points] == list(RULES.points)  # all 7 still listed, in rubric order


def test_recent_misses_outrank_old_ones(conn):
    for n in range(4):
        _add(conn, n, 60, ALL_BUT["where"])  # many old misses of Where
    _add(conn, 10, 0, ALL_BUT["plan"])  # one miss of Plan, today
    _add(conn, 11, 0, RULES.points)
    assert build_profile(conn, NOW).weakest == ["plan", "where"]
    assert build_profile(conn, NOW, half_life_days=1000).weakest == ["where", "plan"]


def test_enough_data_threshold(conn):
    for n in range(MIN_TASKS - 1):
        _add(conn, n, n, ["goal"])
    _add(conn, 100, 0, role="quick_ask", verdict="bypass")
    assert MIN_TASKS == 10
    assert build_profile(conn, NOW).enough_data is False
    _add(conn, 99, 400, ["goal"])  # very old, almost no weight, but it still counts as a task
    p = build_profile(conn, NOW)
    assert (p.tasks, p.enough_data) == (10, True)


def test_rules_version_is_read_from_the_scores(conn):
    _add(conn, 1, 0, ["goal"], version=RULES.version + 5)
    _add(conn, 2, 0, ["goal"], version=RULES.version + 2)
    assert build_profile(conn, NOW).rules_version == RULES.version + 5


def test_undated_tasks_count_but_carry_no_weight(conn):
    _add(conn, 1, None, ALL_BUT["where"])
    p = build_profile(conn, NOW)
    assert (p.tasks, p.weighted_tasks, p.weakest, p.average) == (1, 0, [], None)
    _add(conn, 2, 0, RULES.points)
    assert build_profile(conn, NOW).weakest == []  # the undated miss adds nothing


def test_report_says_nothing_recent_when_only_old_tasks_missed(conn):
    for n in range(10):
        _add(conn, n, 0, RULES.points)  # today, met everything
    for n in range(10, 15):
        _add(conn, n, 200, ALL_BUT["where"])  # long ago, missed Where: weight rounds to 0
    p = build_profile(conn, NOW)
    assert p.weakest == [] and {s.point: s.missed for s in p.points}["where"] == 5
    text = report(p)
    assert "every task met all 7 points" not in text
    assert "Usually missing: nothing recently. Missed only in old or undated tasks: Where (5 tasks)" in text
    assert "None of these tasks is recent" not in text


def test_report_with_only_undated_misses(conn):
    _add(conn, 1, None, ALL_BUT["where"])
    text = report(build_profile(conn, NOW))
    assert "every task met all 7 points" not in text
    assert "Missed only in old or undated tasks: Where (1 task)" in text
    assert "None of these tasks is recent (or dated) enough to count towards the rates." in text


def test_report_says_every_point_met_only_when_none_was_missed(conn):
    for n in range(3):
        _add(conn, n, n * 100, RULES.points)
    text = report(build_profile(conn, NOW))
    assert "Usually missing: nothing, every task met all 7 points." in text


def test_a_small_miss_rate_prints_under_one_percent(conn):
    for n in range(250):
        _add(conn, n, 0, RULES.points)
    _add(conn, 999, 0, ALL_BUT["where"])
    p = build_profile(conn, NOW)
    assert p.weakest == ["where"] and p.points[1].miss_rate == 0.004
    assert "Usually missing: Where (<1%)" in report(p)


def test_half_life_must_be_finite(conn):
    for bad in (0, -1, float("nan"), float("inf")):
        with pytest.raises(ValueError):
            build_profile(conn, NOW, half_life_days=bad)


def test_coach_numbers_come_from_the_hold_log(conn, tmp_path):
    sample(tmp_path / "mod-log")
    # One more chat so that every coach number differs: a mix-up between two keys would show.
    write(tmp_path / "mod-log", "chat-c", [
        entry(20, "hold", kind="task", score10=1.4, met=1, missing=["where"]),
        entry(21, "sent_same", via="enter"),
        *[entry(22 + n, "skip", kind="task", score10=1.4, met=1) for n in range(2)],
        *[entry(24 + n, "tip", kind="task", score10=4.3, met=3) for n in range(3)],
    ])
    p = build_profile(conn, NOW, mod_log_dir=tmp_path / "mod-log")

    assert p.coach == {
        "holds": 6, "improved": 1, "sent_unchanged": 2, "skipped": 3, "tips": 4, "hold_helped_rate": 0.167,
    }
    assert p.nudges == {}


def test_empty_store_and_no_hold_log(conn, tmp_path):
    p = build_profile(conn, NOW, mod_log_dir=tmp_path / "nowhere")

    assert (p.tasks, p.enough_data, p.weakest, p.rules_version) == (0, False, [], None)
    assert (p.average, p.complex_average) == (None, None)
    assert p.coach["holds"] == 0 and p.coach["hold_helped_rate"] is None
    assert build_profile(conn, NOW).coach == p.coach  # no folder given: no hold log read
    text = report(p)
    assert "No tasks scored yet" in text and "Holds: none logged yet" in text
    json.dumps(p.to_dict())


def test_no_prompt_text_in_the_profile_or_report(conn, tmp_path):
    for n in range(12):
        _add(conn, n, n, ["goal", "where"][: n % 3])
    sample(tmp_path / "mod-log")
    p = build_profile(conn, NOW, mod_log_dir=tmp_path / "mod-log")
    data = json.dumps(p.to_dict())
    text = report(p)

    for secret in (PROMPT_TEXT, EVIDENCE):
        assert secret not in data and secret not in text
    assert p.to_dict()["points"][0] == {"point": "goal", "label": "Goal", "miss_rate": p.points[0].miss_rate,
                                         "missed": 4, "tasks": 12}
    assert "Based on 12 tasks, recent ones count more (a task 14 days old counts half)." in text
    assert "Usually missing: Finished product (100%), Context (100%), Constraints (100%)" in text
    assert "Holds: 5, improved after a hold: 1 (20%)" in text
    assert "Not enough tasks" not in text


def test_the_command_ingests_then_prints(capsys, monkeypatch, tmp_path):
    from test_rubric_history import _chat

    source = tmp_path / "projects" / "-shop"
    source.mkdir(parents=True)
    (source / "sess-score.jsonl").write_text(
        "".join(json.dumps(r) + "\n" for r in _chat("/nowhere")), encoding="utf-8"
    )
    data = tmp_path / "data"
    monkeypatch.setenv("HEADROOM_SOURCE", str(tmp_path / "projects"))
    monkeypatch.setenv("HEADROOM_DATA", str(data))
    sample(data / holds.LOG_DIR)

    assert cli.main(["profile"]) == 0
    out = capsys.readouterr().out
    assert "Based on 2 tasks" in out and "Not enough tasks yet for the coach to use this (2 of 10)." in out
    assert "Holds: 5, improved after a hold: 1 (20%)" in out
    assert "Let's make a web page" not in out
    assert cli.main(["profile", "--json", "--half-life", "7"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert (result["tasks"], result["half_life_days"], result["enough_data"]) == (2, 7.0, False)
    assert result["coach"]["holds"] == 5
    for bad in ("0", "nan", "inf"):
        assert cli.main(["profile", "--json", "--half-life", bad]) == 2
    assert "Infinity" not in capsys.readouterr().out


def _nudge_log(folder, lines):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "chat-a.jsonl").write_text("\n".join(json.dumps(x) for x in lines) + "\n", encoding="utf-8")


def test_nudge_accept_rates_come_from_the_nudge_log_and_leave_held_back_ones_out(conn, tmp_path):
    t = "2026-12-04T10:00:00.000Z"
    _nudge_log(
        tmp_path / "mod-log",
        [
            {"t": t, "session": "chat-a", "event": "nudge", "nudge_id": "grill-me-before-build", "skill": "grill-me", "shown": True},
            {"t": t, "session": "chat-a", "event": "nudge_accepted", "nudge_id": "grill-me-before-build", "shown": True},
            {"t": t, "session": "chat-a", "event": "nudge", "nudge_id": "grill-me-before-build", "skill": "grill-me", "shown": True},
            {"t": t, "session": "chat-a", "event": "nudge_ignored", "nudge_id": "grill-me-before-build", "shown": True},
            {"t": t, "session": "chat-a", "event": "nudge", "nudge_id": "caveman-at-80", "skill": "caveman", "shown": False},
            {"t": t, "session": "chat-a", "event": "nudge_accepted", "nudge_id": "caveman-at-80", "shown": False},
            # Held back for the same nudge: never part of its rate.
            {"t": t, "session": "chat-a", "event": "nudge", "nudge_id": "grill-me-before-build", "skill": "grill-me", "shown": False},
            {"t": t, "session": "chat-a", "event": "nudge_accepted", "nudge_id": "grill-me-before-build", "shown": False},
            # An accept whose nudge line was trimmed from the log: capped at the shows.
            {"t": t, "session": "chat-a", "event": "nudge", "nudge_id": "handoff-on-topic-change", "skill": "handoff", "shown": True},
            {"t": t, "session": "chat-a", "event": "nudge_accepted", "nudge_id": "handoff-on-topic-change", "shown": True},
            {"t": t, "session": "chat-a", "event": "nudge_accepted", "nudge_id": "handoff-on-topic-change", "shown": True},
        ],
    )
    p = build_profile(conn, NOW, mod_log_dir=tmp_path / "mod-log")
    assert p.nudges == {
        "grill-me-before-build": {"shown": 2, "accepted": 1, "rate": 0.5},
        "handoff-on-topic-change": {"shown": 1, "accepted": 1, "rate": 1.0},
    }
    assert "Nudges taken: grill-me-before-build 1 of 2 (50%)" in report(p)
    assert build_profile(conn, NOW).nudges == {}  # no folder given: no log read
    assert build_profile(conn, NOW, mod_log_dir=tmp_path / "nowhere").nudges == {}
    assert "Nudges taken" not in report(build_profile(conn, NOW))
