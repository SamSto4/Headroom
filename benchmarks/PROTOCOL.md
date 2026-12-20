# Benchmark protocol: does Headroom save tokens, and at what cost to quality?

Status: **draft, agreed in a design interview with Yoshi on 14 Dec 2026**. No benchmark run exists yet, so this file contains no results. It is locked when the commit that adds the frozen task set is made, before any pilot result is looked at (section 9).

Rule above all others: **no number, chart or sentence goes out unless it traces to a raw run row, and a result is published whatever it shows.** `PLAN.md` stays the authority; where this file differs, bring it in line.

## 1. Question

On a fixed set of small coding tasks, does a Claude Code session with Headroom installed use fewer tokens than the same session without it, **without finishing fewer tasks correctly**? A cheaper result that fails the task is not a saving.

## 2. Design

Controlled A/B on a frozen task set (not a before/after of one person's history, which is confounded by changing habits and projects). Component checks support it; they make no whole-session claim.

| Arm | What it is |
|---|---|
| **A: baseline** | Claude Code with no Headroom hook, agents or router. |
| **B: Headroom, holds ignored** | Mod and router installed as a user gets them. When the Prompt Coach holds a prompt, the scripted user resends it unchanged. This is the realistic case (the hold log in `docs/benchmarks-writeup.md` section 3 shows 81% of holds were sent unchanged). |
| **C: Headroom, holds followed** | As B, but on a hold the scripted user sends a pre-written improved prompt. **Upper bound, always labelled so.** Dropped, and the report says why, if holds do not fire under `claude -p` (checked in the pilot). |
| **A/A control** | Baseline against baseline. Measures the harness's own noise. Any Headroom difference smaller than the A/A gap is reported as noise. |

## 3. Isolation (arms differ only by Headroom)

- Each arm has its own config folder (`CLAUDE_CONFIG_DIR`). A and A/A have no Headroom files; B and C have the mod and router installed by the normal install command.
- Same pinned model (Sonnet 5.5, `claude-sonnet-5-5`), same Claude Code version, same machine, headless `claude -p`, for every arm. Versions are recorded per run.
- A fresh copy of the throwaway repo for every run. Nothing carries over between runs.
- Run order is randomised and interleaved across arms, so a slow hour or a usage window cannot land on one arm. The random seed is recorded.
- Subscription only, never the API.

## 4. Tasks

- **12 tasks**, frozen: 6 vague prompts (the kind a beginner writes) and 6 well-specified ones. The Prompt Coach only acts on complex build-type prompts, so the two kinds are reported **separately and never blended into one average**.
- Python, small, on a made-up repo. Synthetic only: no real prompts, names or code from Yoshi's work (the repo stays ready to go public).
- Each task has an objective pass/fail test suite. "Quality" means the suite passes. No opinion grading, so blinding the grader is not needed; the grader is a script that never sees the arm label.
- Each vague task has a pre-written improved prompt for arm C and a fixed scripted reply for arm B.
- Frozen task files carry a hash recorded in the protocol commit.

## 5. Metrics (all per run)

1. Tokens by type: input, output, cache write, cache read. Taken from the run's own session log. Cross-checked against `benchmarks/ccusage_compare.py`; a run that disagrees is flagged and listed, not used silently.
2. Estimated dollar cost from list prices, labelled **estimate** (never billed amounts).
3. Turns and retries to reach a passing result.
4. Pass/fail by the task's test suite.
5. Wall-clock time, recorded but not headlined.

**Savings are net of Headroom's own overhead** (hook text, extra turns). Every arm is measured with everything on, so overhead is inside the number.

A saving is only reported for tasks that pass. Pass rate per arm is shown next to every cost figure.

## 6. Statistics

- At least 5 runs per task per arm; final size set from the pilot (section 8).
- Report median and spread per task and per prompt type, with every individual run plotted.
- Confidence ranges by bootstrap, computed by a script tested on made-up data with a known answer.
- If a range includes zero, or the difference is below the A/A gap, the report says **"no measurable difference"**. It is not rounded up.
- Savings are quoted as a range in tokens and in estimated dollars, never as one headline percentage.
- No run is dropped silently. A dropped run (crash, rate limit, harness fault) is listed with its reason; the count of dropped runs per arm is reported.

## 7. Components (supporting, no whole-session claim)

- **Prompt Coach:** hold rate per prompt type in the runs; the existing labelled sets are synthetic, so they test the rules, not the user effect.
- **Nudges:** they fire at 80% of the 5-hour limit or 70% context fill, which short tasks do not reach. **No nudge savings number is claimed.** The report states whether any fired, plus a rule check on fixture logs.
- **Router:** (a) agreement with the 59 labelled cases in `tests/fixtures/router_cases.jsonl` (made up, so it measures the rules); (b) a small whole-session run with the router on, reporting how often Claude followed the hint and the token and cost difference.
- **Token accuracy:** `ccusage_compare.py` on the benchmark's own logs.

## 8. Phases and go/no-go

1. **Harness checks, before any real run.** Each task's tests fail on the untouched repo and on a deliberately broken solution, and pass on a known-good one. The analysis script is tested on made-up data. Verify: holds fire under `claude -p`; the config-folder isolation really keeps Headroom out of arm A; the mod installs into a non-default config folder; per-run token logs can be separated.
2. **Pilot:** 3 tasks × 2 runs × (A, B, C) plus A/A. Reports cost per run and run-to-run spread.
3. **Full run:** size set from the pilot: enough runs that the spread is smaller than a saving worth reporting, capped by what the subscription limits allow. If no honest conclusion is reachable inside the cap, the report says the benchmark **cannot resolve the question** and shows the pilot as is.

## 9. Locking and deviations

The task set, metrics, run counts, grading scripts and analysis script are committed before any pilot result is read. Later changes are written into the report as **deviations**, with date and reason. Failed or null results are published.

## 10. Deliverables (`benchmarks/results/`, one command to rebuild)

- `runs.csv`: one row per run: arm, task, run number, seed, model, Claude Code version, the four token counts, estimated cost, turns, pass/fail, flags.
- `summary.xlsx`: summary tables with visible formulas.
- Charts (PNG) drawn by a script from `runs.csv` only, so they cannot drift from the numbers.
- A short report with the method, the limits and every deviation.

Chart rules: axes start at zero; every run is plotted as a dot; error ranges shown; the title states the plain finding, including "no measurable difference"; arm C is always visibly marked "upper bound"; each caption gives n, method and limits.

Raw run data is committed only if it holds no personal data or real-work prompt text (synthetic tasks only, so expected to be fine; checked before commit).

## 11. Scope of the claim

One Windows 11 machine, one Claude Code version, one model, Python tasks only, short sessions. The report makes **no claim** for macOS, other models, other languages, or long real-world sessions, and says the savings in long sessions with nudges are not measured.

## 12. Known weaknesses stated up front

- Short scripted tasks understate anything that builds up over a long chat (stale context, usage-limit nudges).
- Dollar figures are estimates from list prices; subscription plans are not billed per token.
- Headless `claude -p` is not identical to a person typing in a live session; the pilot checks the hook paths it relies on.
- Claude's output varies run to run; that is why runs repeat and why the A/A control exists.
- Existing repo measurements are not reused as evidence: the hold effect and the nudge effect in `docs/benchmarks-writeup.md` are inconclusive there, and the write-up (57 golden prompts, 250 ms deadline) disagrees with the files (47 lines, 300 ms in PLAN and README). Those are fixed or reconciled separately, not here.

## 13. Open items (settled before the lock commit)

- ~~The 12 tasks and their tests~~ written 14 Dec in `benchmarks/tasks/` (6 vague, 6 specific, stdlib `unittest`). `python benchmarks/tasks/check_tasks.py` checks that each task's tests fail on the untouched repo and on a wrong solution and pass on a good one, and that the frozen `MANIFEST.sha256` still matches. Not yet run by an agent: whether Claude can solve them, and whether vague prompts are solvable from the starting repo, is for the pilot to show.
- The cost-per-token price table and its source date.
- The exact install command for B and C into a separate config folder.

## 14. Paper-grade report (added 14 Dec, at Yoshi's request)

The final report is written as a research paper; its structure, the pre-specified primary outcome and the statistical rules are in [`paper/OUTLINE.md`](paper/OUTLINE.md). Those rules count as part of this protocol and lock with it. The paper is built by script from `runs.csv`; it adds nothing the data does not show, cites only sources that were opened and checked, and states in its abstract that the authors build the product tested.

## 15. Deviations and pilot design (written 14 Dec 2026, before any pilot run was analysed)

**Deviation 1: the Prompt Coach does not run under `claude -p`; arm C is dropped.** A probe on 14 Dec (before the pilot) with the arm-B config sent "Let's make a web page.", a prompt the project's own golden set scores 1/7. No hold was logged (the mod-log folder was never created), the prompt went through unchanged and Claude built the page. The same probe showed the router hook does fire headless (it wrote its decision log). Section 2 already said arm C is dropped if holds do not fire; it is dropped. Consequences, stated in the paper:
- Arm B is **the router hint plus the installed plugin, with the Prompt Coach inactive**. It is not "Headroom as an interactive user gets it".
- **The benchmark makes no claim about the Prompt Coach or about holds.** Testing the coach needs an interactive session, which is not automated here.
- The scripted-user logic and arm C stay in the code (tested with a fake `claude`), off by default.

**Deviation 2 (pricing):** the pilot probe showed Claude Code here writes its cache almost entirely as 1-hour writes. The cost estimate now prices the 1-hour share at $4 per million tokens, not the 5-minute $2.50 (`prices.json`). Estimates stay estimates.

**Pilot design (fixed now):** tasks `v3-paginate`, `v6-cache` and `s4-semver`; arms A, A2, B; 2 runs each; seed 1; 18 runs in the run set named `pilot`, kept apart from the full run's data. The pilot sets the size of the full run; its runs are published as a pilot and are not pooled into the full run. A 3-run probe on `v1-slugify` (one run each of A, B, C) was made before this section was written; it is in the repository history only as a description here: all three solved the task, about 22 seconds and about $0.085 per run by the CLI's own estimate, and the session-log token counts matched the CLI's reported usage exactly.

## 16. Pilot results, a third deviation, and the full run's design (14 Dec 2026, before any full-run run)

**Pilot (18 runs, 3 tasks, arms A, A2, B, 2 runs each; `benchmarks/results/pilot/`).** No run was a harness fault. Pass counts: A 6/6, A2 5/6, B 6/6. Median total tokens of passing runs: A 117,211, A2 116,917, B 119,213. Median over the three tasks of B minus A: +2,430 tokens (about +2%), A2 minus A (the noise floor): +244. Three tasks cannot support an interval worth reading; the full run exists for that. Observed spread: within `v3-paginate` and `v6-cache` runs were within about 2% of each other; `s4-semver` ranged from 58,753 to 155,036 tokens across six runs, so run-to-run variation is dominated by how many turns Claude takes on open-ended tasks. Every run took about 20 to 30 seconds. The CLI's reported usage matched the session-log token counts on every run (no flags). **The pilot is not evidence for or against Headroom.**

**Deviation 3: two grading flaws found by the pilot, in frozen tasks.** One A2 run failed `v3-paginate`'s tests only because the test required page 0 to return `[]` while the task never said what page 0 does (the run raised an error, a reasonable reading). An audit of all 12 tasks found one more such test: `v6-cache` required the wrapper to keep the function's `__name__`, never stated. Fixes, made before any full-run data: `v3-paginate`'s docstring now says "A page below 1 or past the end gives []", and the `__name__` test in `v6-cache` was removed. The manifest was re-frozen. The pilot's `v3-paginate` runs used the old version and that task's pass rate there is not meaningful.

**Full run design (fixed now):** all 12 tasks, arms A, A2 and B, 10 runs per task per arm = 360 runs, run set `main`, seed 2026, order shuffled across everything. At about 25 seconds a run this is about 2.5 hours. Reasoning for 10: spread inside a task is small except for the open-ended tasks, the effect being looked for is a few percent, and with 12 tasks the bootstrap over tasks is the binding limit, not the runs per task; more runs per task would not narrow it much, more tasks would, and the task set is frozen. The runner stops after two harness faults in a row (a login problem or a usage limit); faulty runs are kept in the file, listed as excluded, and their slots are run again. No look at partial results changes the plan.

**Refinement before any full-run data (14 Dec, analysis only):** a comparison is read as a result only when at least 6 tasks have passing runs in both arms; with fewer the analysis prints "not interpretable". This was added after the pilot's 3-task run produced a one-sided interval that would otherwise have been read as "more tokens". The pilot's printed verdict is therefore not meaningful. The legend of arm B was corrected to "router hint".

**Full run interrupted by the usage limit (14 Dec).** The first full-run pass recorded 360 rows, but from the 116th on (245 rows) Claude returned an error at once (`is_error` true, zero tokens): the subscription usage limit had run out. My stop rule did not fire, because it only looked for missing JSON and these errors came back as valid JSON. This is a harness fault, not a result. Fixed the same day, before any full-run data was analysed: a run where Claude reports an error is now a fault, so it is excluded, its slot is run again, and two in a row stop the loop. The 245 faulty rows stay in the runs file and are listed as excluded in the paper; the 115 valid rows are kept, and the 245 empty slots are re-run under the same plan and seed (the design's rule for faulty runs, not a new plan).

## 17. Full-run outcome (19 Dec 2026)

All 360 planned runs (12 tasks x arms A, A2, B x 10) have one valid result each; the file also holds 248 excluded rows (usage-limit errors and one other fault), listed in the paper's Appendix A. Raw rows: `results/runs.raw.jsonl`. Outputs: `results/runs.csv`, `summary.xlsx`, `results.json`, `figures/`, `paper/paper.html` and `paper.pdf`, all rebuilt by `analyze.py` and `paper/build_paper.py`. The headline and its limits are in the paper, not repeated here. A bug found while analysing (error rows logged under the model name `<synthetic>` made the real data look like test data) was fixed in the analysis with a test; it changed no number.
