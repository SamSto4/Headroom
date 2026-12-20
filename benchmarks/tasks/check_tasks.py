"""Harness check for the benchmark tasks (protocol section 8, step 1).

For every task under benchmarks/tasks/:
  1. the grader tests FAIL on the untouched starting repo,
  2. the grader tests FAIL on a plausible but wrong solution (broken/),
  3. the grader tests PASS on the known-good solution (solution/),
  4. the required files exist (vague tasks also need improved_prompt.txt).
It also checks the frozen manifest, so a task cannot change after the lock
without the change showing up.

    python benchmarks/tasks/check_tasks.py                  # check
    python benchmarks/tasks/check_tasks.py --write-manifest  # re-freeze (a deviation: say so in the report)

Standard library only. Exit 0 = every check passed.
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MANIFEST = ROOT / "MANIFEST.sha256"


def task_dirs():
    return sorted(p for p in ROOT.iterdir() if (p / "task.json").is_file())


def run_tests(workdir):
    env = dict(os.environ, PYTHONPATH=str(workdir), PYTHONDONTWRITEBYTECODE="1")
    proc = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-p", "test_*.py"],
        cwd=workdir, env=env, capture_output=True, text=True, timeout=120)
    return proc.returncode == 0


def build(task, overlay=None):
    work = Path(tempfile.mkdtemp(prefix="hrbench-"))
    shutil.copytree(task / "start", work, dirs_exist_ok=True)
    shutil.copytree(task / "tests", work / "tests")
    if overlay:
        shutil.copytree(task / overlay, work, dirs_exist_ok=True)
    return work


def manifest_lines():
    lines = []
    for f in sorted(ROOT.rglob("*")):
        if f.is_file() and f.suffix not in {".pyc"} and "__pycache__" not in f.parts \
                and f.name not in {"MANIFEST.sha256", "check_tasks.py"}:
            data = f.read_bytes().replace(b"\r\n", b"\n")
            lines.append(f"{hashlib.sha256(data).hexdigest()}  {f.relative_to(ROOT).as_posix()}")
    return lines


def main():
    if "--write-manifest" in sys.argv:
        MANIFEST.write_text("\n".join(manifest_lines()) + "\n", encoding="utf-8", newline="\n")
        print(f"wrote {MANIFEST.name} ({len(manifest_lines())} files)")
        return 0
    problems = []
    tasks = task_dirs()
    kinds = {"vague": 0, "specific": 0}
    for task in tasks:
        meta = json.loads((task / "task.json").read_text(encoding="utf-8"))
        kinds[meta["kind"]] += 1
        need = ["prompt.txt", "start", "tests", "solution", "broken"]
        if meta["kind"] == "vague":
            need.append("improved_prompt.txt")
        for n in need:
            if not (task / n).exists():
                problems.append(f"{task.name}: missing {n}")
        if problems and problems[-1].startswith(task.name):
            continue
        checks = [("untouched start fails", None, False),
                  ("broken solution fails", "broken", False),
                  ("known-good solution passes", "solution", True)]
        for label, overlay, want in checks:
            work = build(task, overlay)
            try:
                got = run_tests(work)
            finally:
                shutil.rmtree(work, ignore_errors=True)
            ok = got == want
            print(f"{'ok  ' if ok else 'FAIL'} {task.name}: {label}")
            if not ok:
                problems.append(f"{task.name}: {label}")
    if kinds != {"vague": 6, "specific": 6}:
        problems.append(f"expected 6 vague and 6 specific tasks, found {kinds}")
    if MANIFEST.is_file():
        if MANIFEST.read_text(encoding="utf-8").splitlines() != manifest_lines():
            problems.append("manifest does not match the files on disk (a frozen task changed)")
        else:
            print("ok   manifest matches")
    else:
        problems.append("MANIFEST.sha256 missing (run --write-manifest to freeze)")
    if problems:
        print("\nPROBLEMS:\n  " + "\n  ".join(problems))
        return 1
    print(f"\nall checks passed on {len(tasks)} tasks")
    return 0


if __name__ == "__main__":
    sys.exit(main())
