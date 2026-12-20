# Benchmarks

## The with/without Headroom test

Design and rules: [`PROTOCOL.md`](PROTOCOL.md). Results: [`results/paper/paper.pdf`](results/paper/paper.pdf). Headline: Headroom (router hint only; the Prompt Coach does not run headless) used about 2.5% more total tokens, with every task passing in every arm.

- `tasks/`: 12 frozen made-up Python tasks (6 vague, 6 specific) with grader tests. `python benchmarks/tasks/check_tasks.py` checks that each task's tests fail on the untouched repo and on a wrong solution and pass on a good one, and that the frozen manifest still matches.
- `run_bench.py`: the runner (standard library only). Every arm runs in its own Claude config folder and Headroom data folder under `~/headroom-bench` (`HEADROOM_BENCH_HOME` moves it); your real `~/.claude` and `~/.headroom` are never read or written. Run it with the repo's own Python so the router hook can import `headroom`: `.venv\Scripts\python.exe benchmarks\run_bench.py setup`.
  1. `setup` installs Headroom into the `hr` config folder only, using a throwaway home folder (`headroom mod install` ignores `HEADROOM_DATA`, so without that it would rewrite the real `~/.headroom/claude-mod`).
  2. You log in once in each of the two config folders (the command is printed). The runner never handles credentials.
  3. `doctor` makes one tiny live call per arm and checks that the baseline folder has no Headroom entries.
  4. `plan` shuffles the runs with a recorded seed; `run --limit N` runs the next N; `status` counts them.
- `prices.json` ships empty: dollar estimates stay blank until a person copies in list prices with a source and date and sets `verified`.
- `tests/test_benchmark_harness.py` tests the runner with a fake `claude` (`tests/fixtures/fake_claude.py`): token counting (each reply once), grading that cannot be gamed by editing the tests, hold answers per arm, the memory reset between runs, resume, and isolation.

Not yet known, to be settled in the pilot: whether the mod's hold fires under `claude -p` (it is a panel in the app), and whether the mod loads from a separate config folder at all. The runner records the hold count of every run, so a mod that never fires shows as zero holds, not as a hidden result.
