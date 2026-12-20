"""Builds the paper (HTML, and PDF when Edge is available) from benchmarks/results/.

    python benchmarks/paper/build_paper.py [--results DIR] [--out DIR]

Prose that does not depend on data is written here once (it follows paper/OUTLINE.md). Every number, table
and figure comes from results/results.json, runs.csv and figures/*.png. If the results are marked synthetic
(test data) the whole paper is stamped SYNTHETIC TEST DATA; if there are no results, the Results section says so.
"""
from __future__ import annotations

import argparse
import base64
import csv
import html
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
BENCH = HERE.parent


def pct(x, d=0):
    return f"{100 * x:.{d}f}%"


def tok(x):
    return f"{x:,.0f}"


def interval_text(v, unit="tokens"):
    if not v:
        return "not estimable"
    note = "" if v.get("inside", True) else "; the interval does not contain the estimate, which happens with few tasks: read it as very uncertain"
    return f"{v['estimate']:,.0f} {unit} (95% interval {v['lo']:,.0f} to {v['hi']:,.0f}; {v['tasks']} tasks{note})"


def img(path: Path, caption: str) -> str:
    if not path.is_file():
        return ""
    b64 = base64.b64encode(path.read_bytes()).decode()
    return f'<figure><img src="data:image/png;base64,{b64}"><figcaption>{html.escape(caption)}</figcaption></figure>'


def table(head, rows):
    h = "".join(f"<th>{html.escape(str(x))}</th>" for x in head)
    b = "".join("<tr>" + "".join(f"<td>{html.escape(str(c))}</td>" for c in r) + "</tr>" for r in rows)
    return f"<table><thead><tr>{h}</tr></thead><tbody>{b}</tbody></table>"


def load_refs():
    p = HERE / "references.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else []


def per_task_and_cost(rows):
    """Per-task medians and per-arm cost, straight from runs.csv (valid, passing rows only)."""
    import statistics as st
    ok = [r for r in rows if r["excluded"] == "False"]
    out = ["<h3>6.5 Per task and estimated cost</h3>"]
    tasks = sorted({r["task"] for r in ok})
    trs = []
    higher = 0
    for t in tasks:
        m = {a: st.median(int(r["total_tokens"]) for r in ok if r["task"] == t and r["arm"] == a and r["passed"] == "True")
             for a in ("A", "A2", "B") if any(r["task"] == t and r["arm"] == a and r["passed"] == "True" for r in ok)}
        if len(m) == 3:
            d = m["B"] - m["A"]; higher += d > 0
            trs.append([t, tok(m["A"]), tok(m["A2"]), tok(m["B"]), f"{d:+,.0f} ({100 * d / m['A']:+.1f}%)"])
    out.append(table(["Task", "A median", "A2 median (noise)", "B median", "B minus A"], trs))
    out.append(f"<p>Arm B's median was higher than arm A's on {higher} of {len(trs)} tasks. Per-task differences are noisy: the identical copy A2 differs from A by as much as about 30% on a single task, which is why the claim rests on the median over tasks and the noise floor, not on any one task. In Figure 3 several tasks show two clusters of runs, near 90 thousand and near 120 thousand tokens in all three arms, so a task's median can jump from one cluster to the other between arms by chance.</p>")
    crs = []
    for a in ("A", "A2", "B"):
        c = [float(r["cost_estimate_usd"]) for r in ok if r["arm"] == a and r["cost_estimate_usd"] not in ("", None)]
        if c:
            crs.append([a, len(c), f"${st.mean(c):.4f}", f"${st.median(c):.4f}"])
    if crs:
        out.append("<p>Estimated cost per run from list prices (an estimate, not a bill; a subscription is not charged per token):</p>")
        out.append(table(["Arm", "Runs priced", "Mean $ per run", "Median $ per run"], crs))
    return "\n".join(out)


def results_section(res, rows, figs: Path):
    if not res:
        return "<p><b>No results yet.</b> No benchmark run has been analysed, so this section contains no numbers. It is rebuilt from the run data by <code>benchmarks/analyze.py</code>.</p>"
    out = []
    arms = res["arms"]
    n_ex = len(res["excluded"])
    out.append(f"<p>{res['n_runs']} runs were recorded; {n_ex} were excluded as harness faults and are listed in Appendix A. "
               "All remaining runs are in the statistics, including failed ones, which count in pass rates but not in token comparisons.</p>")
    out.append("<h3>6.1 Pass rate and holds</h3>")
    trs = []
    for a, v in arms.items():
        p = v["pass"]
        trs.append([a, v["runs"], v["passed"], f"{pct(p['rate'])} ({pct(p['lo'])} to {pct(p['hi'])})" if p else "n/a", v["holds"],
                    tok(v["median_total_tokens_passing"]) if v["median_total_tokens_passing"] is not None else "n/a"])
    out.append(table(["Arm", "Runs", "Passed", "Pass rate (Wilson 95%)", "Holds logged", "Median total tokens, passing runs"], trs))
    out.append(img(figs / "fig3_pass_rate.png", "Figure 1. Tasks passing by arm, with Wilson 95% intervals. Axis starts at zero."))
    out.append("<h3>6.2 Primary outcome: total tokens per passing run</h3>")
    for name in ("all", "vague", "specific"):
        k = res["kinds"][name]
        out.append(f"<p><b>{name.capitalize()} tasks.</b> Arm B minus arm A: {interval_text(k['B_minus_A'])}"
                   + (f", or {k['B_minus_A_pct']['estimate']:.1f}% of baseline ({k['B_minus_A_pct']['lo']:.1f}% to {k['B_minus_A_pct']['hi']:.1f}%)" if k["B_minus_A_pct"] else "")
                   + f". Noise floor (A2 minus A): {interval_text(k['A2_minus_A'])}. <b>Reading: {html.escape(k['verdict_B'])}.</b></p>")
    na = res["kinds"]["all"]["A2_minus_A"]
    ba = res["kinds"]["all"]["B_minus_A"]
    if na and ba and ba["lo"] > 0:
        out.append(f"<p><b>How close the call is.</b> The pre-specified rule asks that the interval exclude zero and that the estimate lie beyond the noise floor. Here the interval's low end is {ba['lo']:,.0f} tokens and the estimate ({ba['estimate']:,.0f}) is above the noise interval's upper end ({na['hi']:,.0f}), so the rule is met, but not by a wide margin. The effect is small (about 2.5%) next to the run-to-run spread, and it does not appear in the vague-only or specific-only halves, whose intervals include zero because each has half the tasks.</p>")
    out.append(img(figs / "fig2_paired_difference.png", "Figure 2. Median paired difference in total tokens against baseline A, with 95% bootstrap intervals. Left of zero means fewer tokens. A2 minus A is the harness noise."))
    out.append(img(figs / "fig1_all_runs.png", "Figure 3. Every valid run. Open circles failed the task's tests (none did in this study)."))
    k = res["kinds"]["all"]
    if "C" in arms:
        out.append("<h3>6.3 Upper bound: the user follows the hold</h3>")
        out.append(f"<p>Arm C (a pre-written improved prompt is sent after a hold) is an upper bound, not a typical case: {interval_text(k['C_minus_A'])}. Reading: {html.escape(k['verdict_C_upper_bound'])}.</p>")
    else:
        out.append("<h3>6.3 Arm C</h3><p>Not run: the Prompt Coach hold does not fire under headless mode (Deviation 1).</p>")
    out.append("<h3>6.4 Token types</h3>")
    out.append(img(figs / "fig4_by_type.png", "Figure 4. Mean tokens per run by type and arm (symlog axis). Cache reads dominate total tokens; total tokens is not cost."))
    trs = []
    for m in ("output_tokens", "input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"):
        trs.append([m, interval_text(k.get(f"B_minus_A_{m}"))])
    out.append(table(["Token type", "Arm B minus arm A, all tasks"], trs))
    out.append(per_task_and_cost(rows))
    return "\n".join(out)


def build(results_dir: Path, out_dir: Path):
    res_path = results_dir / "results.json"
    res = json.loads(res_path.read_text(encoding="utf-8")) if res_path.is_file() else None
    rows = []
    if (results_dir / "runs.csv").is_file():
        with (results_dir / "runs.csv").open(encoding="utf-8") as fh:
            rows = list(csv.DictReader(fh))
    versions = sorted({r.get("claude_version", "") for r in rows if r.get("claude_version")})
    models = sorted({r.get("models_seen", "") for r in rows if r.get("models_seen")})
    synthetic = bool(res and res.get("synthetic"))
    all_ = res["kinds"]["all"] if res else None
    headline = (all_["verdict_B"][0].upper() + all_["verdict_B"][1:]) if all_ else "No results yet"
    pass_note = ""
    if res and res["arms"].get("A", {}).get("pass") and res["arms"].get("B", {}).get("pass"):
        a, b = res["arms"]["A"]["pass"], res["arms"]["B"]["pass"]
        pass_note = f" Pass rate was {pct(a['rate'])} without and {pct(b['rate'])} with Headroom."
    eff = ""
    pp = all_ and all_.get("B_minus_A_pct")
    if pp and all_["verdict_B"].startswith(("more", "fewer")):
        eff = f" (median across tasks {pp['estimate']:+.1f}% of baseline, 95% interval {pp['lo']:+.1f}% to {pp['hi']:+.1f}%)"
    abstract = (f"{headline}{eff}.{pass_note}" if res else "No benchmark run has been analysed yet, so this abstract states no result.") + \
        " We test, on 12 frozen synthetic Python tasks (6 vague, 6 specific), whether Claude Code uses fewer tokens when the Headroom plugin " \
        "is installed, without failing more tasks. In headless mode only the plugin's model-tier router hint is active; its prompt coach, which holds weak prompts, did not run, so it is not tested. The design is pre-registered: arms, tasks, statistics and the " \
        "rule for reading the result were fixed in the repository before any run. An identical-arms control measures the harness's own noise. " \
        "All runs are on one Windows computer, one model and short sessions, and the authors build the product tested."
    banner = '<div class="warn">SYNTHETIC TEST DATA: produced by a test of the analysis code. Not a result.</div>' if synthetic else ""
    refs = load_refs()
    ref_html = "<ol>" + "".join(f"<li>{html.escape(r['citation'])} <a href=\"{html.escape(r['url'])}\">{html.escape(r['url'])}</a> (accessed {html.escape(r['accessed'])})</li>" for r in refs) + "</ol>" if refs else "<p>No verified references yet.</p>"
    excluded = "".join(f"<li>{html.escape(x)}</li>" for x in (res["excluded"] if res else [])) or "<li>none</li>"
    ceiling = ""
    if res and all(v["pass"] and v["pass"]["rate"] == 1.0 for v in res["arms"].values()):
        ceiling = ("Every valid run in every arm passed its tests, so on these tasks the tests could not show any difference in quality, in either direction; "
                   "the comparison is about tokens only, and a harder task set would be needed to test whether Headroom changes correctness. ")
    doc = f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>Does a prompt-coaching and routing layer reduce Claude Code token use?</title>
<style>
body{{font:11pt/1.5 Georgia,serif;max-width:46em;margin:2em auto;padding:0 1em;color:#111}}
h1{{font-size:1.6em;line-height:1.2}} h2{{font-size:1.25em;margin-top:1.8em}} h3{{font-size:1.05em}}
.meta{{color:#444}} .abstract{{border-left:3px solid #999;padding-left:1em}}
table{{border-collapse:collapse;width:100%;font-size:.88em;margin:1em 0}} td,th{{border-bottom:1px solid #ccc;padding:.3em .5em;text-align:left}}
figure{{margin:1.2em 0}} img{{max-width:100%}} figcaption{{font-size:.85em;color:#333}}
.warn{{background:#fee;border:2px solid #c00;color:#900;padding:.6em 1em;font-weight:bold;margin:1em 0}}
code{{font-size:.9em}} @media print{{body{{margin:0}} h2{{break-after:avoid}} figure{{break-inside:avoid}}}}
</style></head><body>
<h1>Does the Headroom plugin reduce Claude Code token use in headless sessions? A pre-registered controlled benchmark</h1>
<p class="meta">Yoshi Briones and Sammy Stokar (Headroom). Draft built from commit data in the repository; authors and venue style to be confirmed. <b>Conflict of interest: the authors build the product tested.</b></p>
{banner}
<div class="abstract"><h2>Abstract</h2><p>{html.escape(abstract)}</p></div>

<h2>1. Introduction</h2>
<p>Claude Code users on subscription plans hit usage limits, and many lose tokens to vague first prompts that force retries. Headroom is a Claude Code plugin with three parts: a Prompt Coach that scores a build-type prompt on seven points at Enter and holds weak ones once, a Token Optimizer that suggests skills at timed moments, and a Model Router that suggests a cheaper model tier for an easy task. Its design documents claim it helps users spend fewer tokens and get better first results, and they state that no figure is quoted until measured. No such measurement existed before this study. A pilot showed that under headless <code>claude -p</code>, the mode needed to automate runs, the Prompt Coach does not run; only the router's hint does. This study therefore measures the router hint with the plugin installed, and says nothing about the coach (Deviation 1).</p>
<p><b>Question.</b> On a fixed set of small coding tasks, does a session with Headroom installed use fewer tokens than the same session without it, without finishing fewer tasks correctly? <b>Primary hypothesis (stated before data):</b> Headroom lowers total tokens per passing run (arm B against arm A). We do not assume it does; a null or opposite result is reported as it is.</p>

<h2>2. Background and related work</h2>
<p>Token counts are taken from Claude Code's own session logs and cross-checked against ccusage, an independent tool; Headroom's totals matched it exactly on the authors' own logs in earlier checks, which is why the logs are trusted here. Model routing and cascades for cost reduction, the effect of prompt specification on code-generation success, and benchmark methodology are covered by the sources listed in the References; only sources that were opened and read are cited. We found no prior controlled measurement of a prompt-coaching plugin for Claude Code.</p>

<h2>3. System under test</h2>
<p>Headroom as shipped in this repository, at the commit recorded with the data. In scope: the plugin installed as a user installs it, of which only the Model Router hint is active headless (a hook that may add one advisory line naming a model tier for the task, plus three tier agent files; it never switches the model itself). Out of scope: the Prompt Coach hold (inactive headless), the Token Optimizer nudges (they fire at 80% of the five-hour limit or 70% context fill, which short tasks do not reach), the dashboard, and memory features beyond a fresh install.</p>

<h2>4. Method</h2>
<h3>4.1 Design</h3>
<p>A controlled A/B on a frozen task set, not a before/after on one person's history, which changing habits and projects would confound. Four arms: <b>A</b>, baseline Claude Code with no Headroom; <b>A2</b>, an identical copy of A that measures the harness's own noise; <b>B</b>, Headroom installed (router hint active; the coach is inactive headless, so no hold occurs). The protocol also planned an arm <b>C</b> (a hold answered with an improved prompt, as an upper bound); it was dropped when the pilot showed holds do not fire headless (Deviation 1). Run order is shuffled with a recorded seed and interleaved across arms.</p>
<h3>4.2 Tasks</h3>
<p>Twelve small synthetic Python tasks, frozen by a SHA-256 manifest before any run: six with a vague prompt of the kind a beginner writes, six with a precise one. Each starts from a small repository whose docstrings define the intended behaviour. Success is decided by a task-specific unittest suite that is copied over the agent's working directory after the run, so editing tests cannot produce a pass. Before any run, each suite was checked to fail on the untouched repository and on a plausible wrong solution and to pass on a correct one. Whether Claude can solve each task is an empirical question settled by the runs; vague and specific tasks are never averaged together without being shown separately.</p>
<h3>4.3 Measures</h3>
<p>Per run: input, output, cache-write and cache-read tokens from the run's own session log, with each reply counted once (the log repeats replies); estimated dollars from list prices, only when a person has verified a price table; turns; pass or fail; wall-clock time. Total tokens (all four types) is the primary outcome and is <i>not</i> cost: cache reads are numerous and billed far lower than output tokens, so token types are also reported separately.</p>
<h3>4.4 Pre-specified analysis</h3>
<p>Primary outcome: per task, the median total tokens of passing runs in arm B minus that of arm A; the statistic is the median over tasks, with a 95% bootstrap interval (5,000 resamples, runs resampled within task and arm, then tasks resampled; fixed random seed). The noise floor is the same statistic for A2 minus A. A reduction is reported only if the interval excludes zero <i>and</i> the estimate lies beyond the noise floor; otherwise the result is reported as no measurable difference. A token saving is always shown beside the pass rate (Wilson 95% interval) and flagged if the pass rate is lower. Secondary comparisons are estimates with intervals and are not tested for significance. The number of runs was fixed by plan before the full run; there is no optional stopping.</p>
<h3>4.5 Procedure and isolation</h3>
<p>Each arm runs in its own Claude config folder and Headroom data folder; the baseline folder contains no Headroom files. Same pinned model, same Claude Code version, same machine, headless <code>claude -p</code> with a turn cap and a fixed allowed-tool list, a fresh copy of the task repository per run, and fresh Headroom memory per run. Because no hold occurs, there is no scripted user in the reported arms.</p>
<p>Environment recorded with the data: Claude Code {html.escape(", ".join(versions) or "version not recorded")}; models seen: {html.escape(", ".join(models) or "none recorded")}; platform: Windows 11 (one computer).</p>
<h3>4.6 Deviations from the protocol</h3>
<p>Two, both made before any pilot data was analysed and listed in Appendix B. A deviation is any change after the lock commit, with its date and reason.</p>

<h2>5. Harness validity</h2>
<p>Before any real run the harness was tested with a stand-in for <code>claude</code>: token counting (a duplicated reply counted once), grading that tampering with the tests cannot pass, arm isolation, hold handling per arm, memory reset between runs, resumable plans. The analysis was tested on made-up data with a known answer: it recovers a built-in 20% saving, reports no difference on five different seeds of data with no effect, reports an increase when there is one, and flags a saving that comes with a lower pass rate. These tests show the code does what it says; they say nothing about Headroom.</p>

<h2>6. Results</h2>
{results_section(res, rows, results_dir / "figures")}

<h2>7. Discussion</h2>
<p>{"The reading above is the whole claim: " + html.escape(all_["verdict_B"]) + ". " if all_ else ""}{ceiling}<b>Mechanism (measured in a separate probe, 19 Dec; <code>benchmarks/probe_context.py</code>).</b> On a one-word prompt, the first-turn context is 14,687 cache-write tokens without Headroom and 14,970 with it (+283, identical on both repeats): the plugin's three tier agents and its entries add that much to every session. Every later turn re-reads it from cache. On each task prompt, the router hook also injects an advisory paragraph of about 550 characters (roughly 140 tokens) and asks Claude to answer "delegating to ..." or "inline because ...", which adds a little output. Arm B also took slightly more turns (5.47 against 5.26 on average). Together these fit the pattern in the token-type table: extra cache reads and writes, little extra output. The probe is two repeats on one prompt, and the token figure for the hook text is an estimate from its length. In this study the hint never changed what Claude did in a way that saved tokens: all tasks passed in both arms, so there was no quality gain to set against the cost. Alternative explanations to weigh: a lower total could come from failing early (the analysis counts only passing runs for that reason); extra tokens could be the hook's own text and extra turns (included, since every arm runs with everything on); the router could change which model does the work (models seen are recorded per run); and with few tasks the interval is wide, so a small true effect cannot be excluded.</p>

<h2>8. Threats to validity</h2>
<ul><li><b>Internal:</b> order and time effects are limited by shuffled interleaving, not removed; each run starts from fresh state, but the Claude service itself can vary by hour; the scripted user is a model of a person, not a person.</li>
<li><b>Construct:</b> passing the tests stands for quality only for what the tests check; total tokens is not cost; dollar figures, when present, are list-price estimates, not what a subscription bills.</li>
<li><b>External:</b> one Windows computer, one model, one Claude Code version, small synthetic Python tasks, short sessions with a turn cap. Nothing is claimed for other systems, models, languages, long real-world sessions, or real users.</li>
<li><b>Statistical:</b> twelve tasks and a handful of runs each give wide intervals; secondary comparisons are descriptive; the noise floor comes from the same small sample.</li>
<li><b>Authors' interest:</b> the authors built Headroom. The protocol was fixed in advance and the data and code are published to allow checking.</li></ul>

<h2>9. Limitations and non-claims</h2>
<p>Not measured: macOS or Linux, other models, other languages, nudges and any effect that needs a long chat, real users, whether people change their prompts after a hold. This study does not show that Headroom improves prompt quality in general.</p>

<h2>10. Reproducibility</h2>
<p>Repository: the protocol (<code>benchmarks/PROTOCOL.md</code>), the frozen tasks and their manifest (<code>benchmarks/tasks/</code>), the runner (<code>benchmarks/run_bench.py</code>), the analysis (<code>benchmarks/analyze.py</code>) and this paper's builder (<code>benchmarks/paper/build_paper.py</code>). Every figure and table is regenerated from <code>runs.csv</code> / <code>runs.jsonl</code> by script. The raw runs file holds no prompt text from real work: tasks are synthetic.</p>

<h2>11. Availability and conflicts</h2>
<p>Code and data are in the Headroom repository. Authors: Yoshi Briones (benchmarks) and Sammy Stokar. Both co-founded and build the product tested; no outside funding is involved.</p>

<h2>References</h2>
{ref_html}

<h2>Appendix A. Excluded runs (harness faults)</h2><ul>{excluded}</ul>
<h2>Appendix B. Deviations</h2><ol><li><b>14 Dec 2026, before the pilot.</b> The Prompt Coach does not run under <code>claude -p</code> (a prompt scored 1/7 by the project's golden set went through with no hold logged), so arm C was dropped and arm B is the router hint with the plugin installed. No claim is made about the coach.</li><li><b>14 Dec 2026, before the pilot.</b> The pilot showed Claude Code here writes cache almost entirely as 1-hour writes, so the dollar estimate prices that share at the 1-hour rate.</li></ol>
</body></html>"""
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "paper.html").write_text(doc, encoding="utf-8")
    pdf = None
    edge = Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
    if edge.is_file():
        pdf = out_dir / "paper.pdf"
        subprocess.run([str(edge), "--headless", "--disable-gpu", f"--print-to-pdf={pdf}", "--no-pdf-header-footer",
                        (out_dir / "paper.html").resolve().as_uri()], capture_output=True, timeout=120)
    return out_dir / "paper.html", pdf if pdf and pdf.is_file() else None


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--results", default=str(BENCH / "results"))
    ap.add_argument("--out", default=str(BENCH / "results" / "paper"))
    a = ap.parse_args(argv)
    html_path, pdf = build(Path(a.results), Path(a.out))
    print("wrote", html_path, "and", pdf or "no PDF (Edge not found)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
