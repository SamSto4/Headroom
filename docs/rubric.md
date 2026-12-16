# Headroom rubric: the 7 points

This file goes with the labels in `tests/fixtures/golden_prompts.jsonl`. Where this file and the golden set disagree, fix one of them in the same change.

## How a prompt is scored

1. **Is it checked at all?** The mod compares the message and Claude's last message with the labelled examples (`tests/fixtures/golden_prompts.jsonl`, `benchmarks/prompt_quality.jsonl`) and follows the closest ones. Approvals and answers to Claude's question are bypassed; a rejection of Claude's work with no direction is held once per chat; tasks go on to step 2. *For now this step uses fixed patterns in `rules.json`, marked as placeholders until the closest-example match is built.*
2. **Is the task complex?** 25+ words, or a build verb (build, make, create, add, implement, write, fix, refactor, migrate, set up, redesign, convert, rewrite, integrate), or 2+ files or paths (see [What counts as a path](#what-counts-as-a-path)). Small tasks are scored and logged but never held.
3. **Score the 7 points.** Each point is a fixed rule: words and patterns, plus a file-exists check for Where. No AI model. A point counts when it is **fully or partly met**. Score: until rules version 5, points met ÷ 7 × 10, one decimal, with no weights. **Since version 5 the score has weights**: 80% for the points covered and 20% for their depth in bars, and what Headroom knows from memory counts in it ([Rules version 5](#rules-version-5-scoring-v5)).
4. **Decide.** Complex task: fewer than 3 points, hold once and name up to 2 missing points plus the end-goal questions; 3-4, a one-line tip; 5 or more, stay quiet. (Fewer than 2 for a person who said they are level 1 or 2: [User level](#user-level).) A `!!` at the end (`make a web page !!`) skips the hold but is still scored.
5. **Show the evidence** on the dashboard: which words made each point count ("Where: found `src/auth/login.ts`").

**Where the rules live:** `src/headroom/rubric/rules.json` is the one rule file. The Python engine (`src/headroom/rubric/engine.py`) and the mod (through the generated `mod/hooks/rules.generated.ts`) both read it, so a prompt gets the same score everywhere. To change a rule, edit `rules.json`, bump its `version`, and run `python3 scripts/gen_mod_rules.py`. This file explains the rules in words; when the two disagree, fix one of them in the same change.

**Rules version 4** was built after a labelling session, against the agreed phrase bank (`tests/fixtures/rubric_phrases.jsonl`, measured with `python3 scripts/measure_rubric.py --status agreed`). Every point now misses under 15% of its must-count phrasings, and no point's false hits rose. Three things changed for every point:
- **Every matched word is evidence**, not only the first: a point keeps up to 5 matches, in text order, and the first is the one shown. The stored history keeps the list (`prompt_scores.evidence`).
- **One text form for both engines.** Curly quotes count as straight ones ("don’t" is "don't"), every line break (`\r\n`, `\r`, U+2028) is a line break, and no-break and other odd spaces are plain spaces. So pasted or autocorrected text gets the same points in the mod and on the dashboard.
- **Section labels count** at the start of the prompt, after a line break or after a full stop: `Plan:`, `Steps:`, `Where:`, `Location:`, `Context:`, `Background:`, `Done:`, `Definition of done:`, `Expected result:`, `Success:`, `Reference:`, `Example:`, `Input:`, `Constraints:`, `Rules:`, `Limits:`.

## Rules version 5: scoring v5

Scoring v5 grades each point instead of only ticking it, so a prompt that names a point once scores less than one that goes into it. The rules live in `rules.json` under `bars`, read by both engines; `tests/fixtures/graded_prompts.jsonl` holds four graded website prompts as the labelled examples (Python: `tests/test_rubric_bars.py`; the mod: `mod/hooks/bars.test.ts`, through `golden-cases.ts` `GRADED`).

**Bars, 0 to 5 per point:**
- **0**: the point is absent. A bare trigger word does not count: when the whole prompt is a request with only a generic object ("I want to build a website", "Let's make a web page.", "make an app"; `bars.bare_goal`), Goal gets no bar, so the prompt scores 0/10. **One meaning for the user:** a point is shown as given when it has a bar. So for a bare request the Goal row shows its hint, the "add" line and the hold name Goal first, the log's missing points start with it, and the Plan and write page leaves the Goal cell unlit. Only the verdict still counts Goal as met (version 4's count), so the hold is the same as before.
- **1**: the point is met: by its version 4 rule, or by one of the trigger words with a real object (`bars.met_by`): a platform the result goes live on ("deploy it to Vercel"), what there is now ("I have 3 projects", "you get 3 agents", "Audience: 8th graders", "the problem is ...", "I've built web apps for years"), a named deliverable made with something ("... blender to create 3d images", "Expected output: one HTML file"), a template or inspiration named ("Template: the orders page"), a limit with a value ("Budget: $50", "the deadline is 3 Dec"), a plan label ("Approach: ...").
- **+1 for each further distinct detail** of that point, up to 5: another match of the point's rule, another of the trigger words for it (`bars.triggers`), or one of its detail patterns (`bars.details`): a platform name for Where, a duration for Context, a measure (a number with a unit or a limit: "under 50 lines", "< 200 ms", "3 pages"; not a plain number, a port, an address or a list marker) or an output format for Finished product, a quoted sample or a link for Example, a named tool, language or framework for Constraints, a numbered or later step for Plan. A detail inside one already counted (either way, ignoring case) is the same detail: "the settings component" and "component" are one.
- **The trigger words**, per point: Goal: create, build, develop, analyze, explain, improve, research, compare, identify, generate, optimize, evaluate, solve, design, implement. Where: platform, environment, application, repository, file, folder, codebase, website, database, workspace, location, section, component. Context: background, purpose, objective, history, current state, relevant information, requirements, existing work, audience, use case, problem, reference, right now. Finished product: deliverable, expected output, final result, success criteria, completion requirements, format, structure, functionality, quality standard, desired outcome, should look like. Example: reference, template, sample, inspiration, benchmark, previous version, demonstration, similar project, reference material, ideal output. Constraints: limitations, restrictions, requirements, boundaries, budget, timeframe, dependencies, compatibility, performance, token limit, scope, exclusions. Plan: steps, approach, strategy, workflow, priorities, timeline, milestones, methodology, implementation, execution, breakdown, verification. On its own a trigger word only adds a bar to a point already met ("good performance" is no limit).

**The score:** `score10 = 10 × (0.8 × covered/7 + 0.2 × bars/35)`, one decimal, rounding half up, where `covered` is the points with at least one bar and `bars` the bars over all points. Both engines compute it in whole numbers (`score10_of` / `score10Of`), so they round alike. Covering every point once is 8.4; a 10 needs all 35 bars. The graded examples: "I want to build a Website" 0; "... for my coding portfolio" 1.2 (Goal); "... in which I have 3 projects and deploy it to Vercel" 3.7 (Goal 2, Where 2, Context 1 bars); the React.js / three.js / blender prompt 9.0 (all 7 covered, Context 2 bars: "using the React.js" names the stack).

**Labels, not words in passing.** A trigger word written as a label ("Budget:", "Approach:", "Template:", "Expected output:", "Audience:") counts only where v4's section labels do: at the start, or after a line break or . ! ? ;. So a field or section named that way ("fix the budget: field validation", "add an Approach: section") meets nothing. A count is background only when it is what there is now: "can you run 3 tests", "could you get two screenshots" and "you have 5 minutes" are not. "To create X" is a deliverable only when something makes it, not when it is the request itself ("I want to create a report", "a button to create a chart"). These are labelled negatives in `graded_prompts.jsonl` (ids `graded-not-*`): each keeps version 4's points and verdict.

**Emoji count as two characters in both engines.** JavaScript counts a character outside the BMP (an emoji) as two UTF-16 units, so in a limit like `{0,60}` Python counts it as two as well (`normalize` keeps such characters in halves while matching; matches come back whole).

**Scores from other rules are not mixed.** The mod's log entries and the Plan and write page's saved prompts record `rules_version`; a saved prompt from other rules is scored again when read, a hold and an edit are compared only when the same rules scored both (`headroom holds`), and a moment shows no score from older rules. The stored history is re-scored on the version bump, as before.

**Hold, tip and quiet are unchanged.** They still count the prompt's own points met (fewer than 3 hold, 3-4 tip, 5+ quiet). On the 1,762 labelled, phrase-bank and hard-case prompts the tests compare, version 5 meets a point exactly where version 4 did, so no verdict there moved. `met_by` meets new points only in the graded examples: "... I have 3 projects and deploy it to Vercel" now meets Goal, Where and Context and gets a tip (version 4: Goal only, held), and the React.js prompt meets all 7 (version 4: 5, quiet either way). A bare request is still met for Goal and held; only its score shows 0. On the agreed phrase bank, version 5 recognises 198/200 with 18/83 false hits, as version 4 did, whether a point counts as met or as having a bar. With the tier rules from the labelled examples (rules version 6) it recognises 200/200 ("in the Django app, users module" and "for the iOS app" are places now) with 18/83 false hits; on the labelled, benchmark, graded and phrase-bank prompts 4 met points move ("It's for the website." and "Make it nice." meet nothing now; the two places above), and no verdict.

**Memory and project info fill bars and count in the number.** What Headroom knows beyond the prompt tops a point's bars up to what it knows (`known_bars` / `knownBarsFor`; never past 5), and the score shown is the same formula over the prompt's bars plus those (`shown_score` / `shownScore`). The mod draws them lighter (`Row.knownBars`, next to the prompt's own `Row.bars`) and does not ask for a point memory fills. Today the one source gathered is this chat: the most bars its earlier complex tasks gave Where, Context and Constraints, on the same subject only (a new topic drops them). An existing design system in the project (for Finished product) or a long-term note such as "has built web projects for years" (for Context) plug in through `knownFrom` once the snapshot gathers them; nothing reads them yet. The verdict never uses memory, and Python stores the prompt's own score. *Before version 5, memory never changed the score shown and the score had no weights.*

## User level

The first-run tour asks how long the person has used A.I. and at what level; the answer is saved in `profile.json` in the data folder (`mod/hooks/profile.ts`). Expertise is a small weight in the number: beginners are held less and get good examples to copy, and experts get shorter tips. The settings are in `rules.json` under `levels`, read by both engines (`level_rule` / `levelRule`).

| Level | Number shown × | Held below (points met) | GOOD example on a missing row | Tip |
|---|---|---|---|---|
| 1 just starting | 1.10 | 2 | yes | full |
| 2 getting there | 1.05 | 2 | yes | full |
| 3 comfortable | 1.00 | 3 | yes | full |
| 4 expert | 0.95 | 3 | no | short |
| not answered | 1.00 | 3 | yes | full |

- **The number shown** is `min(10, score × factor)`, one decimal, rounding half up, where `score` is the score shown before levels (memory's bars included). Both engines compute it in whole numbers (`level_score` / `levelScore`); 0 stays 0. The log keeps the prompt's own `score10`, unweighted, so people stay comparable, plus `level` when it is known.
- **Hold, tip and quiet** still count the prompt's own points met, against the level's "held below"; quiet stays at 5 or more. So a beginner's 2-point task gets a tip instead of a hold.
- **An expert's tip** and the panel's add line name the missing points without the hint: "3.5/10. Tip: add finished product and constraints." instead of "... add finished product (say what "done" looks like) and constraints (...)".
- **Not answered** (no file, or no level in it) is exactly as before levels. The mod reads the file once when a chat starts, in the background, and never waits for it at Enter; a pick in the tour counts from the next prompt.
- Parity: `tests/test_rubric_levels.py`, `mod/hooks/levels.test.ts`, and `golden-cases.ts` `LEVELED` (the Python engine's answers at each level, written by `scripts/gen_mod_golden.py`).

## The points

| Point | Question the user should answer | Counts when the prompt has... | Doesn't count |
|---|---|---|---|
| **Goal** | What do you want done? | A request verb with a specific object: "add CSV export", "fix the crash when uploading", "write a 300-word summary". Everyday requests too (v4): "I need a / want a / would like a ...", "support", "enable", "send", "persist", "swap", "wire", "hook up", "turn X into Y", "get X working", "let users ...", "users should be able to ...". A vague phrase cancels Goal only in its own sentence when nothing else anchors the prompt: "add dark mode to the settings page. Make it work" still meets Goal | A vague object only: "make the app better", "fix it", "improve things". A verb used as a noun after "the", "a" or "an" ("the update button", "the test suite"), "tried to run it", "I want to understand why", "I want that one" |
| **Where** | Where in the project, or where will it be used? | A path or file name (`src/auth.ts`, `orders.csv`), a folder (`site/`, `src/components`), a named page, component, table or tool ("the settings page", "Google Slides", "Mailchimp", "shop.db"). Also (v4): "the frontend", "the backend", "the auth service", "my login controller", "the api package", "the components directory", "the dashboard repo", "the Express server", a route after "on the" ("on the /settings route"), a folder after "in" or "under" ("under app/settings"), and `Where:` / `Location:` | "the app", "the code", "the website" on their own; "the file", "the function", "the component" with no name before them; words joined by a slash ("and/or", "client/server", "input/output") |
| **Context** | What's the background? | What happens now, since when, what was tried, who it's for or why: "since Monday's deploy", "we're seeing 200 failed logins a minute", "for Monday's meeting", "for my 8th-grade class", an error message. Also (v4): "for context", `Context:` / `Background:`, "I'm using Next.js 14", "the app is a ...", the past ("it started last week", "previously", "I tried", "we moved"), "users have been complaining", "customers keep asking", "works on Chrome but not on Safari", progress ("step 5 is done", "so far", "the last commit"), an error class name (`TypeError`), "our users are ..." | No background at all. An instruction: "it needs to be blue", "do it right now", "we have to finish this", "we're going to need ..." |
| **Finished product** | What does done look like, and how will you check it? | "Done when...", a test or command that should pass, an expected result ("should return 429"), a measurable output. Partial: a format ("put it in a table"). Since rules version 6 also: "is complete when", "make sure the X works" (not "make sure it works"), a deliverable ("give me a report", "deliver the research as a structured report"), "similar to the reference". Also (v4): "should" + a verb ("it should redirect to the dashboard"), "test it by", "confirm it works by", "I'll know it works when", "success means", "add a test", "the e2e test ... passes", "until it is green", "the goal is that", `Done:` / `Definition of done:` / `Expected result:` / `Success:`; a size only as a limit ("under 200ms") | Nothing about the result. A place ("it should be in the header"), a size or time with no limit word ("a 12px font", "about 30 minutes of work"). A subjective finish: "make it look good", "finish everything perfectly" (rules version 6; it counted as partial before) |
| **Example** | What should it look like? | "like...", "for example", "e.g.", "the same way X does", a sample input and output, a reference ("pasted below", "attached", "like example.com"). Partial: a style named without a sample. Also (v4): "see X for reference", "follow the pattern in", "same (layout / look / style) as", "copy the style of", "mirror", "model it on", "base it on", "the way the orders page does it", a mockup, screenshot or wireframe, a pasted JSON object, `Reference:` / `Example:` / `Input:` | No sample or reference. "I like ...", "it looks like ... is broken", "seems like", "like 5 users", "like I said", "skip the example", "add examples" |
| **Constraints** | What are the limits? | "don't...", "do not touch", "no new dependencies", "only", "without", "keep...", "under 150 words", "must work on mobile", "use pandas". Also (v4): "avoid", "no external ...", "no breaking ...", "stick to", "leave the auth flow alone", "prefer", "should not", "limit it to", "can't use", "has to stay compatible with", "stays accessible", "use" + a tool at the start of a sentence or clause ("Use TypeScript", "use React Hook Form, not Formik"), `Constraints:` / `Rules:` / `Limits:` | No limits stated. A bug story: "it only happens on Safari", "only one user reported it", "there must be a bug", "it must be a caching bug", "it never loads", "I don't know why", "I keep getting logged out" |
| **Plan** | What order, or should it plan first? | "First...then", "outline first", "list the files you'll change", "wait for my OK", "show me the steps", "first show me a short plan", "give me a quick plan", "walk me through the steps", numbered steps. Also (v4): "First, read the code. Then add the page." across one full stop, `Plan:` / `Steps:`, "Step 1:", two or more dash or star bullets that start with a verb, "phase 1 ... phase 2", "begin with X, after that Y", "let's plan", "write a plan", "plan it out", "outline the approach", "break it into steps", "check with me after each step", "plan mode", "step by step" at the end of a request | No order or plan step. A bug story ("First the page loads, then it goes blank"), a feature ("a step by step onboarding wizard", "users can propose changes", "start by default on the General tab", "before you log in") |

## Labelled examples

There are 5 GOOD, 5 ALRIGHT and 5 BAD sentences for each point (`tests/fixtures/rubric_examples.jsonl`, also in `rules.json` `examples`). Each is scored on its own, for its point. **How a tier maps to bars: BAD 0 (the point is not met), ALRIGHT 1-2, GOOD 3+ (at least 2), and GOOD beats ALRIGHT on average.** What separates the tiers is specificity: concrete objects, named tools and files, numbers, scope words, measurable criteria and an order. `tests/test_rubric_examples.py` and `mod/hooks/examples.test.ts` hold the rules to it; one sentence is a known miss there ("Add filters to the component.": a feature with no result to check, so it is Goal, not Finished product). A held prompt's missing row carries one GOOD sentence for that point (`Row.good`, from `example_for` / `exampleFor`).

The rules that do it (rules version 6): more met patterns per point, `vague` forms per point that cancel a match inside them (Goal's too: "Don't make mistakes" drops its "make", but "Migrate the users table and don't make mistakes" keeps "Migrate"; `vague_goal` still cancels a whole sentence), detail patterns for specificity, and `bars.specifics`, which count even inside a detail already counted: Where's 'existing' or 'attached' before a place word and the place's technology, and Example's aspect ('layout', 'typography').

### Goal

BAD: 0 bars. ALRIGHT: 1-2 bars. GOOD: 3+ bars (at least 2). GOOD names the object and what it must do: a further action ('that tracks ... and visualizes'), a criterion ('the three biggest', 'the more efficient'), a precise kind ('monthly', 'low-volume'). BAD has no object ('something cool', 'make my application better').

- **GOOD**
  - I want to build a dashboard that tracks monthly expenses and visualizes spending trends.
  - Help me identify and resolve the three biggest performance bottlenecks in my application.
  - Create a low-volume workout routine focused on improving my bench press.
  - Compare these two approaches and recommend the more efficient solution.
  - Develop a system that categorizes my AI prompts and identifies areas for improvement.
- **ALRIGHT**
  - I want to create a dashboard for tracking finances.
  - Help me improve my application's performance.
  - Create a workout routine for strength.
  - Compare these two approaches.
  - Help me analyze my AI usage.
- **BAD**
  - I want to make something cool.
  - Make my application better.
  - Help me with my fitness.
  - Do something useful with this information.
  - I want to improve things.

### Where

BAD: 0 bars. ALRIGHT: 1-2 bars. GOOD: 3+ bars (at least 2). GOOD narrows the place: a path, a scope ('exclusively within', 'without modifying other pages'), a place that exists or was given ('the existing ... component', 'the attached spreadsheet') and its technology. BAD leaves the place to Claude ('wherever you think').

- **GOOD**
  - Make changes exclusively within `src/components/dashboard`.
  - Update the existing landing page without modifying other pages.
  - Use the existing authentication workflow in the backend.
  - Reference the attached spreadsheet when calculating the results.
  - Implement the new functionality within the existing React component.
- **ALRIGHT**
  - Work within the frontend components.
  - Make changes to the landing page.
  - Use the existing backend.
  - Look at the attached spreadsheet.
  - Add the functionality to the React application.
- **BAD**
  - Work somewhere in the project.
  - Change whatever files you need.
  - Use the relevant code.
  - Look around and figure it out.
  - Put it wherever you think it belongs.

### Context

BAD: 0 bars. ALRIGHT: 1-2 bars. GOOD: 3+ bars (at least 2). GOOD says what is there now and for whom, with detail: the stack in use, what was done already, who the audience is and what they know, the symptom and when it happens. BAD only says there is a project.

- **GOOD**
  - The application currently uses Next.js and Tailwind CSS, and authentication has already been implemented.
  - The intended audience is beginners with no programming experience.
  - I've already attempted to optimize the database, but query performance remains slow.
  - This project is designed to help users understand and improve their AI usage.
  - The current implementation struggles with large datasets, particularly when generating reports.
- **ALRIGHT**
  - The application is built using Next.js.
  - This project is intended for beginners.
  - I've already tried optimizing the database.
  - The project focuses on AI usage.
  - The application has some performance issues.
- **BAD**
  - This is for a project I'm working on.
  - Just use the information you have.
  - It's supposed to be easy to use.
  - I have some code already.
  - Make sure you understand everything.

### Finished product

BAD: 0 bars. ALRIGHT: 1-2 bars. GOOD: 3+ bars (at least 2). GOOD says what you can check: a count of parts, a list of what it contains, where it must work, 'when all tests pass'. ALRIGHT names the result without a check. BAD is a subjective finish ('make it look good', 'perfectly').

- **GOOD**
  - The dashboard should display three interactive charts, a monthly spending summary, and responsive layouts for desktop and mobile.
  - The implementation is complete when all tests pass and existing functionality remains intact.
  - Deliver the research as a structured report containing sources, comparisons, and recommendations.
  - The final component should allow users to filter results by date and category.
  - Ensure the final design follows the provided reference, including its typography, spacing, and layout.
- **ALRIGHT**
  - The dashboard should display spending information and charts.
  - Make sure the implementation works correctly.
  - Give me a report summarizing the research.
  - Add filters to the component.
  - Make the design similar to the reference.
- **BAD**
  - Make it look good.
  - Finish everything perfectly.
  - Give me the best possible result.
  - Make sure it works.
  - Do whatever is necessary to complete it.

### Example

BAD: 0 bars. ALRIGHT: 1-2 bars. GOOD: 3+ bars (at least 2). GOOD names the reference and which part of it to follow ('for typography and spacing'), and what to do differently ('but maintain our existing color palette'). BAD names no reference, or only a whole company's brand ('like Apple.', 'like something I've seen before'); a named product or site alone ('like Linear.') is ALRIGHT.

- **GOOD**
  - Use this website as a reference for typography and spacing, but maintain our existing color palette.
  - Replicate the functionality of this example, not its visual design.
  - Use the attached document as a template for formatting and section structure.
  - Follow the layout of the reference image while adapting the content to our project.
  - Compare your output against the provided example and identify any structural differences.
- **ALRIGHT**
  - Use this website as inspiration for the design.
  - Make something similar to the attached example.
  - Follow the formatting of this document.
  - Use the image as a design reference.
  - Try to recreate the example.
- **BAD**
  - Make it like Apple.
  - Make it look professional.
  - Use something similar.
  - Just copy the general idea.
  - Make it look like something I've seen before.

### Constraints

BAD: 0 bars. ALRIGHT: 1-2 bars. GOOD: 3+ bars (at least 2). GOOD is a limit you can check: an exception ('unless absolutely necessary'), a number ('under 200 lines'), what must not change or suffer, a trade-off ('performance over visual complexity'). BAD limits nothing ('don't make mistakes', 'keep it simple').

- **GOOD**
  - Do not introduce additional dependencies unless absolutely necessary.
  - Maintain compatibility with the existing API and do not modify authentication functionality.
  - Keep the implementation under 200 lines where practical without sacrificing readability.
  - Prioritize performance over visual complexity.
  - Only use information from the provided documents when generating the report.
- **ALRIGHT**
  - Try to avoid adding unnecessary dependencies.
  - Keep the existing functionality where possible.
  - Keep the code relatively short.
  - Make sure performance is considered.
  - Mainly use the provided documents.
- **BAD**
  - Don't make mistakes.
  - Don't change too much.
  - Keep it simple.
  - Make sure everything is perfect.
  - Don't do anything unnecessary.

### Plan

BAD: 0 bars. ALRIGHT: 1-2 bars. GOOD: 3+ bars (at least 2). GOOD gives an order with stages and checks ('First ... Then ... run tests before finishing', 'three stages ... verify each'). ALRIGHT asks for one step before another. BAD leaves the order to Claude ('figure it out').

- **GOOD**
  - First, analyze the existing architecture. Then identify the necessary changes, implement them, and run tests before finishing.
  - Break the implementation into three stages: research, development, and testing. Verify each stage before proceeding.
  - Before making changes, identify potential conflicts with existing functionality.
  - Start by reviewing the available data, then identify trends and summarize the findings.
  - If you encounter an unexpected dependency, explain the issue and propose an alternative before changing the architecture.
- **ALRIGHT**
  - Review the existing code before making changes.
  - Create a plan and test the implementation afterward.
  - Identify potential issues before proceeding.
  - Review the data and summarize the findings.
  - Explain any major problems you encounter.
- **BAD**
  - Just figure it out.
  - Do whatever you think is best.
  - Work as quickly as possible.
  - Make a plan and get it done.
  - Handle everything yourself.

## What counts as a path

Where, and 2+ of them make a task complex (rules version 2). Words joined by a slash count as a path only when they look like one:

- the last name has a known file extension: `src/app.ts`, `app/page.tsx`, `mod/hooks/gate.ts`;
- it starts with `./`, `../`, `~/` or `/`: `./scripts`, `../lib/x.py`, `~/notes/todo.md`, `/api/stats/weekly` (after a lone `/` it needs 2+ names, so the commands `/clear` and `/compact` are not paths);
- it ends with a slash: `site/`, `tests/`, `docs/specs/` (not `w/`, which means "with");
- a folder name has a dot and a letter: `example.com/pricing`, `.github/workflows`, `v1.2/notes` (not the score `4.3/10`);
- a folder before the last name is one of `src`, `lib`, `bin`, `pkg`, `packages`, `components`, `scripts`, `utils`, `node_modules`: `src/components`, `lib/utils`, `frontend/src/app`, `node_modules/react`;
- it is a dev server or web address with a slash after it, counted from the host: `localhost:3000/dashboard`, `localhost/admin`, `http://127.0.0.1:8000/docs`, `http://192.168.1.10/admin`, `example.com:8080/x`. After `http://`, a one-word host (a Docker service: `http://api:8080/health`) or an IPv6 host (`http://[::1]:5173/x`) counts too. An IP address needs a port or `http://` before it, and a dotted host needs a port (without one, `example.com/pricing` already counts by the dot rule). Bare `localhost:3000` with no slash does not count, nor do times and ratios (`10:30/11:30`, `16:9/4:3`) or an IP range (`10.0.0.0/8`).

Framework route files are one path: the last name may start with `+` (`src/routes/+page.svelte`) and a folder may be `[id]`, `[...slug]` or `(group)` (`app/[id]/page.tsx`, `app/(marketing)/about/page.tsx`). After a folder whose name has a non-ASCII letter, only the file name is found (`café/app.ts` names `app.ts`), because the mod's patterns only know ASCII letters.

A file name on its own (`README.md`, `shop.db`, `a.py`) needs a known extension from the list in `rules.json` (code, data, documents, images, and the web endings `.com`, `.org`, `.io`, `.dev`, `.ai`). A full stop ending the sentence is not part of the path: "the code is in src/checkout/." names `src/checkout/`, so the file-exists check looks for the right folder.

Why not more: three or more words (`small/medium/large`, `HTML/CSS/JS`), numbers (`24/7`, `03/12/2026`, `4.3/10`), hyphens (`front-end/back-end`), underscores (`first_name/last_name`, two field names) and common words as the first folder (`app/website`, `public/private`, `test/prod`, `config/settings`, `Docs/Sheets`) are just as often plain writing. So `tests/unit`, `docs/specs` and `api/export` without a slash at the end or an extension are missed; add the slash (`docs/specs/`) or name a file.

## Examples from the golden set

| Prompt (id) | Points met | Score (v4) | Score (v5, bars) | Verdict |
|---|---|---|---|---|
| `bad-make-better` "make the app better" | none | 0 | 0 | hold |
| `bad-web-page` "Let's make a web page." | Goal | 1.4 | 0 (a bare request: no bar) | hold |
| `bad-dark-mode` "add dark mode to the settings page" | Goal, Where | 2.9 | 2.4 | hold |
| `nudge-checkout` | Goal, Where, Context | 4.3 | 3.8 | nudge |
| `nudge-refactor` | Goal, Where, Context, Constraints | 5.7 | 4.9 | nudge |
| `silent-bug-5` | + Finished product | 7.1 | 6.5 | silent |
| `silent-feature-6` | + Plan (no Example) | 8.6 | 7.9 | silent |
| `good-bug-fix`, `good-refactor`, `good-api-endpoint` | all 7 | 10 | 9.1, 9.0, 9.4 | silent |

The labels' `score_10` in `golden_prompts.jsonl` stay points met / 7 (the v4 score): they label which points are met, which v5 did not change.

## Known false positives (rules must avoid)

- **"like"** in "I'd like", "would like", "I like", "it looks like", "seems like", "like 5 users" or "like I said" is not an Example (v4 adds all but the first two).
- **"first"** in "first name" or "first time" is not a Plan, nor is "first" followed by "the", "a", "it", "we" and the like, which tells a story ("First the page loads, then it goes blank", v4).
- **"plan" or "steps" as a thing**: "show me the plan page", "show me the plan limits", "the steps remaining", "the diff size", "plans and pricing" are not a Plan, nor is an app as the subject ("the page should show me the plans", "an endpoint that can give me the plan"). "Show me" / "give me" / "walk me through" a plan, the steps, an outline or your approach counts, with "a", "your" or a word like "short" or "3-step" before it, when the next word is punctuation, the end, or a linking word such as "first", "before", "for" or "you'd" (rules version 3). Non-coding asks ("give me a plan for my trip") still pass; the Plan point only counts on complex tasks.
- **"test"** inside a path (`test_auth.py`) is Where, not Finished product.
- **"keep"** in "keep going" is an approval, which step 1 has already bypassed.
- **Words joined by a slash** ("and/or", "input/output", "yes/no", "pros/cons", "read/write", "client/server", "frontend/backend", "his/her", "I/O", "24/7") are not paths: see [What counts as a path](#what-counts-as-a-path).
- **Dots in writing** ("e.g.", "i.e.", "U.S.", "a.m.", "Ph.D", "done.Then" with no space) are not file names.
- **A verb as a noun**: "the update button", "the test suite", "the export menu", "the plan page" do not meet Goal (v4). Still counted: "the search results show nothing" ("show" as a verb in a description).
- **A size with a unit** ("a 12px font", "about 30 minutes of work") is not a Finished product unless a limit word comes before it: "under", "within", "at most", "below", "less than" (v4).
- **"the file" or "the function"** with no name is not a Where (v4). Still counted as Where: `Node.js`, `console.log`, `process.env` and `chatgpt.com` (the path rule is unchanged, see Open questions).
- **"only" and "must" describing a bug** ("it only happens on Safari", "there must be a bug") are not Constraints (v4). Still counted: "loads without the header", "users using Safari".
- **Still counted, measured in the phrase bank:** "Handle error states" and "instead of a checkbox" as Context; "the API returns a list", "put it in a new file", "the logo must stay", "output an error" as Finished product; "Fix the sample rate" and "fails the same way" as Example; "Upload files one at a time" and "Fields: 1. name 2. email" as Plan.
- **A path that doesn't exist** in the repo is still partial Where (the user named a place), but the evidence says "not found".

## Open questions

- Should "fix" stay a build verb? (Currently yes, so "fix it" alone is held.)
- How the mod measures "closest example" within the 300 ms Enter budget.
- Paths: framework names such as `Next.js` and `Node.js` still count as file names (`.js`), and a dotfile on its own (`.env`) does not. Other dotted words that still count (as in rules version 1): `D.C.` and `B.C.` (the `.c` and `.h` extensions), `console.log` and `process.env`, and framework pairs such as `Node.js/Express`, so two of those pairs make a short prompt complex. A line number after a file (`src/app.ts:42`) is left out of the path. Windows paths with `\` count only for the last file name (`app.py` in `C:\Users\x\app.py`). A folder with a non-ASCII letter in the middle of a path splits it in two (`src/café/app.ts` gives `src/caf` and `app.ts`, as in rules version 1), so a short edit to such a file can be held: the mod's patterns only know ASCII letters, and letting a folder name hold other letters would make the check slow on long text.
- **The tier rules are rules version 6**, so scores version 5 logged stay apart from these (`rules_version`). "Like <name>." with nothing after it counts as an Example when it names a product or site ("like Linear.", "like Hacker News.", "like Stripe."), but not when it names only a whole company's brand ("Make it like Apple.", Google, Microsoft, Amazon, Meta, Facebook, Netflix, Tesla, Nike, Samsung, Disney), which stays BAD as labelled.
