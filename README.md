# Headroom

A Claude Code mod and a local dashboard for people on a Claude subscription who keep hitting their usage limit or getting weak first results. Headroom scores your build requests before they are sent, shows where your tokens go, and suggests the skill that fits the moment.

![How Headroom fits together](docs/architecture.svg)

## What it does

- **Prompt coach (the mod).** When you press Enter on a build request in Claude Code, it scores the prompt out of 10 on 7 points: Goal, Where, Context, Finished product, Example, Constraints and Plan. A prompt meeting fewer than 3 points is held once, with what to add. Replies, questions, short requests and slash commands go straight through. End a prompt with `!!` to skip the coach.
- **Token optimizer.** Reads Claude Code's own 5-hour usage figure and how full the chat is, and suggests an installed skill at the right moment: `/caveman` at 80% usage, `/handoff` then `/clear` on a new subject or a 70% full chat, `/grill-me` before a build. One nudge in ten is held back, so the dashboard can show whether nudges help.
- **The app.** A dashboard in your browser, on `127.0.0.1` only: Home, Plan and write (turns a rough idea into a prompt that scores well), Analytics (prompt scores, tokens by day, project and model, limit hits, nudges that helped), Advisor (ranked habits with one next step each) and Profile (the points you usually miss, and your data).

## Install

Headroom needs a Mac or Windows PC and Claude Code's `claude` command for the coach. The installer gets [uv](https://docs.astral.sh/uv/) and Python 3.13 for you; Python 3.12 and 3.13 are supported.

One line installs it:

```sh
curl -fsSL https://raw.githubusercontent.com/SamSto4/Headroom/main/install.sh | sh   # Mac
irm https://raw.githubusercontent.com/SamSto4/Headroom/main/install.ps1 | iex        # Windows (PowerShell)
```

Or from a clone, if you would rather read the installer first:

```sh
git clone https://github.com/SamSto4/Headroom.git
cd Headroom
sh install.sh                                          # Mac or Linux
powershell -ExecutionPolicy Bypass -File install.ps1   # Windows
```

Each [release](https://github.com/SamSto4/Headroom/releases) also carries a zip with the same installer, for a computer that cannot reach GitHub's raw files.

The installer asks before it registers the mod with Claude Code, adds skills or edits your PATH. On Windows, run it from a normal PowerShell window, not a terminal inside the Claude desktop app ([why](docs/windows-claude-app-4395.md)).

If a work computer blocks the Windows line, download `install.ps1`, read it, then run `powershell -ExecutionPolicy Bypass -File install.ps1`.

## Use it

| Command | What it does |
|---|---|
| `headroom` | Opens the app in your browser |
| `headroom demo` | The app on made-up data: nothing of yours is read |
| `headroom stop` | Stops the app |
| `headroom mod install` / `uninstall` / `status` | Adds, removes or checks the prompt coach in Claude Code |
| `headroom skills install` | Installs Headroom's skills (caveman, handoff, grill-me and more); `headroom skills` alone shows what would change |
| `headroom scores`, `profile`, `advise` | The same numbers as the app, in the terminal |
| `headroom search <words>` | Finds your past tasks like these words |
| `headroom where` | Shows where Headroom keeps its data |

Start a new Claude Code chat after installing to get the coach. The app's cards say "No data yet" until you have typed a few tasks.

## How scores work

Each point is a fixed rule (words, patterns, and a check that a named file exists for Where): no AI model, and the same rules in the mod and the app. Each point also gets a bar from 0 to 5 for extra detail. The score is `10 × (0.8 × points met ÷ 7 + 0.2 × bars ÷ 35)`, so meeting every point once gives 8.4 and a 10 needs every bar full. "Let's make a web page." scores 1 of 7 points. The rules, with prompts that pass and fail each one, are in [docs/rubric.md](docs/rubric.md); the labelled examples every rule change must keep passing are in `tests/fixtures/golden_prompts.jsonl`.

## Privacy

Everything stays on your computer. There is no account and no telemetry. Headroom only reads Claude Code's logs in `~/.claude/projects` and keeps its own copy in `~/.headroom`; the Profile page shows what is kept and lets you pause or delete it. Headroom makes no AI calls today. Two opt-in ones are planned (for the Advisor and the Plan and write rewrite): they will go through your own Claude Code, send summaries rather than your prompts, and have a daily limit. Full checklist: [docs/privacy-checklist.md](docs/privacy-checklist.md).

## Limits

- The Enter check must finish within 300 ms and fails open: on any error or timeout your prompt goes through unchanged.
- A project is recognised by its folder's path. Moving or renaming the folder starts that project's memory again from your own profile.
- Token counts come from Claude Code's logs. Claude Code deletes old logs, so Analytics covers only the days still on disk, and it counts each reply once where Claude's `/stats` counts it several times (Analytics says so).
- The nudge thresholds are first guesses, and the nudge effect needs more users than we have to prove anything.
- The hosted demo runs on made-up data with template advice only, and sleeps after 15 minutes without visitors, so the first visit takes a minute.

## Develop

```sh
uv run --python 3.13 --with pytest --with-editable . python -m pytest -q   # the app
cd mod && claude plugin test .                                             # the mod
```

OS-specific code lives only in `src/headroom/platform/` and the two install scripts. The scoring rules are one file, `src/headroom/rubric/rules.json`; `scripts/gen_mod_rules.py` copies them into the mod so both give the same score.

## Feedback

Found a bug, a hold that felt wrong or a score that made no sense? Open an [issue](https://github.com/SamSto4/Headroom/issues). Describe the prompt rather than pasting it. [FEEDBACK.md](FEEDBACK.md) has questions to guide you.

## Licence

MIT. See [LICENSE](LICENSE).

## Credits

Built by Sammy Stokar and Yoshi Briones. Headroom ports the log reader, token counting and store from [Pompy](https://github.com/SamSto4/pompy), an earlier open-source project by Sammy Stokar. Token totals are checked against [ccusage](https://github.com/ryoppippi/ccusage).
