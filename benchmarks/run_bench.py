"""Benchmark runner: does Headroom save tokens? (protocol: benchmarks/PROTOCOL.md)

Standard library only. Never touches ~/.claude or ~/.headroom: every arm runs inside its own
config folder (CLAUDE_CONFIG_DIR) and data folder (HEADROOM_DATA) under the bench home.

    python benchmarks/run_bench.py setup            create folders, install Headroom into the H config, say what to log in to
    python benchmarks/run_bench.py doctor           tiny live check that each arm's Claude is logged in and which Headroom pieces loaded
    python benchmarks/run_bench.py plan --reps 2 --tasks v1-slugify,s1-intervals --seed 7
    python benchmarks/run_bench.py run [--limit N]  run the next N pending runs of the plan (sequential, resumable)
    python benchmarks/run_bench.py status

Arms: A baseline | A2 identical copy of A (noise control) | B Headroom, a hold is resent unchanged |
C Headroom, a hold is answered with the improved prompt (upper bound).
Every run is appended to <bench home>/runs.jsonl, including failed ones; nothing is dropped.
"""
from __future__ import annotations

import argparse
import json
import os
import random
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
TASKS = HERE / "tasks"
ARMS = ("A", "A2", "B", "C")
CONFIG_OF = {"A": "base", "A2": "base", "B": "hr", "C": "hr"}   # which config folder an arm uses
KEEP_IN_DATA = {"claude-mod"}                                    # the installed mod, kept between runs
FATAL = ("no JSON", "no session log", "timeout", "claude reported an error")   # the same list analyze.py leaves out of the statistics


def is_fault(row: dict) -> bool:
    """A harness fault is not a result: no JSON, no session log, a timeout, or Claude itself reporting an error
    (a usage limit comes back as valid JSON with is_error true, so the flags alone missed it on 14 Dec)."""
    return any(k in f for f in row.get("flags", []) for k in FATAL) or bool((row.get("cli_reported") or {}).get("is_error"))
TOKEN_KEYS = ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")

DEFAULTS = {
    "model": "claude-sonnet-5-5",
    "max_turns": 30,
    "timeout_seconds": 900,
    "allowed_tools": ["Read", "Edit", "Write", "Glob", "Grep", "Bash(python:*)"],
    "claude_cmd": ["claude"],
}


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def bench_home() -> Path:
    return Path(os.environ.get("HEADROOM_BENCH_HOME") or Path.home() / "headroom-bench")


def load_config() -> dict:
    cfg = dict(DEFAULTS)
    p = bench_home() / "bench_config.json"
    if p.is_file():
        cfg.update(json.loads(p.read_text(encoding="utf-8")))
    return cfg


def arm_env(arm: str, home: Path) -> dict:
    """Environment for one arm. Starts from a clean copy of the real one, then points both
    folders into the bench home, so the real ~/.claude and ~/.headroom are never read."""
    env = dict(os.environ)
    for k in ("CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT"):
        env.pop(k, None)
    env["CLAUDE_CONFIG_DIR"] = str(home / "claude" / CONFIG_OF[arm])
    env["HEADROOM_DATA"] = str(home / "data" / CONFIG_OF[arm])
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


# ------------------------------------------------------------------ session logs and tokens
def snapshot_logs(projects: Path) -> dict:
    return {str(p): p.stat().st_size for p in projects.rglob("*.jsonl")} if projects.is_dir() else {}


def changed_logs(projects: Path, before: dict) -> list[Path]:
    out = []
    for p in projects.rglob("*.jsonl") if projects.is_dir() else []:
        if before.get(str(p)) != p.stat().st_size:
            out.append(p)
    return sorted(out)


def count_tokens(files: list[Path]) -> dict:
    """Each reply is counted once: Claude Code writes the same reply to its log several times
    (same message id), which is the usual cause of a token mismatch against other tools."""
    seen: dict = {}
    for f in files:
        for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            msg = rec.get("message") if isinstance(rec, dict) else None
            if not isinstance(msg, dict) or not isinstance(msg.get("usage"), dict):
                continue
            key = msg.get("id") or rec.get("uuid") or f"{f}:{len(seen)}"
            seen[key] = (msg["usage"], msg.get("model"))   # the last copy of a reply wins
    totals = {k: 0 for k in TOKEN_KEYS}
    models: dict = {}
    one_hour = 0
    for usage, model in seen.values():
        one_hour += int((usage.get("cache_creation") or {}).get("ephemeral_1h_input_tokens") or 0)
        for k in TOKEN_KEYS:
            totals[k] += int(usage.get(k) or 0)
        if model:
            models[model] = models.get(model, 0) + 1
    return {"tokens": totals, "replies": len(seen), "models": models, "cache_write_1h_tokens": one_hour}


def cost_estimate(tokens: dict, models: dict, one_hour: int = 0) -> float | None:
    """Dollar estimate from list prices in benchmarks/prices.json. None unless every model seen has a
    verified price (the file ships empty on purpose: prices are copied in by a person, with a source and date)."""
    p = HERE / "prices.json"
    if not p.is_file():
        return None
    table = json.loads(p.read_text(encoding="utf-8"))
    if not table.get("verified"):
        return None
    if len(models) != 1:          # a run that mixed models cannot be priced from totals alone
        return None
    price = table["models"].get(next(iter(models)))
    if not price or any(price.get(k) is None for k in TOKEN_KEYS):
        return None
    one_hour = min(one_hour, tokens["cache_creation_input_tokens"])
    rate_1h = price.get("cache_creation_1h_input_tokens")
    if one_hour and rate_1h is None:
        return None
    money = sum(tokens[k] * price[k] for k in TOKEN_KEYS if k != "cache_creation_input_tokens")
    money += (tokens["cache_creation_input_tokens"] - one_hour) * price["cache_creation_input_tokens"] + one_hour * (rate_1h or 0)
    return round(money / 1_000_000, 6)


# ------------------------------------------------------------------ one run
def _claude(cfg: dict, env: dict, cwd: Path, prompt: str, resume: str | None) -> dict:
    cmd = list(cfg["claude_cmd"]) + ["-p", prompt, "--output-format", "json", "--model", cfg["model"],
                                     "--max-turns", str(cfg["max_turns"]), "--permission-mode", "acceptEdits",
                                     "--allowedTools", *cfg["allowed_tools"]]
    if resume:
        cmd += ["--resume", resume]
    t0 = time.monotonic()
    try:
        proc = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=cfg["timeout_seconds"])
        out = {"returncode": proc.returncode, "stderr": proc.stderr[-2000:]}
        try:
            out["json"] = json.loads(proc.stdout)
        except ValueError:
            out["json"] = None
            out["stdout_tail"] = proc.stdout[-2000:]
    except subprocess.TimeoutExpired:
        out = {"returncode": None, "timeout": True, "json": None}
    out["seconds"] = round(time.monotonic() - t0, 1)
    return out


def hold_events(data_dir: Path) -> int:
    """Holds the Headroom mod logged during this run (its own hold log, counts only)."""
    n = 0
    log = data_dir / "mod-log"
    for f in log.glob("*.jsonl") if log.is_dir() else []:
        for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                n += json.loads(line).get("event") == "hold"
            except ValueError:
                pass
    return n


def reset_data(data_dir: Path) -> None:
    """Fresh Headroom memory for each run, so one run's prompts cannot shape the next. The installed mod stays."""
    data_dir.mkdir(parents=True, exist_ok=True)
    for child in data_dir.iterdir():
        if child.name in KEEP_IN_DATA:
            continue
        shutil.rmtree(child) if child.is_dir() else child.unlink()


def grade(task: Path, work: Path) -> dict:
    """Run the task's own tests against what the agent left. The agent's copy of tests/ is replaced first,
    so editing the tests cannot make a run pass."""
    shutil.rmtree(work / "tests", ignore_errors=True)
    shutil.copytree(task / "tests", work / "tests")
    env = dict(os.environ, PYTHONPATH=str(work), PYTHONDONTWRITEBYTECODE="1")
    for k in ("CLAUDE_CONFIG_DIR", "HEADROOM_DATA"):
        env.pop(k, None)
    try:
        p = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-p", "test_*.py"],
                           cwd=work, env=env, capture_output=True, text=True, timeout=120)
        return {"passed": p.returncode == 0, "grader_tail": (p.stderr or p.stdout)[-400:]}
    except subprocess.TimeoutExpired:
        return {"passed": False, "grader_tail": "grader timed out"}


_VERSION: dict = {}


def claude_version(cfg: dict) -> str:
    if "v" not in _VERSION:
        try:
            r = subprocess.run(list(cfg["claude_cmd"]) + ["--version"], capture_output=True, text=True, timeout=60)
            _VERSION["v"] = (r.stdout or r.stderr).strip()[:80]
        except Exception as exc:  # recorded, never fatal
            _VERSION["v"] = f"unknown ({type(exc).__name__})"
    return _VERSION["v"]


def execute(arm: str, task_id: str, rep: int, seed: int, cfg: dict, home: Path) -> dict:
    task = TASKS / task_id
    meta = json.loads((task / "task.json").read_text(encoding="utf-8"))
    env = arm_env(arm, home)
    projects = Path(env["CLAUDE_CONFIG_DIR"]) / "projects"
    data = Path(env["HEADROOM_DATA"])
    if CONFIG_OF[arm] == "hr":
        reset_data(data)
    work = Path(tempfile.mkdtemp(prefix=f"hrbench-{task_id}-"))
    shutil.copytree(task / "start", work, dirs_exist_ok=True)
    prompt = (task / "prompt.txt").read_text(encoding="utf-8").strip()
    improved = task / "improved_prompt.txt"
    before = snapshot_logs(projects)
    row = {"arm": arm, "task": task_id, "kind": meta["kind"], "rep": rep, "seed": seed, "started": now(),
           "model_pinned": cfg["model"], "claude_version": claude_version(cfg), "platform": sys.platform, "prompt_file": "prompt.txt", "flags": []}
    first = _claude(cfg, env, work, prompt, None)
    steps = [first]
    sid = (first.get("json") or {}).get("session_id")
    holds = hold_events(data) if CONFIG_OF[arm] == "hr" else 0
    row["holds"] = holds
    if holds and sid and arm in ("B", "C"):
        if arm == "C" and improved.is_file():
            second_prompt, row["prompt_after_hold"] = improved.read_text(encoding="utf-8").strip(), "improved_prompt.txt"
        else:
            second_prompt, row["prompt_after_hold"] = prompt, "prompt.txt (unchanged)"
        steps.append(_claude(cfg, env, work, second_prompt, sid))
    elif holds:
        row["flags"].append("hold logged but no session id to answer it")
    files = changed_logs(projects, before)
    counted = count_tokens(files)
    row.update(counted)
    row["log_files"] = len(files)
    row["cost_estimate_usd"] = cost_estimate(counted["tokens"], counted["models"], counted["cache_write_1h_tokens"])
    last = (steps[-1].get("json") or {})
    row["cli_reported"] = {"num_turns": last.get("num_turns"), "total_cost_usd": last.get("total_cost_usd"),
                           "usage": last.get("usage"), "is_error": last.get("is_error"),
                           "subtype": last.get("subtype")}
    row["turns"] = sum(((s.get("json") or {}).get("num_turns") or 0) for s in steps)
    row["seconds"] = round(sum(s["seconds"] for s in steps), 1)
    row["returncodes"] = [s["returncode"] for s in steps]
    row["result"] = grade(task, work)
    if any(s.get("timeout") for s in steps):
        row["flags"].append("timeout")
    if any((s.get("json") or {}).get("is_error") for s in steps):
        row["flags"].append("claude reported an error (usage limit, login or service): not a real result")
    if any(s.get("json") is None for s in steps):
        row["flags"].append("no JSON from claude (login, rate limit or crash): not a real result")
    if not files:
        row["flags"].append("no session log found: tokens unknown")
    reported = (last.get("usage") or {}) if holds == 0 else {}
    if reported and files:
        for k in ("input_tokens", "output_tokens"):
            if reported.get(k) is not None and reported[k] != counted["tokens"][k]:
                row["flags"].append(f"{k}: CLI says {reported[k]}, session log says {counted['tokens'][k]}")
    row["finished"] = now()
    shutil.rmtree(work, ignore_errors=True)
    return row


# ------------------------------------------------------------------ commands
def setup_env(home: Path) -> dict:
    """Environment for the install steps. `headroom mod install` always writes the mod's files to
    <home folder>/.headroom/claude-mod and ignores HEADROOM_DATA, so a fake home folder is used:
    the real ~/.headroom is never written (found and fixed 14 Dec: the first trial rewrote it)."""
    out = arm_env("B", home)
    fake = home / "home"
    fake.mkdir(parents=True, exist_ok=True)
    out["USERPROFILE"] = out["HOME"] = str(fake)
    return out


def cmd_setup(args) -> int:
    home = bench_home()
    for sub in ("claude/base", "claude/hr", "data/base", "data/hr"):
        (home / sub).mkdir(parents=True, exist_ok=True)
    (home / "bench_config.json").write_text(json.dumps(load_config(), indent=2) + "\n", encoding="utf-8")
    print(f"bench home: {home}")
    print("Installing Headroom into the H config folder only (your real ~/.claude is not touched)...")
    env = setup_env(home)
    for cmd in ([sys.executable, "-m", "headroom", "mod", "install"],
                [sys.executable, "-m", "headroom", "route", "install", "--yes"]):
        r = subprocess.run(cmd, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
        print(("ok   " if r.returncode == 0 else "FAIL ") + " ".join(cmd[2:]))
        if r.returncode:
            print((r.stderr or r.stdout).strip()[-600:])
    print("\nNow log in once per config folder (each opens the normal login). Do this yourself; the runner never handles credentials:")
    for sub in ("base", "hr"):
        print(f'  PowerShell:  $env:CLAUDE_CONFIG_DIR="{home / "claude" / sub}"; claude')
    print("Then: python benchmarks/run_bench.py doctor")
    return 0


def cmd_doctor(args) -> int:
    home, cfg = bench_home(), load_config()
    bad = 0
    for arm in ("A", "B"):
        env = arm_env(arm, home)
        work = Path(tempfile.mkdtemp(prefix="hrbench-doctor-"))
        res = _claude(cfg, env, work, "Reply with the single word: ok", None)
        shutil.rmtree(work, ignore_errors=True)
        j = res.get("json") or {}
        ok = res["returncode"] == 0 and not j.get("is_error")
        bad += not ok
        print(f"{'ok  ' if ok else 'FAIL'} arm {arm}: model_asked={cfg['model']} reply={str(j.get('result'))[:30]!r} "
              f"{'' if ok else (res.get('stderr') or res.get('stdout_tail') or '')[:200]}")
    settings = Path(arm_env("B", home)["CLAUDE_CONFIG_DIR"]) / "settings.json"
    base = Path(arm_env("A", home)["CLAUDE_CONFIG_DIR"]) / "settings.json"
    print(f"H config has Headroom hook entries: {'route-hint' in settings.read_text(encoding='utf-8') if settings.is_file() else False}")
    print(f"base config has Headroom hook entries (must be False): {'headroom' in base.read_text(encoding='utf-8').lower() if base.is_file() else False}")
    return 1 if bad else 0


def set_file(home: Path, kind: str, name: str, ext: str) -> Path:
    return home / (f"{kind}{ext}" if name == "main" else f"{kind}-{name}{ext}")


def cmd_plan(args) -> int:
    home = bench_home()
    tasks = args.tasks.split(",") if args.tasks else sorted(p.name for p in TASKS.iterdir() if (p / "task.json").is_file())
    arms = args.arms.split(",")
    entries = [{"arm": a, "task": t, "rep": r} for t in tasks for a in arms for r in range(1, args.reps + 1)]
    random.Random(args.seed).shuffle(entries)
    plan = {"created": now(), "seed": args.seed, "entries": entries}
    path = set_file(home, "plan", args.set, ".json")
    if path.exists() and not args.force:
        print(f"{path} exists; pass --force to replace it (a replaced plan is a deviation: note it in the report)")
        return 1
    home.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(plan, indent=1) + "\n", encoding="utf-8")
    print(f"planned {len(entries)} runs, shuffled with seed {args.seed}, saved to {path}")
    return 0


def done_keys(home: Path, name: str = "main") -> set:
    p = set_file(home, "runs", name, ".jsonl")
    if not p.is_file():
        return set()
    rows = [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]
    # a run flagged as a harness fault (no JSON, no log, timeout) is kept in the file and listed as excluded, but its slot is run again
    return {(r["arm"], r["task"], r["rep"]) for r in rows if not is_fault(r)}


def cmd_run(args) -> int:
    home, cfg = bench_home(), load_config()
    plan = json.loads(set_file(home, "plan", args.set, ".json").read_text(encoding="utf-8"))
    done = done_keys(home, args.set)
    todo = [e for e in plan["entries"] if (e["arm"], e["task"], e["rep"]) not in done]
    if args.limit:
        todo = todo[: args.limit]
    bad_in_a_row = 0
    for e in todo:
        row = execute(e["arm"], e["task"], e["rep"], plan["seed"], cfg, home)
        with set_file(home, "runs", args.set, ".jsonl").open("a", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(row) + "\n")
        print(f"{e['arm']:>2} {e['task']:<18} rep {e['rep']}  pass={row['result']['passed']}  "
              f"tokens={sum(row['tokens'].values()):,}  turns={row['turns']}  holds={row['holds']}  flags={len(row['flags'])}")
        bad_in_a_row = bad_in_a_row + 1 if is_fault(row) else 0
        if bad_in_a_row >= 2:   # a login problem or a usage limit: stop instead of filling the file with garbage
            print("STOPPING: two harness faults in a row (login, rate limit or crash). Fix it, then run again: the plan resumes.")
            return 3
    print(f"{len(todo)} run(s) done this call; runs file: {set_file(home, 'runs', args.set, '.jsonl')}")
    return 0


def cmd_status(args) -> int:
    home = bench_home()
    pf = set_file(home, "plan", args.set, ".json")
    plan = json.loads(pf.read_text(encoding="utf-8")) if pf.is_file() else {"entries": []}
    done = done_keys(home, args.set)
    print(f"{len(done)} of {len(plan['entries'])} planned runs recorded in {home}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("setup")
    sub.add_parser("doctor")
    p = sub.add_parser("plan")
    p.add_argument("--reps", type=int, default=2)
    p.add_argument("--tasks", default="")
    p.add_argument("--arms", default="A,A2,B", help="C is off by default: the Prompt Coach hold does not fire under claude -p (pilot, 14 Dec)")
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--force", action="store_true")
    p.add_argument("--set", default="main", help="name of this run set (pilot, main...): own plan and runs file")
    r = sub.add_parser("run")
    r.add_argument("--limit", type=int, default=0)
    r.add_argument("--set", default="main")
    st = sub.add_parser("status")
    st.add_argument("--set", default="main")
    args = ap.parse_args(argv)
    return {"setup": cmd_setup, "doctor": cmd_doctor, "plan": cmd_plan, "run": cmd_run, "status": cmd_status}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
