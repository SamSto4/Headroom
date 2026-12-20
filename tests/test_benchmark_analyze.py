"""benchmarks/analyze.py on made-up data with a known answer: it must find a real effect and must NOT invent one."""
import importlib.util
import json
import random
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("analyze", ROOT / "benchmarks" / "analyze.py")
an = importlib.util.module_from_spec(spec)
spec.loader.exec_module(an)

TASKS = [(f"v{i}", "vague") for i in range(6)] + [(f"s{i}", "specific") for i in range(6)]


def make_rows(effect_b, seed=1, reps=6, model="claude-sonnet-5-5", noise=0.08):
    rng = random.Random(seed)
    rows = []
    for ti, (task, kind) in enumerate(TASKS):
        base = 50_000 + 9_000 * ti
        for arm in ("A", "A2", "B", "C"):
            mult = (1 + effect_b) if arm in ("B", "C") else 1.0
            for rep in range(1, reps + 1):
                total = base * mult * (1 + rng.uniform(-noise, noise))
                rows.append({"arm": arm, "task": task, "kind": kind, "rep": rep, "seed": 1, "model_pinned": model,
                             "models": {model: 1}, "tokens": {"input_tokens": 10, "output_tokens": int(total * 0.05),
                             "cache_creation_input_tokens": int(total * 0.15), "cache_read_input_tokens": int(total * 0.8)},
                             "turns": 5, "seconds": 1, "holds": 0, "flags": [], "result": {"passed": True}, "started": "x"})
    return rows


def run(rows):
    return an.analyse([an.flat(r) for r in rows])


def test_finds_a_real_20_percent_saving():
    res = run(make_rows(-0.20))
    eff = res["kinds"]["all"]["B_minus_A"]
    pct = res["kinds"]["all"]["B_minus_A_pct"]
    assert eff["hi"] < 0
    assert -22 < pct["estimate"] < -18
    assert res["kinds"]["all"]["verdict_B"] == "fewer total tokens with Headroom"


def test_invents_nothing_when_there_is_no_effect():
    for seed in range(1, 6):
        res = run(make_rows(0.0, seed=seed))
        assert res["kinds"]["all"]["verdict_B"] == "no measurable difference in total tokens", seed


def test_reports_an_increase_too():
    assert run(make_rows(+0.2))["kinds"]["all"]["verdict_B"] == "more total tokens with Headroom"


def test_cheaper_but_failing_is_flagged():
    rows = make_rows(-0.3)
    for r in rows:
        if r["arm"] == "B":
            r["result"]["passed"] = random.Random(r["rep"] + len(r["task"])).random() < 0.4
    assert "pass rate was lower" in run(rows)["kinds"]["all"]["verdict_B"]


def test_failed_runs_are_not_counted_as_savings():
    rows = make_rows(0.0)
    for r in rows:
        if r["arm"] == "B":
            r["tokens"] = {k: 0 for k in r["tokens"]}      # a run that did nothing is cheap...
            r["result"]["passed"] = False                    # ...but it failed
    res = run(rows)
    assert res["kinds"]["all"]["B_minus_A"] is None          # no passing B runs, so no saving can be claimed


def test_harness_faults_are_listed_and_left_out():
    rows = make_rows(0.0)
    rows[0]["flags"] = ["no JSON from claude (login, rate limit or crash): not a real result"]
    res = run(rows)
    assert len(res["excluded"]) == 1 and res["n_runs"] == len(rows)


def test_fake_models_are_marked_synthetic():
    assert run(make_rows(0.0, model="fake-model"))["synthetic"] is True
    assert run(make_rows(0.0))["synthetic"] is False


def test_wilson_interval_known_values():
    w = an.wilson(8, 10)
    assert round(w["lo"], 3) == 0.49 and round(w["hi"], 3) == 0.943


def test_full_pipeline_writes_every_output(tmp_path):
    pytest.importorskip("matplotlib"); pytest.importorskip("openpyxl")
    runs = tmp_path / "runs.jsonl"
    runs.write_text("\n".join(json.dumps(r) for r in make_rows(-0.1, model="fake-model")) + "\n")
    assert an.main(["--runs", str(runs), "--out", str(tmp_path / "out")]) == 0
    for f in ("runs.csv", "summary.xlsx", "results.json", "figures/fig1_all_runs.png", "figures/fig2_paired_difference.png",
              "figures/fig3_pass_rate.png", "figures/fig4_by_type.png"):
        assert (tmp_path / "out" / f).stat().st_size > 0, f


def test_three_tasks_are_not_enough_to_call_anything():
    rows = [r for r in make_rows(-0.3) if r["task"] in ("v0", "v1", "v2")]
    assert run(rows)["kinds"]["all"]["verdict_B"].startswith("not interpretable")


def test_rows_where_claude_reported_an_error_are_excluded():
    rows = make_rows(0.0)
    for r in rows[:5]:
        r["cli_reported"] = {"is_error": True}
        r["tokens"] = {k: 0 for k in r["tokens"]}
    res = run(rows)
    assert len(res["excluded"]) == 5


def test_error_rows_with_a_placeholder_model_do_not_mark_real_data_synthetic():
    rows = make_rows(0.0)
    bad = dict(rows[0], models={"<synthetic>": 1}, cli_reported={"is_error": True})
    assert run(rows + [bad])["synthetic"] is False
