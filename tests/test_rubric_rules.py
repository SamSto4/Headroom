"""The shared rule file: complete, and read the same way by Python and by the mod (JavaScript)."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from headroom.rubric import RULES, load
from headroom.rubric.engine import decide, score
from headroom.rubric.rules import compile_js

ROOT = Path(__file__).resolve().parent.parent
RULES_FILE = ROOT / "src" / "headroom" / "rubric" / "rules.json"


def _jsonl(path):
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


# Asking for a plan in other words than "first ... then" (the sandbox's "first show me a
# short plan" scored no Plan, so the /grill-me nudge said "no plan" to a prompt that asked for one).
PLAN_ASKS = [
    "first show me a short plan; done when the toggle switches themes",
    "Show me a plan.",
    "give me a quick plan before you start",
    "walk me through the steps, then wait",
    "give me your approach first",
    "Show me the plan (keep it short), then wait.",
    "Give me a 3-step plan for the auth migration and hold off on edits",
    "Can you show me the plan first?",
    "Show me the steps you'll take to rename the Customer model, including migrations",
    "Show  me   the\nplan, then build it.",
    "show me your plans and wait for my OK",
    "show me a rough outline",
    "show me the diff before applying it",
    "give me a step-by-step plan for the migration",
    "show me a high-level plan, then build it",
    # Rules v4: section labels, bullets, steps and plans across sentences.
    "Plan:\n- read the code\n- add the page",
    "build the page\r\nPlan:\r\n- a\r\n- b",
    "build a settings page. Plan:\n- read\n- add",
    "Step 1: read the code. Step 2: add the page.",
    "First, read the code. Then add the page.",
    "Let's plan this out before implementing.",
    "Write a plan, don't code yet.",
    "Outline the approach first.",
    "Break it into steps.",
    "Check with me after each step.",
    "Steps:\n1) read\n2) add",
    "Draft a step-by-step plan.",
]
# "plan" as a thing to build or a word in a name, not a plan step.
NOT_PLAN_ASKS = [
    "show me the plan page in the account settings",
    "give me the plan details for user 42",
    "add a pricing plan picker to src/billing.tsx",
    "show me plans and pricing in the footer",
    "build a meal plan app",
    "give me a plan id column",
    "show me the steps component in storybook",
    "give me the steps counter on the dashboard",
    # An app is the subject: it should show the person something, not Claude plan the work.
    "The pricing page should show me the plans for each tier",
    "Build an endpoint that can give me the plan for a given user id",
    "The navigation feature will walk me through the steps to the destination",
    # The plan or steps as a thing: another word follows that is not a linking word.
    "Add a settings screen to show me the plan limits for each workspace",
    "Make the onboarding wizard show me the steps remaining as a progress bar",
    "Create a GitHub Action that posts a PR comment to show me the diff size",
    # Rules v4: a bug story, a wizard, and a plan declined.
    "First the page loads, then it goes blank.",
    "Add a step by step onboarding wizard.",
    "Don't plan, just do it.",
    "No plan needed.",
    # Rules v4: a declined plan in the new phrasings.
    "build a settings page with an email field. Don't write a plan.",
    "build a settings page with an email field. Don't plan it out.",
    "build a settings page with an email field. Please don't break it into steps.",
    "build a settings page with an email field. Don't use plan mode.",
    "build a settings page with an email field. No plan mode.",
    "build a settings page with an email field. Don't check with me after each step.",
    "build a settings page with an email field. There's no need to outline the approach.",
]

# Goal in everyday words (rules v4): a request without a build verb.
GOAL_ASKS = [
    "I need a settings page with email and password fields.",
    "Users should be able to reset their password.",
    "I want a dark mode switch.",
    "Let users upload an avatar.",
    "Hook up the form to the API.",
    "Support two-factor auth.",
    "Wire the save button to the endpoint.",
    "Persist the filters in the URL.",
    "Swap the date picker for the native one.",
    "Enable CSV export on the orders table.",
]
# A description is not a request. The first two are measured false hits.
NOT_GOAL_ASKS = [
    "The update button is grey.",
    "The test suite is slow.",
    "Users are complaining.",
    "I want to understand why.",
]

# Finished product and Context in everyday words (rules v4).
DONE_ASKS = [
    "It should redirect to the dashboard after login.",
    "Expected result: a green banner.",
    "Definition of done: the form saves.",
    "build a settings page. Done: the form saves.",
    "Success: no 500s in the log.",
    "Test it by logging in with a wrong password.",
    "Confirm it works by running the app.",
    "I'll know it works when the badge turns green.",
    "Success means no 500s in the log.",
    "Add a test for the empty state.",
    "It should have email and password fields.",  # a spec, unlike "I should have said"
]
NOT_DONE_ASKS = [
    "Use a 12px font.",
    "It should be in the header.",
    "No tests needed.",
    # Rules v4: declined tests, questions, regrets and bug reports.
    "Don't add tests.",
    "No need to add a test.",
    "should I use redux?",
    "what should it do?",
    "I should have said that.",
    "you should probably know this.",
    "it should work but it doesn't.",
    "the button should probably be blue.",
]
CONTEXT_ASKS = [
    "This is step 6 of our roadmap; step 5 (auth) is done.",
    "Step 5 of our roadmap is done.",
    "Background: we moved from Firebase to Supabase.",
    "For context, it's a school project.",
    "I'm using Next.js 14.",
    "It started happening last week.",
    "Works on Chrome but not on Safari.",
    "Users have been complaining about it.",
    "So far the API is finished.",
    "I tried clearing the cache.",
    "TypeError: cannot read properties of undefined.",
]
NOT_CONTEXT_ASKS = [
    "It needs to be blue.",
    "Do it right now.",
]

# Example, Constraints and Where in everyday words (rules v4).
EXAMPLE_ASKS = [
    "See the profile page for reference.",
    "Follow the pattern in the billing page.",
    "Copy the style of the Card component.",
    "Do it the way the orders page does it.",
    "Same as the invoices table.",
    "Same layout as the invoices table.",
    "Mirror the signup form.",
    "Reference: the Stripe checkout.",
]
NOT_EXAMPLE_ASKS = [
    "I like the current design.",
    "It looks like the login is broken.",
    "Skip the example.",
    # Rules v4: a declined reference.
    "Don't mirror the old one.",
    "Don't follow the pattern in billing.",
    "Not the same as the invoices table.",
    "No screenshot needed.",
]
CONSTRAINT_ASKS = [
    "Avoid touching the database schema.",
    "No external libraries.",
    "No breaking changes.",
    "Stick to the existing component library.",
    "Leave the auth flow alone.",
    "Use TypeScript.",
    "Use React Hook Form for the form.",
    "Constraints: no new tables.",
]
NOT_CONSTRAINT_ASKS = [
    "It only happens on Safari.",
    "I don't know why it breaks.",
    "It must be a caching bug.",
]
# Each is scored after "add a toggle ".
WHERE_ASKS = [
    "in the frontend",
    "on the /settings route",
    "under app/settings",
    "in my login controller",
    "in the api package",
    "in the components directory",
    "Where: the billing service",
    "Location: the billing service",
]
# "Use Node.js for it." stays a known Where false hit (docs/rubric.md): the path rule is unchanged.
NOT_WHERE_ASKS = [
    "Something in the file is broken.",
]
# Scoring v5 (rules.json "bars"): text where the bar patterns fire, or nearly do, so both engines are
# compared on them: bare requests, trigger words with and without a real object, and details.
BARS_ASKS = [
    "I want to build a Website",
    "Let's make a web page.",
    "build an app",
    "Please create a new website!",
    "Can you build me a simple app?",
    "so I wanna make a cool little game",
    "make a web page for the bakery",
    "build a settings page with good performance",
    "build a settings page; don't add deps, performance matters",
    "build a quiz page. Audience: 8th graders who are new to algebra",
    "build a quiz page. The budget is $50 a month for hosting",
    "build a quiz page. Expected output: a single HTML file",
    "build a quiz page and deploy it to Netlify",
    "build a quiz page; I have 12 questions written already",
    "build a quiz page for my audience",
    "build a quiz page with a nice format",
    "we moved from Firebase to Supabase, then hosted the site on GitHub Pages",
    "publish it on the App Store and push the build to TestFlight",
    "Model it on Vercel's account page.",
    "Users must be able to export their data as CSV.",
    "I've built web projects for 5 years; we have been using React for several years",
    "Template: the orders page. Inspiration is linear.app",
    "Scope: the API only. Deadline: Friday. Token limit of 2000",
    "Approach: small steps.\n1. read the code\n2) add the page\nafter that, finally, run the tests",
    "Add a toggle. Do not touch the theme file, only use CSS, no new dependencies, keep it under 50 lines.",
    'Make the title say "Welcome back" like `<h1>` on https://example.com/home)',
    "to create 3d images, to generate a PDF report, to render 2 charts as png and json",
]


def corpus() -> list[str]:
    """Every labelled prompt and Claude message, plus the hard cases from docs/rubric.md."""
    texts = []
    for row in _jsonl(ROOT / "tests" / "fixtures" / "golden_prompts.jsonl"):
        texts += [row["prompt"], row.get("claude_last") or ""]
    for row in _jsonl(ROOT / "benchmarks" / "prompt_quality.jsonl"):
        texts += [row["prompt"], (row.get("context") or {}).get("claude_last") or ""]
    texts += [row["prompt"] for row in _jsonl(ROOT / "tests" / "fixtures" / "graded_prompts.jsonl")]
    texts += [row["text"] for row in _jsonl(ROOT / "tests" / "fixtures" / "rubric_examples.jsonl")]
    texts += [
        "I'd like a dark mode, would like it soon, feels like magic, like the Stripe page",
        "add the first name field, first time here; first draft the outline then build it",
        "fix tests/test_auth.py so the tests pass",
        "keep going",
        "no, not like that",
        "nope.",
        "Can you build the café menu page? Is it ready?",
        "naïve résumé parser in src/über/app.ts and README.md",
        "1. read the file\n2. list the changes\n3. wait for my OK",
        "First, outline.\nThen code it.",
        "should return 429 within 200ms, done when tests pass",
        "make sure the build is green, then make the button blue",
        "do not touch shop.db; no new dependencies; under 150 words",
    ]
    texts += PLAN_ASKS + NOT_PLAN_ASKS
    texts += GOAL_ASKS + NOT_GOAL_ASKS
    texts += DONE_ASKS + NOT_DONE_ASKS + CONTEXT_ASKS + NOT_CONTEXT_ASKS
    texts += EXAMPLE_ASKS + NOT_EXAMPLE_ASKS + CONSTRAINT_ASKS + NOT_CONSTRAINT_ASKS + NOT_WHERE_ASKS
    texts += BARS_ASKS + [f"build a settings page. {t}" for t in BARS_ASKS]
    texts += [f"add a toggle {text}" for text in WHERE_ASKS] + [f"build a settings page. {t}" for t in EXAMPLE_ASKS]
    # The path rule's hard cases (tests/test_path_rule.py), so both engines are compared on them.
    from test_path_rule import NOT_PATHS, REAL_PATHS

    texts += NOT_PATHS + [text for text, _ in REAL_PATHS]
    texts += [
        "add files/directories, and/or input/output, yes/no, pros/cons and read/write to the list",
        "fix the client/server and frontend/backend split for his/her profile e.g. in src/app.ts",
        "Update the README.md.Then run ./scripts and check ~/notes/todo.md, docs/specs/ and lib/utils.",
    ]
    # The phrase bank, alone and as scripts/measure_rubric.py adds it to a task, so both engines
    # are compared on every phrasing the rules are measured on.
    bank = [row["text"] for row in _jsonl(ROOT / "tests" / "fixtures" / "rubric_phrases.jsonl")]
    texts += bank + [f"build a settings page. {text}" for text in bank]
    return [t for t in texts if t]


def test_the_file_names_every_point_once():
    assert RULES.points == ("goal", "where", "context", "done", "example", "constraints", "plan")
    assert RULES.limits == {
        "complex_words": 25,
        "short_rejection_words": 8,
        "hold_below": 3,
        "quiet_from": 5,
    }
    assert len(RULES.vague_goal) == 5


def test_every_pattern_says_why_it_exists():
    for name, pattern in RULES.raw["patterns"].items():
        assert pattern["why"].strip(), name


def test_a_broken_rule_file_is_refused():
    raw = json.loads(RULES_FILE.read_text(encoding="utf-8"))
    del raw["hints"]["plan"]
    with pytest.raises(ValueError):
        load(json.dumps(raw))
    with pytest.raises(ValueError):
        compile_js("abc", "u")


def test_known_false_positives_from_the_rubric_doc():
    p = RULES.patterns
    assert not p["example"].search("I'd like a dark mode and would like it soon")
    assert p["example"].search("make it look like the Stripe page")
    assert not p["plan"].search("add the first name field, then save")
    assert p["plan"].search("first outline the steps, then build it")
    assert not p["constraints"].search("keep going")
    assert p["path"].search("fix tests/test_auth.py")


def test_a_plan_asked_for_in_other_words_counts_and_a_plan_page_does_not():
    p = RULES.patterns["plan"]
    assert [s for s in PLAN_ASKS if not p.search(s)] == []
    assert [s for s in NOT_PLAN_ASKS if p.search(s)] == []


@pytest.mark.parametrize("text", GOAL_ASKS)
def test_a_request_in_everyday_words_meets_goal(text):
    assert score(text).points["goal"].met


@pytest.mark.parametrize("text", NOT_GOAL_ASKS)
def test_a_description_is_not_a_goal(text):
    assert not score(text).points["goal"].met


def test_a_vague_phrase_cancels_goal_only_without_a_specific_request():
    s = score("add dark mode to the settings page. Make it work")
    assert s.points["goal"].met and s.points["goal"].evidence == "add"
    assert not score("make the app better").points["goal"].met
    assert not score("update it").points["goal"].met
    assert score("fix it, it crashes").points["goal"].met  # anchored by a symptom, as before
    assert not score("make sure it works").points["goal"].met
    assert not score("I want to work on the project today and make some improvements").points["goal"].met


@pytest.mark.parametrize(
    "text",
    [
        "I want that one.",
        "need it by friday",
        "ok I want the blue one",
        # Rules v4: a need or want that is not a request for the project.
        "I need a minute",
        "need a sec",
        "you need a break",
        "want a hand?",
        "I want a coffee",
        "I need some sleep",
        "thanks, I need a moment",
        "I don't want a modal",
    ],
)
def test_short_replies_stay_bypassed(text):
    assert decide(text, "Done.").verdict == "bypass"


@pytest.mark.parametrize("text", DONE_ASKS)
def test_a_finished_product_in_everyday_words_counts(text):
    assert score(text).points["done"].met


@pytest.mark.parametrize("text", NOT_DONE_ASKS)
def test_a_size_or_a_bug_is_not_a_finished_product(text):
    assert not score(text).points["done"].met


@pytest.mark.parametrize("text", CONTEXT_ASKS)
def test_background_in_everyday_words_counts(text):
    assert score(text).points["context"].met


@pytest.mark.parametrize("text", NOT_CONTEXT_ASKS)
def test_an_instruction_is_not_background(text):
    assert not score(text).points["context"].met


@pytest.mark.parametrize("text", EXAMPLE_ASKS)
def test_a_reference_in_everyday_words_counts(text):
    assert score(text).points["example"].met


@pytest.mark.parametrize("text", EXAMPLE_ASKS)
def test_an_example_addition_meets_example(text):
    """The spec measured 13 of 26 Example additions filling Where instead."""
    assert score("build a settings page. " + text).points["example"].met


@pytest.mark.parametrize("text", NOT_EXAMPLE_ASKS)
def test_a_liking_or_a_symptom_is_not_an_example(text):
    assert not score(text).points["example"].met


@pytest.mark.parametrize("text", CONSTRAINT_ASKS)
def test_a_limit_in_everyday_words_counts(text):
    assert score(text).points["constraints"].met


@pytest.mark.parametrize("text", NOT_CONSTRAINT_ASKS)
def test_a_bug_description_is_not_a_limit(text):
    assert not score(text).points["constraints"].met


@pytest.mark.parametrize("text", WHERE_ASKS)
def test_a_place_in_everyday_words_counts(text):
    assert score("add a toggle " + text).points["where"].met


@pytest.mark.parametrize("text", NOT_WHERE_ASKS)
def test_an_unnamed_file_is_not_a_place(text):
    assert not score(text).points["where"].met


def test_python_reads_words_like_javascript_does():
    """JavaScript's \\w and \\b only know ASCII letters, so 'café' has a word edge before 'é'."""
    assert compile_js(r"\bcaf\b", "i").search("café")
    assert not compile_js(r"\bcafé\b", "i").search("café")


JS_RUNNER = r"""
const fs = require('fs')
const { rules, texts } = JSON.parse(fs.readFileSync(0, 'utf8'))
const all = { ...rules.patterns }
rules.vague_goal.forEach((p, i) => { all['vague_goal_' + i] = p })
// Scoring v5's bar patterns (rules.json "bars"), named as the Python side names them.
for (const [point, p] of Object.entries(rules.bars.triggers)) { all['bars_trigger_' + point] = p }
for (const [point, p] of Object.entries(rules.bars.met_by)) { all['bars_met_by_' + point] = p }
for (const [point, list] of Object.entries(rules.bars.details)) { list.forEach((p, i) => { all['bars_detail_' + point + '_' + i] = p }) }
for (const [point, list] of Object.entries(rules.bars.specifics)) { list.forEach((p, i) => { all['bars_specific_' + point + '_' + i] = p }) }
// The vague forms of the other points.
for (const [point, list] of Object.entries(rules.vague)) { list.forEach((p, i) => { all['vague_' + point + '_' + i] = p }) }
all.bars_bare_goal = rules.bars.bare_goal
const out = {}
for (const [name, p] of Object.entries(all)) {
  const re = new RegExp(p.source, p.flags.replace('g', '') + 'g')
  out[name] = texts.map(t => [...t.matchAll(re)].map(m => m[0]))
}
process.stdout.write(JSON.stringify(out))
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js to run the mod's side")
def test_python_and_javascript_find_exactly_the_same_matches():
    texts = corpus()
    rules = json.loads(RULES_FILE.read_text(encoding="utf-8"))
    result = subprocess.run(
        ["node", "-e", JS_RUNNER],
        input=json.dumps({"rules": rules, "texts": texts}),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    js = json.loads(result.stdout)
    named = dict(RULES.patterns) | {f"vague_goal_{i}": p for i, p in enumerate(RULES.vague_goal)}
    named |= {f"bars_trigger_{k}": p for k, p in RULES.bars.triggers.items()}
    named |= {f"bars_met_by_{k}": p for k, p in RULES.bars.met_by.items()}
    named |= {f"bars_detail_{k}_{i}": p for k, ps in RULES.bars.details.items() for i, p in enumerate(ps)}
    named |= {f"bars_specific_{k}_{i}": p for k, ps in RULES.bars.specifics.items() for i, p in enumerate(ps)}
    named |= {f"vague_{k}_{i}": p for k, ps in RULES.vague.items() for i, p in enumerate(ps)}
    named["bars_bare_goal"] = RULES.bars.bare_goal
    assert set(js) == set(named)
    for name, pattern in named.items():
        py = [[m.group(0) for m in pattern.finditer(t)] for t in texts]
        for text, a, b in zip(texts, py, js[name], strict=True):
            assert a == b, f"{name} differs on {text!r}: Python {a}, JavaScript {b}"
