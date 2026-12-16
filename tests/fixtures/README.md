# Golden prompt set

`golden_prompts.jsonl` holds labelled example prompts: what Headroom should do with each one. It is the test and benchmark for the rubric.

A case has `"label_status": "draft"` until its labels are agreed; then change it to `"agreed"`. Settle any disagreement once, here.

## Why JSON Lines

One case per line, so both the Python side (pytest) and the mod (TypeScript tests) read it with no extra library, a new case is one appended line, and a review diff shows exactly which case changed. All prompts are made up: never paste a real user's prompt here.

## Fields

| Field | Meaning |
|---|---|
| `id` | Unique, short, readable (`good-bug-fix`, `reply-yes`) |
| `situation` | `reply`, `slash`, `quick_ask`, `small_task`, `build`, `feature`, `bug_fix`, `refactor`, `tests`, `data`, `database`, `docs` |
| `title` | One line for humans |
| `claude_last` | Claude's previous message, or `null` for the first message of a chat. A reply is only a reply because of this |
| `prompt` | What the user typed |
| `expected.role` | `reply` (answer, approval, correction with direction), `vague_rejection` (rejects Claude's work without saying what to change), `slash`, `quick_ask` (a question that asks for no change), or `task` |
| `expected.complex` | Tasks only: 25+ words, or a build verb, or 2+ files or paths |
| `expected.points` | Tasks only: the 7 points, true or false |
| `expected.met`, `score_10` | Points met, and `met / 7 * 10` to one decimal |
| `expected.missing` | Points not met, in rubric order (the band shows at most 2) |
| `expected.verdict` | `bypass`, `pass`, `silent`, `nudge` or `hold` (rules below) |
| `notes` | Why the label is what it is, for tricky cases |

## Verdict rules

1. `reply`, `slash` and `quick_ask` are **bypassed**: let through instantly, unscored. Length doesn't matter: a 40-word answer to Claude's question is still a reply. To decide, the mod compares the message and Claude's last message with the labelled examples in `tests/fixtures/golden_prompts.jsonl` and `benchmarks/prompt_quality.jsonl` and follows the closest ones (for now it uses fixed patterns in `rules.json`, until the closest-example match is built).
1b. A `vague_rejection` ("no, not like that", "try again" right after Claude's work) is **held** once per chat, asking what to change. Context decides: after the same draft, "ok" is bypassed.
2. A task that is not complex **passes**; its score is still logged.
3. A complex task: fewer than 3 points **hold**; 3-4 **nudge** (one-line tip); 5 or more **silent**.
4. `!!` at the end skips the hold, but the prompt is still scored and logged. (Not at the start: a leading `!` puts Claude Code in bash mode.)

## The 7 points (draft wording for `docs/rubric.md`)

| Point | Counts when the prompt... |
|---|---|
| Goal | names a specific outcome ("make the app better" does not count) |
| Where | names the file, folder, page or component |
| Context | gives background: what's happening now, since when, what was tried, why it matters |
| Finished product | says what done looks like and how to check it (a test, a command, a visible result) |
| Example | shows the wanted output, a reference to copy, or a sample input and output |
| Constraints | sets limits: what not to touch, which tools or libraries, size, speed, style |
| Plan | asks for a plan or steps first, or gives the order of work |

Build verbs (draft): build, make, create, add, implement, write, fix, refactor, migrate, set up, redesign, convert, rewrite, integrate.

## How it is used

- `tests/test_golden_set.py` checks the file is consistent with the rules above (runs now).
- The scorer exists: `tests/test_rubric_engine.py` checks the Python engine against every case's labels, and `hooks/golden-cases.ts` (made by `scripts/gen_mod_golden.py`) lets the mod's own tests do the same. Every rule change must keep both green.
- Later, the mod's snapshot can carry a few `good-*` prompts per situation, so a suggestion can show "a prompt like this one" for the task at hand.

- `graded_prompts.jsonl` (scoring v5): four website prompts with the score range, the points that must have a bar (`covered`), the most bars a point may have (`bars_max`), the points met (`met`) and the verdict, plus labelled negatives (ids `graded-not-*`) where the trigger rules must not meet a new point: those keep version 4's points and verdict. `tests/test_rubric_bars.py` and the mod's `hooks/bars.test.ts` (through `golden-cases.ts` `GRADED`) check both engines against it; see docs/rubric.md, "Rules version 5".
