"""The `headroom` command: alone it opens Headroom's app (the platform); its subcommands print the data."""

from __future__ import annotations

import sys

from headroom import __version__

# `argparse` and `headroom.platform` are imported inside the functions that need them: the
# `route-hint` hook runs on every prompt and must not pay for them (~35 ms).


def build_parser() -> "argparse.ArgumentParser":
    import argparse

    parser = argparse.ArgumentParser(
        prog="headroom",
        description="Token optimization and better prompts for Claude Code.",
    )
    parser.add_argument("--version", action="version", version=f"headroom {__version__}")
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("where", help="show where Headroom keeps its data on this computer")
    ingest = commands.add_parser("ingest", help="read new Claude Code history into Headroom's store")
    ingest.add_argument("--rebuild", action="store_true", help="recreate the store from Headroom's copies of your logs")
    scores = commands.add_parser("scores", help="your prompt scores: average, holds and tips, points missed most")
    scores.add_argument("--days", type=int, help="only prompts sent in the last N days")
    scores.add_argument("--json", action="store_true", help="print the numbers as JSON")
    holds = commands.add_parser("holds", help="what happened after the mod held a prompt: edited, sent anyway, skipped")
    holds.add_argument("--days", type=int, help="only the last N days")
    holds.add_argument("--json", action="store_true", help="print the numbers as JSON")
    profile = commands.add_parser("profile", help="your prompt profile: the points you usually miss, how holds went")
    profile.add_argument("--half-life", type=float, metavar="DAYS",  # default: profile.HALF_LIFE_DAYS
                         help="a task this many days old counts half (default 14)")
    profile.add_argument("--json", action="store_true", help="print the profile as JSON")
    advise = commands.add_parser("advise", help="habits that waste tokens or hurt your prompts, ranked, with one next step each")
    advise.add_argument("--days", type=int, default=7, help="token habits from the last N days (default 7); missed points use all your tasks")
    advise.add_argument("--json", action="store_true", help="print the advice as JSON")
    search = commands.add_parser("search", help="find your past tasks like these words (on this computer only)")
    search.add_argument("words", nargs="*", help="what to look for, for example: login page tests")
    search.add_argument("--limit", type=int, default=5, help="how many tasks to show (default 5)")
    search.add_argument("--get-model", action="store_true",
                        help="download the meaning model once (BGE-small, about 70 MB, from Hugging Face)")
    from headroom.analytics import components  # not at the top: `route-hint` must start fast

    ids = [c.id for c in components.COMPONENTS]
    analytics = commands.add_parser("analytics", help="open the Analytics page (Token roadmap and more)")
    analytics.add_argument("component", nargs="?", choices=ids, help=f"open at this component (default {ids[0]})")
    analytics.add_argument("--json", action="store_true", help="print the component's numbers instead")
    serve = commands.add_parser("serve", help="run Headroom's app in this terminal until Ctrl+C (headroom alone opens it)")
    serve.add_argument("--port", type=int, default=0, help="the port on 127.0.0.1 (default: a free one)")
    serve.add_argument("--no-browser", action="store_true", help="do not open the browser")
    serve.add_argument("--idle-minutes", type=float, help="stop after this many minutes without a request")
    demo = commands.add_parser("demo", help="run Headroom's app on made-up data only (no AI, no network, nothing of yours is read)")
    demo.add_argument("--host", help="the address to listen on (default 127.0.0.1; a hosted demo uses 0.0.0.0)")
    demo.add_argument("--port", type=int, help="the port (default: a free one; a Hugging Face Space uses 7860)")
    demo.add_argument("--allow-host", action="append", metavar="NAME",
                      help="also answer this Host name, for a hosted demo (for example *.hf.space); repeatable")
    demo.add_argument("--behind-proxy", action="store_true",
                      help="one trusted proxy is in front (a Space's): count visitors by the address it adds")
    demo.add_argument("--no-browser", action="store_true", help="do not open the browser")
    commands.add_parser("stop", help="stop Headroom's app that headroom started in the background")
    mod = commands.add_parser("mod", help="install or remove Headroom's Claude Code mod (the prompt coach)")
    mod.add_argument("action", choices=["install", "uninstall", "status"])
    skills = commands.add_parser("skills", help="install Headroom's skills (caveman, handoff, grill-me and more) for Claude Code")
    skills.add_argument("action", nargs="?", choices=["status", "install"], default="status", help="status shows what would change (default)")
    skills.add_argument("--yes", action="store_true", help="install without asking")
    skills.add_argument("--force", action="store_true", help="replace a skill of yours with the same name (it is backed up first)")
    commands.add_parser("route-hint", help="Claude Code UserPromptSubmit hook: reads the hook's JSON on stdin and may print one advisory line naming the agent tier that fits the task")
    route = commands.add_parser("route", help="model router: `route \"<prompt>\"` explains the tier it would suggest; `route install|remove|status` wires it into Claude Code")
    route.add_argument("words", nargs="+", metavar="PROMPT|install|remove|status",
                       help="a prompt in quotes, or one of install, remove, status (install and remove show a diff and ask first)")
    route.add_argument("--json", action="store_true", help="print the verdict as JSON")
    route.add_argument("--yes", action="store_true", help="install or remove without asking (the diff is still printed)")
    return parser


def main(argv: list[str] | None = None) -> int:
    if (sys.argv[1:] if argv is None else argv)[:1] == ["route-hint"]:  # the hook runs on every prompt: skip the parser
        from headroom.router import hook

        return hook.main()
    args = build_parser().parse_args(argv)

    # `headroom demo`, or HEADROOM_DEMO=1 turning plain `headroom` and `headroom serve` into the demo:
    # made-up data only, never the real folders.
    from headroom import demo as demo_mode

    if args.command == "demo" or (args.command in (None, "serve") and demo_mode.enabled()):
        return _demo(args)

    if args.command == "route-hint":
        from headroom.router import hook

        return hook.main()

    if args.command == "route":
        return _route(args)

    if args.command == "where":
        from headroom import platform

        print(f"Data folder: {platform.data_dir()}")
        print(f"Claude Code folder: {platform.claude_dir()}")
        print(f"Platform file: {platform.NAME}")
        return 0

    if args.command == "ingest":
        from headroom import ingest

        report = ingest.rebuild() if args.rebuild else ingest.ingest()
        if report.paused:
            print("Collecting is paused (Profile, What Headroom keeps), so nothing was read. Turn it back on there.")
            return 0
        totals = ingest.summary()
        print(f"Read {report.files_read} log file(s) with new lines from {ingest.source_dir()}")
        if report.bad_lines:
            print(f"Skipped {report.bad_lines} damaged line(s)")
        print(
            f"Store: {totals['chats']} chats in {totals['projects']} projects, "
            f"{totals['prompts']} prompts, {totals['replies']} replies, "
            f"{totals['sub_agent_replies']} sub-agent replies"
        )
        print(f"Rubric scores: {report.scored} new, {totals['scored']} typed prompts scored in all")
        if totals["first"]:
            print(f"History from {totals['first'][:10]} to {totals['last'][:10]}")
        print(f"Kept on this computer only: {ingest.data_dir()}")
        return 0

    if args.command == "scores":
        import json

        from headroom.analytics import scores

        if args.days is not None and args.days < 1:
            print("headroom scores: --days must be 1 or more")
            return 2
        summary = scores.load(args.days)
        print(json.dumps(summary, indent=2) if args.json else scores.report(summary), end="\n" if args.json else "")
        return 0

    if args.command == "holds":
        import json

        from headroom.analytics import holds

        if args.days is not None and args.days < 1:
            print("headroom holds: --days must be 1 or more")
            return 2
        summary = holds.load(args.days)
        print(json.dumps(summary, indent=2) if args.json else holds.report(summary), end="\n" if args.json else "")
        return 0

    if args.command == "profile":
        import json
        import math

        from headroom.memory import profile

        half_life = profile.HALF_LIFE_DAYS if args.half_life is None else args.half_life
        if not (half_life > 0 and math.isfinite(half_life)):  # also catches "nan" and "inf"
            print("headroom profile: --half-life must be a number of days more than 0")
            return 2
        result = profile.load(half_life)
        print(json.dumps(result.to_dict(), indent=2) if args.json else profile.report(result), end="\n" if args.json else "")
        return 0

    if args.command == "advise":
        import json

        from headroom import ingest
        from headroom.advisor import inputs, pipeline

        if args.days < 1:
            print("headroom advise: --days must be 1 or more")
            return 2
        result = pipeline.advise(inputs.gather(days=args.days))
        pipeline.persist(result, ingest.data_dir())
        print(json.dumps(result, indent=2) if args.json else pipeline.report(result), end="\n" if args.json else "")
        return 0

    if args.command == "search":
        from headroom.memory import search

        if args.limit < 1:
            print("headroom search: --limit must be 1 or more")
            return 2
        if args.get_model:
            print(search.get_model())
            if not args.words:
                return 0
        if not args.words:
            print("headroom search: say what to look for, for example: headroom search login page")
            return 2
        print(search.report(search.load(" ".join(args.words), args.limit)), end="")
        return 0

    if args.command == "analytics":
        from headroom.web import server

        from headroom.analytics import components

        component = args.component or components.COMPONENTS[0].id
        if args.json:
            print(server.component_json(component).decode())
        else:
            server.serve(start=component)
        return 0

    if args.command == "mod":
        return _mod(args.action)

    if args.command == "skills":
        return _skills(args.action, args.yes, args.force)

    if args.command == "serve":
        from headroom.web import server

        server.serve(port=args.port, open_browser=not args.no_browser, idle_minutes=args.idle_minutes)
        return 0

    if args.command == "stop":
        from headroom.web import server

        result = server.stop_platform()
        if result == "failed":
            print("Headroom's app did not stop. Close it from your task manager.", file=sys.stderr)
            return 1
        print("Headroom's app has stopped." if result == "stopped" else "Headroom's app is not running.")
        return 0

    # `headroom` alone, and the mod's Headroom title: open the app (start it if needed).
    from headroom.web import server

    url = server.open_platform()
    if url is None:
        print("Headroom's app did not start. Try: headroom serve", file=sys.stderr)
        return 1
    print(f"Headroom is open at {url}")
    return 0


def _demo(args: argparse.Namespace) -> int:
    import argparse

    from headroom.demo import run

    given = argparse.Namespace(
        host=getattr(args, "host", None), port=getattr(args, "port", None),
        allow_host=getattr(args, "allow_host", None), behind_proxy=getattr(args, "behind_proxy", False),
        no_browser=getattr(args, "no_browser", False),
    )
    options = run.options_from(given)
    if isinstance(options, str):
        print(options)
        return 2
    return run.run(options)


def _mod(action: str) -> int:
    from headroom import mod

    try:
        if action == "install":
            folder = mod.install()
            print("Headroom's mod is installed for Claude Code.")
            print(f"Its files are in: {folder}")
            print("It loads in every Claude Code session you start from now on.")
            print("To remove it: headroom mod uninstall")
        elif action == "uninstall":
            mod.uninstall()
            print("Headroom's mod is removed from Claude Code.")
        else:
            print("Installed." if mod.is_installed() else "Not installed. Run: headroom mod install")
    except mod.ModError as error:
        print(f"Headroom mod: {error}")
        return 1
    return 0


def _skills(action: str, yes: bool, force: bool) -> int:
    from headroom import skills

    try:
        dest = skills.default_dest()
        items = skills.plan(dest)
        wording = {
            "new": "will be installed",
            "same": "is already installed, nothing to do",
            "differs": "you already have a different one (or a file there): left alone (use --force to replace it; it is backed up first)",
        }
        print(f"Skills go in: {dest}")
        for item in items:
            print(f"  {item.name}: {wording[item.state]}")
        pending = [i for i in items if i.state == "new" or (i.state == "differs" and force)]
        if action == "status" or not pending:
            if action == "status" and pending:
                print("To install: headroom skills install")
            return 0
        if not yes:
            try:
                answer = input(f"Install {len(pending)} skill(s)? [y/N] ")
            except EOFError:
                answer = ""
            if answer.strip().lower() not in ("y", "yes"):
                print("Nothing changed. Run with --yes to install without asking.")
                return 0
        for item in skills.install(dest, force=force):
            print(f"  {item.name}: {item.done}")
        print("Restart Claude Code so it lists them. Headroom suggests a skill only once it is installed.")
    except skills.SkillsError as error:
        print(f"Headroom skills: {error}")
        return 1
    return 0


def _route(args) -> int:
    """`headroom route "<prompt>"`: the router's verdict and its reasons (the prompt lab's engine)."""
    import json

    from headroom.router import engine

    if len(args.words) == 1 and args.words[0] in ("install", "remove", "status"):
        return _route_install(args.words[0], args.yes)
    s = engine.decide(" ".join(args.words))
    if args.json:
        print(json.dumps(s.as_dict(), indent=2))
        return 0
    if s.level is None:
        print(f"Silent: {engine.ABSTAIN_TEXT.get(s.abstain_reason, s.abstain_reason)}.")
        if s.tier:
            print(f"(Leaning {s.tier}, confidence {s.confidence}.)")
    else:
        print(f"Suggestion: {s.tier} ({s.level}), confidence {s.confidence}")
        print(f"  agent {s.agent}: {s.model}, {s.effort} effort")
        if s.skill_hint:
            print(f"  skill that may help: {s.skill_hint}")
    for reason in s.reasons:
        print(f"  why: {reason}")
    print("Advisory only: the router never switches a model. Weights are uncalibrated placeholders.")
    return 0


def _route_install(action: str, yes: bool) -> int:
    """`headroom route install|remove|status`: the hook in settings.json and the three tier agents."""
    from headroom.router import install

    try:
        if action == "status":
            st = install.status()
            print(f"Claude Code settings: {st['settings']}")
            print(f"hook: {'installed' if st['hook'] else 'not installed'} (UserPromptSubmit: headroom route-hint)")
            for name, state in st["agents"].items():
                print(f"agent {name}: {state}")
            for problem in st["problems"]:
                print(f"router.json problem: {problem}")
            return 0
        plan = install.plan_remove() if action == "remove" else install.plan_install()
        if not plan.changes:
            print("Nothing to change: already " + ("removed." if action == "remove" else "installed."))
            return 0
        print(plan.diff)
        if plan.reformats:
            print("(settings.json will be rewritten in standard JSON layout; its content stays the same. A backup is made first.)")
        if not yes:
            try:
                answer = input(f"{action.capitalize()} these changes? [y/N] ")
            except EOFError:
                answer = ""
            if answer.strip().lower() not in ("y", "yes"):
                print("Nothing changed. Run with --yes to do it without asking.")
                return 0
        done: list[str] = []
        try:
            install.apply(plan, done)
        except OSError as error:
            print(f"Headroom route: could not finish ({type(error).__name__}: {error}).")
            if done:
                print("Done before it stopped:")
                for line in done:
                    print(f"  {line}")
            else:
                print("Nothing was changed.")
            print("settings.json is replaced in one step, so it is either the old file or the new one, never half-written.")
            print("Not done: the rest of the change. Fix the cause (for example a read-only file) and run the command again.")
            return 1
        for line in done:
            print(f"  {line}")
        print("Restart Claude Code so it reads the change. The router only advises: it never switches a model.")
    except install.InstallError as error:
        print(f"Headroom route: {error}")
        return 1
    return 0
