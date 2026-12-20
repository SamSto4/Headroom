# Paper outline: "Does the Headroom plugin reduce Claude Code token use in headless sessions? A pre-registered controlled benchmark" (title updated 14 Dec after the pilot showed the Prompt Coach does not run headless)

Status: outline only, written 14 Dec 2026 before any run. **No results exist; no sentence below states one.** Working title; authors and venue style are for Sam and Yoshi to choose.

The paper is built by a script from `runs.csv` (Results, tables, figures, abstract numbers), so no figure or number is typed by hand. Everything else is prose written once, now, and changed later only as a logged deviation.

## Structure (each section says what it must contain)

1. **Abstract.** Question, design, n, main result as a range with its interval, the pass-rate result beside it, the main limit. If the result is null, the first sentence says so. Numbers are filled by the script.
2. **Introduction.** The problem (usage limits, weak first prompts), what Headroom does, the research question and the primary hypothesis, stated before data. Contributions listed plainly; no claim of generality.
3. **Background and related work.** Only sources that were opened and read, each with the date accessed. Candidates to verify before citing: Claude Code documentation (hooks, headless mode, config folder), the ccusage project (token counting), prior work on prompt quality and LLM cost/quality trade-offs. **No citation is added from memory.** The researcher agent finds them; each is checked against the page.
4. **System under test.** Headroom's three parts as shipped (version = repo commit hash), what each does, what is out of scope (nudges, which need long sessions).
5. **Method.**
   - 5.1 Design: arms A, A2, B, C; why an A/A control; randomised interleaved order and seed.
   - 5.2 Tasks: how made, frozen hash, vague vs specific, pass/fail by tests, what the tests do not check.
   - 5.3 Measures: the four token counts, estimated dollars (labelled), turns, pass rate, time; how each is obtained and cross-checked.
   - 5.4 **Pre-specified primary outcome and analysis** (see below).
   - 5.5 Procedure: environment (OS, Claude Code version, model, config isolation), run protocol, scripted user on a hold.
   - 5.6 Deviations: a table, empty if none.
6. **Results.** Pilot first, then the full run. For each prompt type and arm: pass rate, median tokens and interval, individual runs shown. Harness validity (A/A gap, grader checks, token cross-check). Dropped or flagged runs listed. A plain-words sentence per figure.
7. **Discussion.** What the data supports, what it does not, and alternative explanations (for example: savings from tasks failing early, router changing the model used, hook text overhead).
8. **Threats to validity.** Internal (order effects, state leakage, scripted user), construct (tests as "quality", list-price dollars on a subscription), external (one machine, one OS, one model, small synthetic Python tasks, short sessions), statistical (small n, multiple comparisons).
9. **Limitations and non-claims.** What is not measured: macOS, other models, long sessions, nudges, real users.
10. **Reproducibility.** Commit hashes, the one command that rebuilds every figure, where the raw `runs.jsonl` is, what is withheld and why.
11. **Data and code availability, author contributions, conflicts of interest.** The authors build the product being tested: stated in the paper, in a conflict-of-interest paragraph, and in the abstract's last line.
12. **References.** Verified sources only.

## Added statistical rules (to be fixed in the protocol before the pilot is read)

- **Primary outcome:** per-task paired difference in total tokens per passing run, arm B minus arm A, taken within task. One primary comparison; everything else is labelled exploratory.
- **Estimation:** median paired difference with a bootstrap 95% interval, resampling runs within task and then tasks. Effect shown in tokens and in percent of baseline, as a range.
- **Noise floor:** the A/A paired difference gives the null spread; a Headroom effect smaller than that is reported as indistinguishable from noise.
- **Pass rate:** difference with an exact or Wilson interval; a token saving is only discussed alongside it.
- **Multiplicity:** secondary comparisons (arm C, vague vs specific, each metric) are not tested for significance; they are reported as estimates with intervals, or corrected if tested.
- **Sample size:** chosen from the pilot spread to give a stated interval width, written down before the full run; if the budget cannot reach it, the paper says "inconclusive at this budget" instead of choosing a convenient n.
- **No optional stopping:** the number of runs is fixed by the plan file; looking at partial results does not change it.
- **Pre-registration:** the commit that locks the protocol and the frozen task hashes is cited in the paper by hash and date.

## Style rules

Plain, hedged where the data is, no marketing words (no "significantly" unless a test is run and reported), every figure caption states n and the method, every table traces to `runs.csv`, results written in past tense, null results in the abstract.
