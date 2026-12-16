"""The Python engine: same points and same verdict as the mod, on every labelled example."""

import importlib.util
import json
import re
import shutil
import subprocess
import time
from dataclasses import replace
from pathlib import Path

import pytest
from test_rubric_rules import corpus

from headroom.rubric import RULES
from headroom.rubric.rules import load
from headroom.rubric.engine import (
    named_hints,
    short_example,
    add_line,
    decide,
    end_goal_question,
    is_complex,
    known_bars,
    ordered_missing,
    score,
    score10_of,
    shown_score,
    tip_line,
    top_missing,
)

ROOT = Path(__file__).resolve().parent.parent


def _golden():
    spec = importlib.util.spec_from_file_location("gen_mod_golden", ROOT / "scripts" / "gen_mod_golden.py")
    gen = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gen)
    return gen.cases()


GOLDEN = _golden()
GRADED = [json.loads(x) for x in (ROOT / "tests" / "fixtures" / "graded_prompts.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]


SAMPLE_QUESTION = (
    "Most of the tokens in my Claude usage are cached tokens, which is Claude reading the chat again. Only a small part is Claude writing. How do I make the cached share as small as possible and the writing share as large as possible. If that is impossible or there is an upper limit, tell me what it is and why"
)


def test_explain_requests_and_question_word_prompts_keep_main_rule():
    # A short request to explain is not held (it is a small task, or a reply).
    assert decide("Explain how the cache works and why it is cheaper than new tokens.").verdict != "hold"
    # Anything left to build still counts.
    # Known gap, as on main: a prompt starting with a question word stays a question even when a
    # later sentence asks for a build. Telling "Build me ..." from "Build output goes to dist" by
    # rule held too many real questions; the labelled examples should decide it.
    assert decide("How does the login work? Build me a new login page for the shop.").verdict == "bypass"
    assert decide("The login is slow. Build me a new login page for the shop.").verdict == "hold"
    assert decide("Explain the cache and make me a dashboard of my usage for the whole team this week").verdict == "hold"
    assert decide("Can you make me a dashboard of my usage for the whole team this week, and tell me why it is slow").verdict == "hold"


# Questions stay questions: main let each of these through, and a word that only mentions building
# (a noun, a code line, a list item, a later polite question) must not turn it into a task.
STILL_QUESTIONS = [
    "Why does version 2.5 make the app crash?",
    "How does Next.js build pages?",
    "What does package.json add to the build?",
    "Why is login slow? I did not add anything new.",
    "How do I fix the login? I tried to rewrite it but it still fails.",
    "What is Make? Make is a build tool, right?",
    "Where is the Add button? Add is greyed out for me.",
    "Why does this throw?\nadd(1, 2)",
    "What does this SQL do?\nCREATE TABLE users (id int);",
    "What does this error mean?\nmake: *** [all] Error 1",
    "What does this Dockerfile line do?\nadd . /app",
    "Should we migrate to Postgres 16? Migrate scripts look scary.",
    "How does `npm run build` work? Build output goes to dist, right?",
    "Is a monorepo worth it for 3 apps?\nWe have web, mobile and api.\nBuild times are fine today.",
    "When should I use useEffect? Write-ups online disagree.",
    "Can I use Tailwind v4 with Vite 5.2? Create-vite templates seem outdated.",
    "Which is clearer?\nAdd item\nNew item",
    "What does this git log mean?\nAdd login page\nFix typo\nRefactor auth",
    "Are these the steps?\n1. Create a branch\n2. Push it\n3. Open a PR",
    "Is this the right order? First create the venv, then install deps?",
    "Is this correct? I run npm install. Then build the app with npm run build. Is that right?",
    "Is Postgres 16 out yet? Will we need to migrate our 15.4 cluster?",
    "What is Vue 3.4 like? Would you recommend it over React for a rewrite?",
    "Why is the CI red on main? Can we fix it by pinning pytest 8.1?",
    "What's the best ORM for Postgres? Could you also tell me how migrate differs from push?",
    "Is there a way to make sure the cache is warm before traffic arrives? Make sure as in guaranteed, not best effort, because our pods start cold every morning and the first users always see slow pages for several minutes.",
    "How does caching work? Build me a cache layer.",
]

# Tasks stay scored: a question inside a task, "tell me" or "explain", or a sentence starting with
# Do/Have/Could must not let a request to build or change something through unscored.
STILL_TASKS = [
    "Tell me what is going wrong with the payments. Then debug the webhook handler, update whatever is broken, run the whole test suite and deploy the result to production tonight please.",
    "Review the whole auth module, check every endpoint for missing permission checks, update the ones that are wrong and tell me which ones you changed and why.",
    "Explain how our caching layer in the backend works, including the eviction policy, the TTL settings, how invalidation happens across services, and why we chose Redis over Memcached back then",
    "Our checkout keeps timing out since the last deploy. What is causing it? Then fix it and add a regression test.",
    "The cart total is wrong for refunds. Have it create a credit note instead.",
    "Login is slow on mobile. Do a rewrite of the token refresh.",
    "Signup has no validation. Will need you to add email checks.",
    "The export job times out. Should be fixed by Friday, so make it run in a worker.",
    "The PDF export cuts off tables at page breaks. Could use a rewrite of the layout code, ideally with tests.",
    "The settings screen needs a dark mode toggle. Do not add new dependencies.",
    "The signup form has no validation and users submit empty emails all the time. Would be great to add email and password checks to it.",
    "Users get logged out after 5 minutes. Why is that happening and could you fix it?",
    "The modal won't close on Escape. Is there a quick fix? Implementing it would be great.",
    "The checkout page crashes on submit. What is wrong? Update the handler and remove the retry loop.",
    "The export is slow. Why? Rename the job, move it to a worker, and deploy it tonight.",
    "Search returns stale results since Monday. Is caching the cause? Please remove the cache and redeploy.",
    "The navbar overlaps the hero on mobile. Can it stick to the top instead? I need you to change the CSS so it does.",
    "Sales wants a CSV of last quarter's orders grouped by region. Can you generate it? Each region in its own sheet.",
    "The login is slow. Build me a new login page for the shop.",
    "Explain the cache and make me a dashboard of my usage for the whole team this week",
    "Can you make me a dashboard of my usage for the whole team this week, and tell me why it is slow",
    # An order next to the question, or a suggestion inside it.
    "My tokens are 97% cached. How do I make that smaller? Go ahead and do it.",
    "My tokens are 97% cached. How do I make that smaller? Then apply it.",
    "My tokens are 97% cached. How do I make that smaller? Then patch the code.",
    "My tokens are 97% cached. How do I make that smaller? Please hook it up for me.",
    "My tokens are 97% cached. How do I make that smaller? Please wire it up so the cache drops below 50% and the cost goes down for the team.",
    "Our tokens are 97% cached. What would it take to bring that down? Do whatever it takes and open a PR when it is done.",
    "Please. How do I set up the plugin on Windows? Walk me through it and do the steps for me where you can.",
    "Great. Why not just add tests for the parser now?",
    "Great. Why not just add tests for the parser now, covering every prompt in the benchmark file, and fix whatever fails?",
    "Thanks. Why don't you go ahead and add the export button to the history page, with CSV and JSON formats, and a date range picker as well?",
    "Next task. How about you add dark mode to the settings page with a toggle in the header, saving the choice per user and following the system setting?",
    "Ok. How about adding dark mode to the settings page, with a toggle in the header that saves the choice per user and follows the system theme by default?",
    "Great. What about writing the tests for the parser too, covering paths, questions and rejections, so the next refactor does not break anything?",
    "Configure eslint and prettier for the whole repo so every file follows the same style and the CI job fails on any lint error. How should the rules look?",
    "I need the login page wired up to the backend API so users can sign in with email and password and stay logged in. How do I start?",
    "Automate the weekly report so it runs every Monday morning, collects last week's scores and posts a summary in the team channel. When should it run?",
    "Send the weekly summary email to every founder with the top three missed points and the average score. Who is on the list?",
    "Run the migrations. Why are they failing?",
    "Debug the crash. Why does it happen?",
    "Test the parser. Why does it fail?",
    "Validate the input. What rules?",
    "Log every decision to a file. What format?",
    "Handle the empty-state when there are no prompts. What should it show?",
    "Automate the weekly report. When should it run?",
    "Send the weekly summary email to the team. Who is on the list?",
    # A question word that starts an instruction, or an order after a comma.
    "The PR is approved. When the checks pass, merge it and delete the branch.",
    "The sidebar works on desktop. When the screen is under 600px, collapse it into a hamburger menu and add a slide-in animation.",
    "The API is stable now. Where we call the old endpoint, switch to the v2 endpoint and add retry logic.",
    "The settings page is done. When a user saves, show a toast and log the event to analytics.",
    "The README has typos. Where it says colour, replace it with color.",
    "The tests are failing on CI. What is causing it, fix it and push.",
    "The API returns 500 on every POST. What is the cause and fix it.",
    "The parser is slow on big files. Which part is slowest, optimise it.",
    "The dashboard loads slowly. Which query is the bottleneck, rewrite it to use an index.",
    "It crashes on empty input. How do I guard against that, and add a test for it?",
    "The checkout page crashes on submit. Why does it crash, and please fix it.",
    "Our homepage feels slow. How to fix: lazy load the images, add a CDN and compress the bundle.",
    "This is slow. How to make it faster: cache the results in redis.",
    "The app crashes on launch. What I need is a fix and a test that covers it.",
    "The PR is approved. When the checks pass, merge it and delete the branch",
    "Our app is new. What is wrong and then deploy it.",
    "The page is slow. Why is that and how do we fix it, then deploy it.",
    "The settings page needs a dark mode toggle in the header that saves per user and follows the system theme by default. How do we start?",
]


# Known gap (main's rule is kept). A plain question after background sentences is
# scored, because main's placeholder rule only bypasses a prompt that starts with a question
# word. Word-list rules for these let real tasks through unscored, so
# the closest-labelled-example match should decide them. strict: when it does, these
# start passing and the marker must go.
KNOWN_GAPS = [
    SAMPLE_QUESTION,
    "Thanks! How do I make the cache smaller?",
    "Our checkout keeps timing out since last week. What is causing it?",
    "My tokens are 97% cached. \u001cHow do I make that smaller?",
    "\ufeffMy tokens are 97% cached. How do I make that smaller?\ufeff",
    "My tokens are 97% cached. How do I make that smaller",
    "The cache is cold every morning. How do I warm it, tell me the options?",
    "It crashes on empty input. Why does that happen?!",
    "Our pods start cold. When does the cache warm up?",
    "The app was fine yesterday. What is wrong with it now.",
]


@pytest.mark.xfail(strict=True, reason="known gap: needs the labelled-example match")
@pytest.mark.parametrize("prompt", KNOWN_GAPS)
def test_known_gap_a_question_after_background_is_not_yet_bypassed(prompt):
    assert (decide(prompt).verdict, decide(prompt).role) == ("bypass", "quick_ask")


# Known gap: a message that sets up how a chat is to be used is not a task, but it
# is 25+ words with nothing named, so it scores 0 of 7 and is held. It is labelled pass. A
# length or verb rule would let real tasks ("Analyze ...", "Teach me ...") through unscored, so
# the labelled-example match should decide it. strict: remove the marker when it passes.
SETUP_MESSAGES = [
    # Made up (privacy gap 7): keeps the shape of a reported message, not its words.
    "I'd like this to be a chat where I paste in prompts that may or may not get held, "
    "and you read each one and store them for me, tidying them up as you go along",
]


@pytest.mark.xfail(strict=True, reason="known gap: needs the labelled-example match")
@pytest.mark.parametrize("prompt", SETUP_MESSAGES)
def test_known_gap_a_chat_setup_message_is_not_yet_passed(prompt):
    assert decide(prompt).verdict != "hold"


# Known gap: "merge pr" is an approval,
# so it is labelled bypass even when Claude's message only states that the PR is ready. Rules v3
# score it as a small task (pass, 1 of 7). strict: remove the marker when the closest-example match
# bypasses it.
@pytest.mark.xfail(strict=True, reason="known gap: needs the labelled-example match")
def test_known_gap_merge_pr_after_a_statement_is_not_yet_bypassed():
    assert decide("merge pr", "PR #14 has 2 approvals and all checks pass.").verdict == "bypass"


@pytest.mark.parametrize("prompt", STILL_QUESTIONS)
def test_a_question_that_only_mentions_building_is_not_held(prompt):
    assert (decide(prompt).verdict, decide(prompt).role) == ("bypass", "quick_ask")


@pytest.mark.parametrize("prompt", STILL_TASKS)
def test_a_task_with_a_question_in_it_is_still_scored(prompt):
    assert decide(prompt).role == "task"


def test_an_instruction_before_a_question_is_scored_but_not_held():
    # "Make sure ..." asks for something, so it is not a quick question; it is short, so never held.
    assert decide("Make sure it is cached. Make sure it's fast. How do I check that?").verdict == "pass"


def test_there_are_at_least_55_labelled_examples():
    assert len(GOLDEN) >= 55


@pytest.mark.parametrize("case", GOLDEN, ids=[c["id"] for c in GOLDEN])
def test_labelled_example(case):
    """The same checks as the mod's gate.test.ts: '!!' at the end skips the hold."""
    prompt = case["prompt"]
    is_skip = re.search(r"!!\s*$", prompt) is not None
    decision = decide(re.sub(r"\s*!!\s*$", "", prompt), case["claudeLast"])
    assert ("pass" if is_skip else decision.verdict) == case["verdict"]
    if case["met"] is not None:
        result = score(prompt)
        assert [p for p in RULES.points if result.points[p].met] == case["met"]


def test_everyday_examples():
    held = decide("Let's make a web page.")
    assert held.verdict == "hold"
    # Scoring v5: Goal is met (so the verdict is as before), but a bare request has no bar.
    assert held.score.met == 1 and held.score.score10 == 0.0
    assert decide("yes").verdict == "bypass"
    assert decide("fix it", "I found a typo. Want me to fix it?").verdict == "bypass"
    assert decide("rename getUser to fetchUser in src/api/user.ts").verdict == "pass"
    assert decide("fix the crash in src/upload/handler.py").verdict == "hold"
    assert decide("   ").role == "empty"


def test_rejections_after_claude_spoke():
    asked = "Shall I use the blue theme?"
    assert decide("no", asked).verdict == "bypass"  # a plain answer
    assert decide("no, not like that", asked).role == "vague_rejection"
    assert decide("that's wrong", "Done, I changed the header.").verdict == "hold"
    long_no = "that's wrong, the header should stay blue and the logo goes on the left side"
    assert decide(long_no, "Done, I changed the header.").role == "reply"


def test_scores_are_out_of_ten_with_one_decimal():
    assert [score("x").score10] == [0.0]
    full = (
        "Add a dark mode toggle to src/settings/page.tsx since users currently read at night. "
        "Done when the tests pass. Make it look like the Stripe page. "
        "Do not touch the theme file. First outline the steps, then build it."
    )
    result = score(full)
    assert result.met == 7 and result.covered == 7
    # Scoring v5: every point covered is 8.4 at least; each further detail adds a little.
    assert 8.4 <= result.score10 <= 10.0
    assert result.score10 == score10_of({p: result.points[p].bars for p in RULES.points})
    assert result.missing == []


def test_complex_means_long_or_build_or_two_files():
    assert is_complex("build a login page")
    assert is_complex("look at a.py and b.py")
    assert is_complex(" ".join(["word"] * 25))
    assert not is_complex("rename x to y")
    assert not is_complex("make sure the tests are green")  # a check, not a build


def test_tip_and_end_goal_lines():
    result = score("Let's make a web page for the bakery")
    assert result.missing[:2] == ["where", "done"]
    # The hints name the web page once, then say "it".
    assert add_line(result) == (
        "where (which file or page holds the web page) and finished product (what does done look like for it)"
    )
    assert tip_line(result).startswith("1.2/10. Tip: add ")
    assert end_goal_question(result) == RULES.end_goal["done"]
    # A bare request asks for its goal first (scoring v5).
    assert score("Let's make a web page.").missing[:2] == ["goal", "where"]


def test_usual_missing_points_come_first_and_none_means_today():
    """The snapshot's weakest points (the user's usual misses) are named first; display only."""
    result = score("Let's make a web page for the bakery")
    before = list(result.missing)
    for usual in (None, []):
        assert ordered_missing(result, usual) == result.missing
        assert top_missing(result, usual) == ["where", "done"]
        assert add_line(result, usual=usual) == add_line(result)
        assert tip_line(result, usual=usual) == tip_line(result)
        assert end_goal_question(result, usual=usual) == RULES.end_goal["done"]

    usual = ["example", "context"]
    assert ordered_missing(result, usual) == ["example", "context", "where", "done", "constraints", "plan"]
    assert top_missing(result, usual) == ["example", "context"]
    assert add_line(result, usual=usual).startswith(f"{RULES.labels['example'].lower()} (")
    assert tip_line(result, usual=usual) == f"1.2/10. Tip: add {add_line(result, usual=usual)}."
    assert end_goal_question(result, usual=usual) == RULES.end_goal["example"]
    # Points already met, unknown or repeated are skipped.
    assert top_missing(result, ["goal", "speed", "plan", "plan"]) == ["plan", "where"]
    assert end_goal_question(result, usual=["goal"]) == RULES.end_goal["done"]
    # The score never changes.
    assert result.missing == before


def test_curly_apostrophes_count_like_straight_ones():
    """macOS and Windows autocorrect type \u2019 for '; it must count the same."""
    assert score("don\u2019t add deps").points["constraints"].evidence == "don't"
    assert decide("that\u2019s wrong", "Done.").role == "vague_rejection"


def test_unicode_spaces_and_line_breaks_score_like_plain_ones():
    """Pasted text brings no-break spaces and other line breaks."""
    assert score("fix\u00a0the\u00a0settings\u00a0page").points == score("fix the settings page").points
    assert score("1. read the file\r\n2. list the changes").points["plan"].met
    assert (
        score("1. read the file\u20282. list the changes").points
        == score("1. read the file\n2. list the changes").points
    )


def test_every_match_is_kept_and_the_first_is_the_evidence():
    s = score("don't add deps, only use pytest, never touch shop.db")
    assert s.points["constraints"].matches == ("don't", "only", "use pytest", "never")
    assert s.points["constraints"].evidence == "don't"
    t = "build it: don't, only, never, must, without, at most 3 " * 10
    assert score(t).points["constraints"].matches == ("don't", "only", "never", "must", "without")
    assert score("fix the crash in src/app.py and src/gone.py").points["where"].matches == ("src/app.py", "src/gone.py")


LONG_LOGS = [
    "first " * 5000,
    "first read it, then add it. " + "first " * 5000,
    "a. " * 8000,
    "the " * 6000 + "page",
    "add " + "should " * 4000,
    "/" * 9000,
    "x" * 30000,
    "add it. " * 2500 + "make it better",  # many request verbs and many sentences
    # Many vague forms, each holding a match (the labelled examples).
    "Keep it simple. " * 1500,
    "make it like x. " * 1500,
    "Don't make mistakes. " * 1200,
]


@pytest.mark.parametrize("text", LONG_LOGS, ids=[t[:12] for t in LONG_LOGS])
def test_scoring_stays_fast_on_a_long_pasted_log(text):
    """A pasted log of 20,000+ characters stays well inside the mod's 250 ms Enter limit."""
    # 0.2 s, not 0.1: with rules version 6's extra patterns the biggest logs take 66 to 105 ms on a Windows
    # laptop, so 0.1 failed there. Still under the mod's 0.25 s limit, and still catches a
    # pattern that backtracks badly (those take seconds). The best of three runs, because a busy machine
    # (the whole suite running) only ever makes a run slower: one run measured 220 ms, the same log alone 90 ms.
    best = float("inf")
    for _ in range(3):
        start = time.perf_counter()
        decide(text)
        best = min(best, time.perf_counter() - start)
    assert best < 0.2


def test_where_checks_the_file_exists(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "app.py").write_text("", encoding="utf-8")
    there = score("fix the bug in src/app.py", project=tmp_path)
    gone = score("fix the bug in src/old.py", project=tmp_path)
    assert there.points["where"].found is True
    assert gone.points["where"].found is False
    # The check adds a note, never changes the score (docs/rubric.md).
    assert there.met == gone.met
    assert there.evidence_line("where") == "Where: found `src/app.py`"
    assert "not found" in gone.evidence_line("where")
    assert score("fix the bug in src/app.py").points["where"].found is None
    # Letter case doesn't matter, on any computer (macOS and Windows already ignore it).
    assert score("fix the bug in SRC/App.py", project=tmp_path).points["where"].found is True
    assert score("fix the bug in SRC/Nope.py", project=tmp_path).points["where"].found is False


# The mod's own code, run on the same prompts, must agree with Python exactly.
BUN_RUNNER = """
import { addLine, decide, endGoalQuestion, orderMissing, tipLine, topMissing } from './mod/hooks/gate.ts'
import { score, score10Of, POINTS } from './mod/hooks/rubric.ts'
import { knownBarsFor, shownScore } from './mod/hooks/memory.ts'
import { parseSnapshot } from './mod/hooks/snapshot.ts'
const input = JSON.parse(await Bun.stdin.text())
// Four kinds of run: decisions (a list of [text, Claude's last]), lines for a weakest
// list ({ lines: [[text, usual]] }), snapshot files ({ snapshots: [text] }) and the score
// shown with what memory knows ({ shown: [[text, known]] }, or { formula: [bars] }).
const lines = ([text, usual]) => {
  const s = score(text)
  const u = usual ?? undefined
  return {
    order: orderMissing(s, u), top: topMissing(s, u), add: addLine(s, u),
    tip: tipLine(s, u), endGoal: endGoalQuestion(s, u),
  }
}
const decision = ([text, last]) => {
  const d = decide(text, last ?? undefined)
  const s = score(text)
  return {
    verdict: d.verdict, role: d.role, reason: d.reason,
    met: s.met, score10: s.score10, missing: s.missing,
    evidence: POINTS.map(p => s.points[p].evidence ?? ''),
    matches: POINTS.map(p => s.points[p].matches),
    bars: POINTS.map(p => s.points[p].bars), covered: s.covered, barsTotal: s.bars,
  }
}
const shown = ([text, known]) => {
  const s = score(text)
  const k = knownBarsFor(s, known)
  return { known: POINTS.map(p => k[p]), shown: shownScore(s, known) }
}
const out = input.lines !== undefined
  ? input.lines.map(lines)
  : input.snapshots !== undefined
    ? input.snapshots.map(text => parseSnapshot(text))
    : input.shown !== undefined
      ? input.shown.map(shown)
      : input.formula !== undefined
        ? input.formula.map(bars => score10Of(bars))
        : input.map(decision)
process.stdout.write(JSON.stringify(out))
"""

_LAST = [None, "", "Done, I updated the file.", "Want me to keep going?"]

# Text as autocorrect, pasting or Windows sends it: both engines normalize it first, so they must
# agree. Engine-level only: the node pattern test runs raw patterns on raw text, where the engines
# rightly differ before normalize.
ODD_TEXT_CASES = [
    "don\u2019t add deps",
    "that\u2019s wrong",
    "\u201cfix it\u201d, it crashes",
    "fix\u00a0the\u00a0settings\u00a0page",
    "1. read the file\r\n2. list the changes",
    "1. read the file\r2. list the changes",
    "1. read the file\u20282. list the changes",
    "1. read the file\u20292. list the changes",
    "\ufeffbuild a settings page\ufeff",
    "\x1cbuild a settings page\x1f",
    "\x85build\u3000a\u2003settings\u202fpage\u205f",
    "build\u1680a settings\u200apage. Do not touch shop.db\u2028then add tests",
    "no\u00a0not like that",
    # Characters outside the BMP (emoji): JavaScript counts each as 2 units in a limit like {0,60},
    # so Python must too.
    "I've been building " + "\U0001f600" * 31 + " sites for 5 years. Build a page in src/a.ts",
    "I've been building " + "\U0001f600" * 29 + " for 5 years. Build a page in src/a.ts",
    "I've been building " + "\U0001f600" * 40 + " for years. Build a page in src/a.ts",
    'Build a page like "\U0001f600" in src/a.ts, e.g. "x\U0001f600"',
    'Build a page in src/a.ts. Example: like "' + "\U0001f600" * 61 + '"',
    'Build a page in src/a.ts. Example: like "' + "\U0001f600" * 60 + '"',
    'Build a page in src/a.ts. Example: like "' + "\U0001f600" * 119 + '"',
    'Build a page in src/a.ts. Example: like "\U0001f600" and `\U0001f600`',
    'Build a page in src/a.ts, like the Stripe page: "' + "a" * 100 + "\U0001f600" * 15 + '"',
    "fix the \U0001d400\U0001d401 tests\U0001f680 so they pass in under 20\U0001f600 ms \U0001f600\U0001f600",
]


@pytest.mark.skipif(shutil.which("bun") is None, reason="needs bun to run the mod's TypeScript")
def test_python_and_the_mod_agree_on_every_prompt(tmp_path):
    texts = corpus() + [c["prompt"] for c in GOLDEN] + [c["prompt"] for c in GRADED] + ODD_TEXT_CASES
    cases = [[t, last] for t in texts for last in _LAST]
    mod = _run_mod(tmp_path, cases)
    for (text, last), js in zip(cases, mod, strict=True):
        d, s = decide(text, last), score(text)
        py = {
            "verdict": d.verdict, "role": d.role, "reason": d.reason,
            "met": s.met, "score10": s.score10, "missing": s.missing,
            "evidence": [s.points[p].evidence for p in RULES.points],
            "matches": [list(s.points[p].matches) for p in RULES.points],
            "bars": [s.points[p].bars for p in RULES.points], "covered": s.covered, "barsTotal": s.bars,
        }
        assert py == js, f"differs on {text!r} after {last!r}"


def _run_mod(tmp_path, payload):
    runner = tmp_path / "run.ts"
    runner.write_text(BUN_RUNNER.replace("./mod/", f"{ROOT.as_posix()}/mod/"), encoding="utf-8")
    result = subprocess.run(
        [shutil.which("bun"), str(runner)], input=json.dumps(payload), capture_output=True, text=True, encoding="utf-8",
        check=True,
    )
    return json.loads(result.stdout)


# What memory may know (bars per point): nothing, one point, the carried three, too much, a stray name.
_KNOWN = [{}, {"where": 2}, {"where": 1, "context": 3, "constraints": 2}, {p: 5 for p in RULES.points},
          {"goal": 9, "plan": -1, "speed": 4}]


@pytest.mark.skipif(shutil.which("bun") is None, reason="needs bun to run the mod's TypeScript")
def test_python_and_the_mod_show_the_same_score_with_what_memory_knows(tmp_path):
    texts = corpus() + [c["prompt"] for c in GOLDEN] + [c["prompt"] for c in GRADED]
    cases = [[t, k] for t in texts for k in _KNOWN]
    mod = _run_mod(tmp_path, {"shown": cases})
    for (text, known), js in zip(cases, mod, strict=True):
        s = score(text)
        k = known_bars(s, known)
        assert {"known": [k[p] for p in RULES.points], "shown": shown_score(s, known)} == js, f"{text!r} with {known!r}"
    every = [{p: b for p, b in zip(RULES.points, (a, b, c, a, b, c, a), strict=True)}
             for a in range(6) for b in range(6) for c in range(6)]
    assert _run_mod(tmp_path, {"formula": every}) == [score10_of(bars) for bars in every]


# Weakest lists a snapshot may carry: none, empty, typical, all 7 reversed, repeats, a stray name.
_USUAL = [None, [], ["example", "context"], ["plan"], ["goal", "where"], list(reversed(RULES.points)),
          ["done", "done", "constraints"], ["speed", "plan"]]


@pytest.mark.skipif(shutil.which("bun") is None, reason="needs bun to run the mod's TypeScript")
def test_python_and_the_mod_name_the_same_points_for_a_weakest_list(tmp_path):
    texts = corpus() + [c["prompt"] for c in GOLDEN]
    cases = [[t, u] for t in texts for u in _USUAL]
    mod = _run_mod(tmp_path, {"lines": cases})
    for (text, usual), js in zip(cases, mod, strict=True):
        s = score(text)
        py = {
            "order": ordered_missing(s, usual), "top": top_missing(s, usual), "add": add_line(s, usual=usual),
            "tip": tip_line(s, usual=usual), "endGoal": end_goal_question(s, usual=usual),
        }
        assert py == js, f"differs on {text!r} with {usual!r}"


@pytest.mark.skipif(shutil.which("bun") is None, reason="needs bun to run the mod's TypeScript")
def test_the_mod_reads_the_snapshot_python_writes(tmp_path):
    from test_profile import ALL_BUT, NOW, _add

    from headroom import store
    from headroom.memory import MIN_TASKS, build_profile, snapshot

    def written(n):
        conn = store.connect(tmp_path / f"{n}.db")
        for i in range(n):
            _add(conn, i, 0, ALL_BUT["context"] if i % 2 else ALL_BUT["plan"])
        data = snapshot.build_snapshot(build_profile(conn, NOW), RULES.version)
        conn.close()
        path = tmp_path / f"{n}" / snapshot.FILE_NAME
        snapshot.write_snapshot(path, data)
        return data, path.read_text(encoding="utf-8")

    enough, enough_text = written(MIN_TASKS)
    few, few_text = written(MIN_TASKS - 1)
    assert enough["weakest"] == ["context", "plan"] and enough["enough_data"]
    assert few["enough_data"] is False
    parsed = _run_mod(tmp_path, {"snapshots": [enough_text, few_text, enough_text[:40]]})
    # No projects written here, so the mod reads an empty list.
    assert parsed == [{"weakest": enough["weakest"], "projects": []}, None, None]


# The thing a prompt asks to work on: named once in the add line, then "it".
SUBJECTS = [json.loads(line) for line in (ROOT / "tests" / "fixtures" / "prompt_subjects.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]


@pytest.mark.parametrize("case", SUBJECTS, ids=[c["prompt"][:40] for c in SUBJECTS])
def test_the_subject_is_the_thing_the_prompt_asks_to_work_on(case):
    assert score(case["prompt"]).subject == case["subject"]


def test_the_add_line_names_the_subject_once_and_the_question_stays_plain():
    result = score("build a dashboard that tracks monthly expenses for my small team")
    assert add_line(result) == (
        "where (which file or page holds the dashboard) and finished product (what does done look like for it)"
    )
    assert end_goal_question(result) == RULES.end_goal["done"]
    assert named_hints(["goal", "where", "done"], result) == [
        RULES.hints["goal"], "which file or page holds the dashboard?", "what does done look like for it?",
    ]
    # An expert's short tip names no hints at all.
    assert add_line(result, level=4) == "where and finished product"


def test_no_subject_keeps_the_plain_hints_and_the_subject_never_changes_the_score():
    vague = score("build something cool for the site and make it nice to use")
    assert vague.subject == ""
    assert named_hints(["where", "done"], vague) == [RULES.hints["where"], RULES.hints["done"]]
    named = score("build a dashboard that tracks monthly expenses for my small team")
    plain = replace(named, subject="")
    assert (named.met, named.score10, named.missing) == (plain.met, plain.score10, plain.missing)


def test_a_named_hint_must_hold_one_thing():
    raw = json.loads((ROOT / "src" / "headroom" / "rubric" / "rules.json").read_text(encoding="utf-8"))
    raw["hints_about"]["where"] = "which file?"
    with pytest.raises(ValueError, match="hints_about"):
        load(json.dumps(raw))


def test_a_profile_row_example_is_short_plain_and_one_of_the_good_ones():
    for p in RULES.points:
        text = short_example(p)
        assert len(text) <= 90 and "`" not in text
        assert text in [g.replace("`", "") for g in RULES.examples[p]["good"]]
    # The first GOOD example when it is short enough: Where's names a folder.
    assert short_example("where") == "Make changes exclusively within src/components/dashboard."
