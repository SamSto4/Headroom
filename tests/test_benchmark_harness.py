"""Tests for benchmarks/run_bench.py with a fake `claude`: no real run, no spend, no login."""
import importlib.util
import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
FAKE = ROOT / "tests" / "fixtures" / "fake_claude.py"
spec = importlib.util.spec_from_file_location("run_bench", ROOT / "benchmarks" / "run_bench.py")
rb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rb)


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("HEADROOM_BENCH_HOME", str(tmp_path / "bench"))
    h = tmp_path / "bench"
    for sub in ("claude/base", "claude/hr", "data/base", "data/hr"):
        (h / sub).mkdir(parents=True)
    (h / "bench_config.json").write_text(json.dumps({"claude_cmd": [sys.executable, str(FAKE)]}))
    monkeypatch.setenv("FAKE_LOG", str(tmp_path / "calls.jsonl"))
    for k in ("FAKE_SOLVE_DIR", "FAKE_HOLD", "FAKE_TAMPER"):
        monkeypatch.delenv(k, raising=False)
    return h


def run(arm, task, home):
    return rb.execute(arm, task, 1, 1, rb.load_config(), home)


def test_tokens_counted_once_and_graded_pass(home, monkeypatch):
    monkeypatch.setenv("FAKE_SOLVE_DIR", str(ROOT / "benchmarks/tasks/v1-slugify/solution"))
    row = run("A", "v1-slugify", home)
    assert row["result"]["passed"] is True
    assert row["tokens"] == {"input_tokens": 10, "output_tokens": 200,
                             "cache_creation_input_tokens": 1000, "cache_read_input_tokens": 5000}
    assert row["replies"] == 1 and row["flags"] == [] and row["holds"] == 0


def test_no_fix_fails(home):
    assert run("A", "v1-slugify", home)["result"]["passed"] is False


def test_editing_the_tests_cannot_make_a_run_pass(home, monkeypatch):
    monkeypatch.setenv("FAKE_TAMPER", "1")
    assert run("A", "v1-slugify", home)["result"]["passed"] is False


def test_arm_isolation_uses_bench_folders_only(home, monkeypatch, tmp_path):
    env = rb.arm_env("A", home)
    assert env["CLAUDE_CONFIG_DIR"] == str(home / "claude" / "base")
    assert env["HEADROOM_DATA"] == str(home / "data" / "base")
    assert rb.arm_env("B", home)["CLAUDE_CONFIG_DIR"] == str(home / "claude" / "hr")
    assert rb.CONFIG_OF["A2"] == rb.CONFIG_OF["A"]
    run("A", "v1-slugify", home)
    calls = [json.loads(x) for x in (tmp_path / "calls.jsonl").read_text().splitlines()]
    assert calls[0]["config"] == str(home / "claude" / "base")


def test_hold_resent_unchanged_in_b_and_improved_in_c(home, monkeypatch, tmp_path):
    monkeypatch.setenv("FAKE_HOLD", "1")
    b = run("B", "v1-slugify", home)
    c = run("C", "v1-slugify", home)
    calls = [json.loads(x) for x in (tmp_path / "calls.jsonl").read_text().splitlines()]
    task = ROOT / "benchmarks/tasks/v1-slugify"
    plain = (task / "prompt.txt").read_text(encoding="utf-8").strip()
    better = (task / "improved_prompt.txt").read_text(encoding="utf-8").strip()
    assert [x["prompt"] for x in calls] == [plain, plain, plain, better]
    assert calls[1]["resume"] and calls[3]["resume"]
    assert b["holds"] == c["holds"] == 1
    assert b["prompt_after_hold"].startswith("prompt.txt") and c["prompt_after_hold"] == "improved_prompt.txt"


def test_baseline_never_answers_a_hold(home, monkeypatch):
    monkeypatch.setenv("FAKE_HOLD", "1")
    assert run("A", "v1-slugify", home)["holds"] == 0


def test_headroom_memory_reset_between_runs_but_mod_kept(home):
    (home / "data/hr/claude-mod").mkdir()
    (home / "data/hr/claude-mod/keep.txt").write_text("x")
    (home / "data/hr/headroom.db").write_text("old memory")
    (home / "data/hr/mod-log").mkdir()
    run("B", "v1-slugify", home)
    assert (home / "data/hr/claude-mod/keep.txt").exists()
    assert not (home / "data/hr/headroom.db").exists()


def test_missing_claude_json_is_flagged_not_hidden(home, monkeypatch):
    (home / "bench_config.json").write_text(json.dumps({"claude_cmd": [sys.executable, "-c", "print('garbage')", "--"]}))
    row = run("A", "v1-slugify", home)
    assert any("no JSON" in f for f in row["flags"]) and any("no session log" in f for f in row["flags"])


def test_cost_uses_the_verified_price_table_and_refuses_unknown_or_mixed_models():
    tokens = {k: 1000 for k in rb.TOKEN_KEYS}
    assert rb.cost_estimate(tokens, {"claude-sonnet-5-5": 1}) == pytest.approx((2.0 + 10.0 + 2.5 + 0.1) * 1000 / 1e6)
    # 600 of the 1000 cache-write tokens were 1-hour writes, priced at $4 instead of $2.50
    assert rb.cost_estimate(tokens, {"claude-sonnet-5-5": 1}, one_hour=600) == pytest.approx(
        (1000 * 2.0 + 1000 * 10.0 + 400 * 2.5 + 600 * 4.0 + 1000 * 0.1) / 1e6)
    assert rb.cost_estimate(tokens, {"some-other-model": 1}) is None        # no price, no number
    assert rb.cost_estimate(tokens, {"claude-sonnet-5-5": 1, "claude-haiku-5-5": 1}) is None   # mixed models cannot be priced from totals


def test_plan_is_seeded_and_interleaved(home):
    import argparse
    ns = argparse.Namespace(reps=2, tasks="v1-slugify,s1-intervals", arms="A,A2,B,C", seed=5, force=False, set="main")
    assert rb.cmd_plan(ns) == 0
    a = json.loads((home / "plan.json").read_text())["entries"]
    assert len(a) == 16
    ns.force = True
    rb.cmd_plan(ns)
    assert json.loads((home / "plan.json").read_text())["entries"] == a        # same seed, same order
    ns.seed = 6
    rb.cmd_plan(ns)
    assert json.loads((home / "plan.json").read_text())["entries"] != a
    assert [e["arm"] for e in a] != sorted(e["arm"] for e in a)               # shuffled, not grouped


def test_run_resumes_and_never_repeats(home, monkeypatch):
    import argparse
    rb.cmd_plan(argparse.Namespace(reps=1, tasks="v1-slugify", arms="A,B", seed=1, force=False, set="main"))
    rb.cmd_run(argparse.Namespace(limit=1, set="main"))
    rb.cmd_run(argparse.Namespace(limit=0, set="main"))
    rows = [json.loads(x) for x in (home / "runs.jsonl").read_text().splitlines()]
    assert sorted(r["arm"] for r in rows) == ["A", "B"]


def test_setup_never_points_the_install_at_the_real_home_folder(home):
    cfg = rb.setup_env(home)
    assert Path(cfg["USERPROFILE"]) == home / "home" == Path(cfg["HOME"])
    assert cfg["CLAUDE_CONFIG_DIR"] == str(home / "claude" / "hr")


def test_faulty_runs_are_retried_and_two_in_a_row_stop_the_loop(home):
    import argparse
    (home / "bench_config.json").write_text(json.dumps({"claude_cmd": [sys.executable, "-c", "print('garbage')", "--"]}))
    rb.cmd_plan(argparse.Namespace(reps=3, tasks="v1-slugify", arms="A", seed=1, force=False, set="main"))
    assert rb.cmd_run(argparse.Namespace(limit=0, set="main")) == 3          # stopped after two faults, not three
    assert len((home / "runs.jsonl").read_text().splitlines()) == 2
    assert rb.done_keys(home) == set()                                       # faulty slots are open again


def test_an_error_reported_as_valid_json_is_a_fault_and_stops_the_loop(home, tmp_path):
    import argparse
    stub = tmp_path / "limit.py"
    stub.write_text("import json\nprint(json.dumps({'session_id': 's', 'is_error': True, 'num_turns': 1, 'usage': {}}))\n")
    (home / "bench_config.json").write_text(json.dumps({"claude_cmd": [sys.executable, str(stub), "--"]}))
    rb.cmd_plan(argparse.Namespace(reps=3, tasks="v1-slugify", arms="A", seed=1, force=False, set="main"))
    assert rb.cmd_run(argparse.Namespace(limit=0, set="main")) == 3
    rows = [json.loads(x) for x in (home / "runs.jsonl").read_text().splitlines()]
    assert len(rows) == 2 and all(rb.is_fault(r) for r in rows)
    assert rb.done_keys(home) == set()
