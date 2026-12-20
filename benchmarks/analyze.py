"""Analysis for the with/without Headroom benchmark (protocol: PROTOCOL.md, paper/OUTLINE.md).

    uv run --with matplotlib --with openpyxl python benchmarks/analyze.py [--runs PATH] [--out DIR]

Reads runs.jsonl (written by run_bench.py) and writes, into --out (default benchmarks/results):
runs.csv, summary.xlsx, results.json, and figures/*.png. Every number comes from the runs file.
The statistics are the ones fixed in paper/OUTLINE.md before any result existed:
  primary outcome  = median over tasks of (median total tokens of arm B passing runs - same for arm A),
  interval         = bootstrap 95%: runs resampled within task and arm, then tasks resampled,
  noise floor      = the same statistic for A2 against A (identical arms),
  a reduction is only reported when the interval excludes 0 AND the estimate is beyond the noise floor.
Runs flagged as harness faults are listed and left out of the statistics; nothing is dropped silently.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import random
import statistics
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOKEN_KEYS = ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")
FATAL_FLAGS = ("no JSON", "no session log", "timeout")
BOOT = 5000
MIN_TASKS = 6   # an interval over fewer tasks is not read as a result (set 14 Dec, before any full-run data)


def load(path: Path) -> list[dict]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def flat(r: dict) -> dict:
    t = r.get("tokens", {})
    fatal = [f for f in r.get("flags", []) if any(k in f for k in FATAL_FLAGS)]
    if (r.get("cli_reported") or {}).get("is_error") and not fatal:
        fatal = ["claude reported an error (is_error): not a real result"]
    return {
        "arm": r["arm"], "task": r["task"], "kind": r["kind"], "rep": r["rep"], "seed": r.get("seed"),
        "model_pinned": r.get("model_pinned"), "claude_version": r.get("claude_version"), "models_seen": ";".join(sorted(r.get("models", {}))),
        **{k: t.get(k, 0) for k in TOKEN_KEYS},
        "total_tokens": sum(t.get(k, 0) for k in TOKEN_KEYS),
        "cost_estimate_usd": r.get("cost_estimate_usd"), "turns": r.get("turns"), "seconds": r.get("seconds"),
        "holds": r.get("holds"), "passed": bool(r.get("result", {}).get("passed")),
        "excluded": bool(fatal), "flags": " | ".join(r.get("flags", [])),
        "started": r.get("started"),
    }


def is_synthetic(rows: list[dict]) -> bool:
    # only valid rows: Claude Code logs a usage-limit error under the placeholder model "<synthetic>"
    seen = {m for r in rows if not r["excluded"] for m in r["models_seen"].split(";") if m}
    return any(not m.startswith("claude-") for m in seen)


# --------------------------------------------------------------------------- statistics
def median(xs):
    return statistics.median(xs)


def paired_stat(by_task: dict, arm_x: str, arm_y: str, rng: random.Random | None, percent: bool = False):
    """Median over tasks of median(arm_x) - median(arm_y), resampling runs then tasks when rng is given."""
    tasks = [t for t in by_task if by_task[t].get(arm_x) and by_task[t].get(arm_y)]
    if not tasks:
        return None
    if rng:
        tasks = [rng.choice(tasks) for _ in tasks]
    diffs = []
    for t in tasks:
        x, y = by_task[t][arm_x], by_task[t][arm_y]
        if rng:
            x = [rng.choice(x) for _ in x]
            y = [rng.choice(y) for _ in y]
        d = median(x) - median(y)
        diffs.append(100 * d / median(y) if percent and median(y) else d)
    return median(diffs)


def interval(by_task, arm_x, arm_y, percent=False, seed=20261214):
    est = paired_stat(by_task, arm_x, arm_y, None, percent)
    if est is None:
        return None
    rng = random.Random(seed)
    boots = sorted(v for v in (paired_stat(by_task, arm_x, arm_y, rng, percent) for _ in range(BOOT)) if v is not None)
    lo, hi = boots[int(0.025 * len(boots))], boots[int(0.975 * len(boots)) - 1]
    return {"estimate": est, "lo": lo, "hi": hi, "inside": lo <= est <= hi,
            "tasks": len([t for t in by_task if by_task[t].get(arm_x) and by_task[t].get(arm_y)])}


def wilson(k: int, n: int, z: float = 1.96):
    if n == 0:
        return None
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return {"rate": p, "lo": min(p, max(0.0, c - h)), "hi": max(p, min(1.0, c + h)), "k": k, "n": n}


def tokens_by_task(rows, kind=None, metric="total_tokens", passing=True):
    out: dict = {}
    for r in rows:
        if r["excluded"] or (kind and r["kind"] != kind) or (passing and not r["passed"]):
            continue
        out.setdefault(r["task"], {}).setdefault(r["arm"], []).append(r[metric])
    return out


def verdict(eff: dict | None, noise: dict | None, passes: dict) -> str:
    """The sentence the data supports. Written as a rule so it cannot be tuned after seeing results."""
    if eff is None:
        return "not estimable: no task has passing runs in both arms"
    if eff["tasks"] < MIN_TASKS:
        return f"not interpretable: only {eff['tasks']} tasks have passing runs in both arms (the rule needs at least {MIN_TASKS})"
    floor = max(abs(noise["lo"]), abs(noise["hi"])) if noise else None
    if eff["lo"] <= 0 <= eff["hi"] or (floor is not None and abs(eff["estimate"]) <= floor):
        text = "no measurable difference in total tokens"
    elif eff["hi"] < 0:
        text = "fewer total tokens with Headroom"
    else:
        text = "more total tokens with Headroom"
    a, b = passes.get("A"), passes.get("B")
    if a and b and b["hi"] < a["lo"]:
        text += "; BUT the pass rate was lower with Headroom"
    return text


def analyse(rows: list[dict]) -> dict:
    res: dict = {"n_runs": len(rows), "excluded": [f"{r['arm']} {r['task']} rep {r['rep']}: {r['flags']}" for r in rows if r["excluded"]],
                 "synthetic": is_synthetic(rows), "arms": {}, "kinds": {}}
    for arm in sorted({r["arm"] for r in rows}):
        sub = [r for r in rows if r["arm"] == arm and not r["excluded"]]
        res["arms"][arm] = {"runs": len(sub), "passed": sum(r["passed"] for r in sub),
                            "pass": wilson(sum(r["passed"] for r in sub), len(sub)),
                            "median_total_tokens_passing": median([r["total_tokens"] for r in sub if r["passed"]]) if any(r["passed"] for r in sub) else None,
                            "holds": sum(r["holds"] or 0 for r in sub)}
    for kind in (None, "vague", "specific"):
        name = kind or "all"
        bt = tokens_by_task(rows, kind)
        passes = {a: wilson(sum(r["passed"] for r in rows if r["arm"] == a and not r["excluded"] and (not kind or r["kind"] == kind)),
                            sum(1 for r in rows if r["arm"] == a and not r["excluded"] and (not kind or r["kind"] == kind)))
                  for a in sorted({r["arm"] for r in rows})}
        noise = interval(bt, "A2", "A")
        blk = {"B_minus_A": interval(bt, "B", "A"), "B_minus_A_pct": interval(bt, "B", "A", percent=True),
               "C_minus_A": interval(bt, "C", "A"), "A2_minus_A": noise, "pass": passes}
        blk["verdict_B"] = verdict(blk["B_minus_A"], noise, passes)
        blk["verdict_C_upper_bound"] = verdict(blk["C_minus_A"], noise, passes)
        for metric in ("output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens", "input_tokens"):
            blk[f"B_minus_A_{metric}"] = interval(tokens_by_task(rows, kind, metric), "B", "A")
        res["kinds"][name] = blk
    return res


# --------------------------------------------------------------------------- outputs
def write_csv(rows, path):
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def write_xlsx(rows, res, path):
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title = "Runs"
    cols = list(rows[0])
    ws.append(cols)
    for r in rows:
        ws.append([r[c] for c in cols])
    n = len(rows) + 1
    col = {c: chr(65 + i) for i, c in enumerate(cols)}
    s = wb.create_sheet("Summary")
    s.append(["Arm", "Kind", "Runs (not excluded)", "Passed", "Pass rate", "Mean total tokens, passing runs", "Mean output tokens, passing runs"])
    arms = sorted({r["arm"] for r in rows})
    i = 2
    for a in arms:
        for k in ("vague", "specific"):
            rng = lambda c: f"Runs!${col[c]}$2:${col[c]}${n}"
            base = f'{rng("arm")},"{a}",{rng("kind")},"{k}",{rng("excluded")},FALSE'
            s.append([a, k, f"=COUNTIFS({base})", f"=COUNTIFS({base},{rng('passed')},TRUE)", f"=IF(C{i}=0,\"\",D{i}/C{i})",
                      f'=IFERROR(AVERAGEIFS({rng("total_tokens")},{base},{rng("passed")},TRUE),"")',
                      f'=IFERROR(AVERAGEIFS({rng("output_tokens")},{base},{rng("passed")},TRUE),"")'])
            i += 1
    s.append([])
    s.append(["Means above are spreadsheet formulas over the Runs sheet, a cross-check only. The paper's estimates (medians, bootstrap intervals) are in the Stats sheet, computed by benchmarks/analyze.py."])
    st = wb.create_sheet("Stats")
    st.append(["Group", "Comparison", "Estimate (tokens)", "95% low", "95% high", "Tasks used"])
    for name, blk in res["kinds"].items():
        for key in ("B_minus_A", "C_minus_A", "A2_minus_A"):
            v = blk[key]
            vals = [v[x] for x in ("estimate", "lo", "hi", "tasks")] if v else ["not estimable"]
            st.append([name, key.replace("_minus_", " - ")] + vals)
    st.append([])
    st.append(["Verdict (all tasks)", res["kinds"]["all"]["verdict_B"]])
    if res["synthetic"]:
        st.append(["WARNING", "SYNTHETIC TEST DATA: not a real result"])
    wb.save(path)


def figures(rows, res, outdir: Path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    outdir.mkdir(parents=True, exist_ok=True)
    colors = {"A": "#4a5568", "A2": "#a0aec0", "B": "#2b6cb0", "C": "#dd6b20"}
    label = {"A": "A baseline", "A2": "A2 baseline copy", "B": "B Headroom (router hint)", "C": "C Headroom, holds followed (upper bound)"}
    mark = "\nSYNTHETIC TEST DATA" if res["synthetic"] else ""
    ok = [r for r in rows if not r["excluded"]]
    tasks = sorted({r["task"] for r in ok})
    arms = [a for a in ("A", "A2", "B", "C") if any(r["arm"] == a for r in ok)]

    fig, ax = plt.subplots(figsize=(11, 5.2))
    w = 0.8 / max(1, len(arms))
    for j, a in enumerate(arms):
        for i, t in enumerate(tasks):
            ys = [r["total_tokens"] / 1000 for r in ok if r["arm"] == a and r["task"] == t]
            ps = [r["passed"] for r in ok if r["arm"] == a and r["task"] == t]
            xs = [i + (j - (len(arms) - 1) / 2) * w] * len(ys)
            ax.scatter([x for x, p in zip(xs, ps) if p], [y for y, p in zip(ys, ps) if p], color=colors[a], s=22, label=label[a] if i == 0 else None)
            ax.scatter([x for x, p in zip(xs, ps) if not p], [y for y, p in zip(ys, ps) if not p], facecolors="none", edgecolors=colors[a], s=22)
    ax.set_xticks(range(len(tasks)), tasks, rotation=40, ha="right")
    ax.set_ylim(bottom=0)
    ax.set_ylabel("total tokens per run (thousands, all four types)")
    ax.set_title("Every run: total tokens per task and arm (open circle = failed the task's tests)" + mark)
    ax.legend(fontsize=8)
    fig.tight_layout(); fig.savefig(outdir / "fig1_all_runs.png", dpi=160); plt.close(fig)

    fig, ax = plt.subplots(figsize=(8, 4.2))
    rowsy = []
    for name in ("all", "vague", "specific"):
        for key, lab in (("B_minus_A", "B - A"), ("C_minus_A", "C - A (upper bound)"), ("A2_minus_A", "A2 - A (noise)")):
            v = res["kinds"][name][key]
            if v:
                rowsy.append((f"{name}: {lab}", v))
    for k, (lab, v) in enumerate(rowsy):
        ax.errorbar(v["estimate"] / 1000, k, xerr=[[max(0.0, v["estimate"] - v["lo"]) / 1000], [max(0.0, v["hi"] - v["estimate"]) / 1000]], fmt="o", color="#2b6cb0", capsize=3)
    ax.axvline(0, color="black", lw=0.8)
    ax.set_yticks(range(len(rowsy)), [r[0] for r in rowsy])
    ax.set_xlabel("difference in total tokens per passing run (thousands)\nmedian over tasks, 95% bootstrap interval")
    ax.set_title("Paired difference against baseline A (left of 0 = fewer tokens)" + mark)
    fig.tight_layout(); fig.savefig(outdir / "fig2_paired_difference.png", dpi=160); plt.close(fig)

    fig, ax = plt.subplots(figsize=(7, 4))
    for k, a in enumerate(arms):
        p = res["arms"][a]["pass"]
        if p:
            ax.bar(k, p["rate"] * 100, color=colors[a])
            ax.errorbar(k, p["rate"] * 100, yerr=[[(p["rate"] - p["lo"]) * 100], [(p["hi"] - p["rate"]) * 100]], color="black", capsize=4)
    ax.set_xticks(range(len(arms)), arms)
    ax.set_ylim(0, 100)
    ax.set_ylabel("tasks passing (%) with Wilson 95% interval")
    ax.set_title("Pass rate by arm (n runs per arm in the table)" + mark)
    fig.tight_layout(); fig.savefig(outdir / "fig3_pass_rate.png", dpi=160); plt.close(fig)

    fig, ax = plt.subplots(figsize=(8, 4))
    types = ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")
    for j, a in enumerate(arms):
        vals = [statistics.mean([r[t] for r in ok if r["arm"] == a]) / 1000 if any(r["arm"] == a for r in ok) else 0 for t in types]
        ax.bar([i + (j - (len(arms) - 1) / 2) * w for i in range(4)], vals, width=w, color=colors[a], label=label[a])
    ax.set_xticks(range(4), ["input", "output", "cache write", "cache read"])
    ax.set_yscale("symlog", linthresh=1)
    ax.set_ylabel("mean tokens per run (thousands, symlog axis)")
    ax.set_title("Where the tokens are, by type and arm" + mark)
    ax.legend(fontsize=7)
    fig.tight_layout(); fig.savefig(outdir / "fig4_by_type.png", dpi=160); plt.close(fig)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", default=str(Path.home() / "headroom-bench" / "runs.jsonl"))
    ap.add_argument("--out", default=str(HERE / "results"))
    a = ap.parse_args(argv)
    raw = load(Path(a.runs))
    if not raw:
        print("no runs in the file: nothing to analyse"); return 1
    rows = [flat(r) for r in raw]
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    res = analyse(rows)
    write_csv(rows, out / "runs.csv")
    (out / "results.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
    write_xlsx(rows, res, out / "summary.xlsx")
    figures(rows, res, out / "figures")
    print(f"{len(rows)} runs, {len(res['excluded'])} excluded; verdict (all tasks): {res['kinds']['all']['verdict_B']}")
    if res["synthetic"]:
        print("WARNING: models seen are not real Claude models: this is test data, every output is marked SYNTHETIC")
    return 0


if __name__ == "__main__":
    sys.exit(main())
