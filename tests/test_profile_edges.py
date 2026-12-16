"""`headroom profile` at the edges: odd times, extreme half-lives, ties, a damaged hold log, a large
store, and the command on an empty data folder. Made-up data only; counts and point names only."""

import json
import time
from datetime import timedelta, timezone

import pytest
from test_holds import entry, sample, write
from test_profile import ALL_BUT, NOW, _add

from headroom import cli, store
from headroom.analytics import holds
from headroom.memory import build_profile
from headroom.memory.profile import HALF_LIFE_DAYS, report, weight
from headroom.rubric import RULES

# Looks like a key but is made up at run time, so no scanner mistakes this file for a real one.
SECRET = "sk-" + "fake" + "-" + "0123456789abcdef" * 2


@pytest.fixture
def conn(tmp_path):
    c = store.connect(tmp_path / store.DB_NAME)
    yield c
    c.close()


def _set_ts(conn, n, ts):
    conn.execute("UPDATE prompts SET ts = ? WHERE uuid = ?", (ts, f"u{n}"))


def _rates(p):
    return {s.point: s.miss_rate for s in p.points}


def test_offset_and_naive_times_mean_the_same_moment(conn):
    # Each pair below is "14 days before NOW", written three ways: Z, an offset, and naive (read as UTC).
    for n, ts in enumerate(["2026-11-20T12:00:00.000Z", "2026-11-20T14:00:00+02:00", "2026-11-20T12:00:00"]):
        _add(conn, n, 0, ALL_BUT["where"])
        _set_ts(conn, n, ts)
    _add(conn, 9, 0, RULES.points)  # today, met everything: weight 1
    p = build_profile(conn, NOW)
    assert p.weighted_tasks == 2.5  # three half-weight misses and one full-weight task
    assert _rates(p)["where"] == round(1.5 / 2.5, 3)


def test_future_missing_and_unreadable_times(conn):
    _add(conn, 1, -30, ALL_BUT["where"])  # a clock running 30 days ahead: counts as sent now
    _add(conn, 2, None, ALL_BUT["done"])  # no time at all
    _add(conn, 3, 0, ALL_BUT["plan"])
    _set_ts(conn, 3, "not a time")
    _add(conn, 4, 0, ALL_BUT["goal"])
    _set_ts(conn, 4, "")
    p = build_profile(conn, NOW)
    assert (p.tasks, p.weighted_tasks) == (4, 1.0)
    assert p.weakest == ["where"]
    missed = {s.point: s.missed for s in p.points}
    assert (missed["done"], missed["plan"], missed["goal"]) == (1, 1, 1)  # counted, with no weight


def test_now_may_be_naive_or_in_any_time_zone(conn):
    for n in range(5):
        _add(conn, n, n * 7, ALL_BUT[RULES.points[n]])
    aware = build_profile(conn, NOW)
    naive = build_profile(conn, NOW.replace(tzinfo=None))
    tokyo = build_profile(conn, NOW.astimezone(timezone(timedelta(hours=9))))
    assert aware.to_dict() == naive.to_dict() == tokyo.to_dict()
    assert aware.now == "2026-12-04T12:00:00Z"


@pytest.mark.parametrize("half_life", [1e-9, 1e9])
def test_extreme_half_lives_still_give_a_profile(conn, half_life):
    _add(conn, 1, 0, ALL_BUT["where"])  # today
    for n in range(2, 5):
        _add(conn, n, 10, ALL_BUT["plan"])  # 10 days ago
    p = build_profile(conn, NOW, half_life_days=half_life)
    json.loads(json.dumps(p.to_dict(), allow_nan=False))  # plain JSON: no NaN or Infinity
    report(p)
    if half_life < 1:  # only what was sent this very moment counts
        assert (p.weighted_tasks, p.weakest) == (1.0, ["where"])
    else:  # every task counts (almost) fully: the plain share of tasks
        assert p.weakest == ["plan", "where"]
        assert _rates(p) == {**dict.fromkeys(RULES.points, 0.0), "where": 0.25, "plan": 0.75}


def test_tasks_whose_weight_rounds_to_zero_give_no_rate_or_average(conn):
    # One task 300 days old (weight about 3.5e-7): the profile shows 0.00 weight, so no rate,
    # weakest point or average may rest on it, in the report or in the JSON a snapshot reads.
    _add(conn, 1, 300, ALL_BUT["where"], verdict="nudge")
    p = build_profile(conn, NOW)
    assert (p.tasks, p.weighted_tasks, p.weakest) == (1, 0.0, [])
    assert set(_rates(p).values()) == {0.0}
    assert (p.average, p.complex_average) == (None, None)
    text = report(p)
    assert "Usually missing: Where (" not in text and "Average score" not in text
    assert "Missed only in old or undated tasks: Where (1 task)" in text
    assert "None of these tasks is recent (or dated) enough to count towards the rates." in text

    # Recent small tasks next to months-old complex ones: no complex average from the old weight.
    _add(conn, 2, 0, RULES.points, verdict="pass")
    p = build_profile(conn, NOW)
    assert (p.weighted_tasks, p.weakest, p.average, p.complex_average) == (1.0, [], 10.0, None)


def test_weight_underflows_to_zero_without_an_error():
    assert weight(1e6, half_life_days=1e-9) == 0.0
    assert weight(0, half_life_days=1e-9) == 1.0
    assert weight(1e6, half_life_days=1e9) == pytest.approx(1.0, abs=1e-3)


def test_an_exact_weighted_tie_goes_to_rules_priority(conn):
    # One miss today (weight 1) ties with two misses 14 days ago (0.5 each).
    _add(conn, 1, 0, ALL_BUT["plan"])
    _add(conn, 2, 14, ALL_BUT["goal"])
    _add(conn, 3, 14, ALL_BUT["goal"])
    p = build_profile(conn, NOW)
    assert _rates(p)["plan"] == _rates(p)["goal"]
    assert p.weakest == ["goal", "plan"]  # Goal is first in rules.json priority


def test_all_seven_missed_equally_follow_priority_order(conn):
    for n in range(4):
        _add(conn, n, n)  # met no point at all
    p = build_profile(conn, NOW)
    assert p.weakest == list(RULES.priority)
    assert all(s.miss_rate == 1.0 for s in p.points)


def test_a_store_mid_rescore_counts_every_version(conn):
    for n in range(4):
        _add(conn, n, 1, ALL_BUT["where"], version=RULES.version)
    for n in range(4, 6):
        _add(conn, n, 1, ALL_BUT["done"], version=RULES.version + 1)
    p = build_profile(conn, NOW)
    assert p.tasks == 6 and p.rules_version == RULES.version + 1
    assert p.weakest == ["where", "done"]
    assert f"rules version {RULES.version + 1}" in report(p).splitlines()[0]


def test_scores_without_a_prompt_and_prompts_without_a_score_are_left_out(conn):
    _add(conn, 1, 0, ALL_BUT["where"])
    conn.execute("DELETE FROM prompts WHERE uuid = 'u1'")  # a score whose prompt is gone
    _add(conn, 2, 0, RULES.points)
    conn.execute(
        "INSERT INTO prompts (uuid, session_id, ts, kind, text, own_text) VALUES ('u3','s1',?, 'typed','x','x')",
        (NOW.isoformat(),),
    )  # a prompt not scored yet
    p = build_profile(conn, NOW)
    assert (p.tasks, p.weakest) == (1, [])


def test_building_the_profile_writes_nothing(conn):
    for n in range(3):
        _add(conn, n, n, ALL_BUT["context"])
    conn.commit()
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master")}
    changes = conn.total_changes
    build_profile(conn, NOW)
    assert conn.total_changes == changes
    assert {r[0] for r in conn.execute("SELECT name FROM sqlite_master")} == tables


def test_profile_keys_and_no_secret_anywhere(conn, tmp_path):
    for n in range(12):
        _add(conn, n, n, ["goal", "where"][: n % 3])
    conn.execute("UPDATE prompts SET text = ?, own_text = ?", (f"deploy with {SECRET}", SECRET))
    conn.execute("UPDATE prompt_scores SET evidence = ?", (json.dumps({"goal": [SECRET]}),))
    sample(tmp_path / "mod-log")
    p = build_profile(conn, NOW, mod_log_dir=tmp_path / "mod-log")

    data = p.to_dict()
    assert set(data) == {
        "now", "half_life_days", "rules_version", "tasks", "weighted_tasks", "complex_tasks", "average",
        "complex_average", "enough_data", "points", "weakest", "coach", "nudges",
    }
    assert all(set(s) == {"point", "label", "miss_rate", "missed", "tasks"} for s in data["points"])
    assert SECRET not in json.dumps(data) and SECRET not in report(p)
    assert "sk-" not in json.dumps(data) + report(p)


def test_a_damaged_hold_log_is_read_around(conn, tmp_path):
    log = tmp_path / "mod-log"
    write(log, "chat-a", [
        entry(1, "hold", kind="task", score10=1.4, met=1, missing=["where"]),
        entry(2, "sent_edited", kind="task", score10=5.7, met=4, verdict="nudge"),
    ], extra='{"t": "2026-12-04T09:03:00Z", "event": "hold"\nnot json\n[1, 2]\n"a string"\n')
    write(log, "chat-b", [
        entry(5, "wobble"),  # an event the mod does not write
        {"event": "hold"},  # no time
        {"t": 5, "event": "hold"},  # a time that is not text
        entry(6, "tip", kind="task", score10=4.3, met=3),
    ])
    (log / "chat-empty.jsonl").write_text("", encoding="utf-8")
    (log / "chat-gone.jsonl").write_text(json.dumps(entry(7, "skip")) + "\n", encoding="utf-8")  # no such chat stored
    (log / "chat-binary.jsonl").write_bytes(b"\xff\xfe\x00garbage\n")
    (log / "notes.txt").write_text(json.dumps(entry(8, "hold")) + "\n", encoding="utf-8")  # not a .jsonl file

    p = build_profile(conn, NOW, mod_log_dir=log)
    assert p.coach == {
        "holds": 1, "improved": 1, "sent_unchanged": 0, "skipped": 1, "tips": 1, "hold_helped_rate": 1.0,
    }


def test_a_hold_log_path_that_is_a_file_gives_zeros(conn, tmp_path):
    not_a_folder = tmp_path / "mod-log"
    not_a_folder.write_text("x", encoding="utf-8")
    assert build_profile(conn, NOW, mod_log_dir=not_a_folder).coach["holds"] == 0


def test_fifty_thousand_tasks_build_well_under_a_second(conn):
    n = 50_000
    conn.executemany(
        "INSERT INTO prompts (uuid, session_id, ts, kind, text, own_text) VALUES (?,?,?,?,?,?)",
        [
            (f"u{i}", f"s{i % 50}", (NOW - timedelta(minutes=13 * i)).strftime("%Y-%m-%dT%H:%M:%S.000Z"),
             "typed", "x", "x")
            for i in range(n)
        ],
    )
    conn.executemany(
        """INSERT INTO prompt_scores (uuid, session_id, rules_version, verdict, role, met, score10,
               goal, "where", context, done, example, constraints, plan) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        [(f"u{i}", f"s{i % 50}", 1, "nudge", "task", 5, 7.1, 1, i % 2, 1, 1, 0, int(i % 5 > 0), 1) for i in range(n)],
    )
    conn.commit()
    start = time.perf_counter()
    p = build_profile(conn, NOW)
    elapsed = time.perf_counter() - start
    assert p.tasks == n and p.enough_data
    assert p.weakest[0] == "example"
    assert elapsed < 1.0, f"build_profile took {elapsed:.2f}s on {n} tasks"


def _run(capsys, monkeypatch, tmp_path, *argv):
    source = tmp_path / "projects"
    source.mkdir(exist_ok=True)
    monkeypatch.setenv("HEADROOM_SOURCE", str(source))  # an empty Claude Code folder: never the real one
    monkeypatch.setenv("HEADROOM_DATA", str(tmp_path / "empty-data"))
    code = cli.main(["profile", *argv])
    out, err = capsys.readouterr()
    return code, out, err


def test_the_command_on_an_empty_data_folder(capsys, monkeypatch, tmp_path):
    code, out, err = _run(capsys, monkeypatch, tmp_path, "--json")
    assert code == 0 and err == ""
    result = json.loads(out)
    assert (result["tasks"], result["weakest"], result["rules_version"], result["enough_data"]) == (0, [], None, False)
    assert result["coach"]["holds"] == 0 and result["nudges"] == {}

    code, out, _ = _run(capsys, monkeypatch, tmp_path)
    assert code == 0
    assert "No tasks scored yet" in out and "Holds: none logged yet" in out


def test_the_command_defaults_to_a_fourteen_day_half_life(capsys, monkeypatch, tmp_path):
    code, out, _ = _run(capsys, monkeypatch, tmp_path, "--json")
    assert code == 0 and json.loads(out)["half_life_days"] == HALF_LIFE_DAYS == 14.0  # no --half-life given
    monkeypatch.setattr("headroom.memory.profile.HALF_LIFE_DAYS", 3.0)  # the command reads the one constant
    code, out, _ = _run(capsys, monkeypatch, tmp_path, "--json")
    assert code == 0 and json.loads(out)["half_life_days"] == 3.0


def test_the_command_with_extreme_and_bad_half_lives(capsys, monkeypatch, tmp_path):
    for value in ("1e-9", "1e9"):
        code, out, _ = _run(capsys, monkeypatch, tmp_path, "--json", "--half-life", value)
        assert code == 0 and json.loads(out)["half_life_days"] == float(value)
    for bad in ("-5", "-inf", "1e400"):  # 1e400 reads as infinity
        code, out, _ = _run(capsys, monkeypatch, tmp_path, "--json", f"--half-life={bad}")
        assert code == 2 and "--half-life must be" in out


def test_the_command_never_prints_prompt_text(capsys, monkeypatch, tmp_path):
    from test_rubric_history import _chat

    source = tmp_path / "projects" / "-shop"
    source.mkdir(parents=True)
    records = _chat("/nowhere")
    for r in records:  # put the made-up secret into every typed prompt
        content = r.get("message", {}).get("content")
        if r.get("type") == "user" and isinstance(content, str):
            r["message"]["content"] = f"{content} {SECRET}"
    (source / "sess-secret.jsonl").write_text("".join(json.dumps(r) + "\n" for r in records), encoding="utf-8")
    monkeypatch.setenv("HEADROOM_SOURCE", str(tmp_path / "projects"))
    monkeypatch.setenv("HEADROOM_DATA", str(tmp_path / "data"))
    sample(tmp_path / "data" / holds.LOG_DIR)

    assert cli.main(["profile", "--json"]) == 0
    out, err = capsys.readouterr()
    assert json.loads(out)["tasks"] >= 1
    assert SECRET not in out + err
    stored = store.connect(tmp_path / "data" / store.DB_NAME)
    try:  # the secret did reach the store, so its absence above means something
        assert stored.execute("SELECT COUNT(*) FROM prompts WHERE text LIKE ?", (f"%{SECRET}%",)).fetchone()[0]
    finally:
        stored.close()
    assert cli.main(["profile"]) == 0
    out, err = capsys.readouterr()
    assert SECRET not in out + err
