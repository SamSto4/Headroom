"""`headroom route install | remove | status`: wire the router into Claude Code.

Two things go into the Claude Code folder (`CLAUDE_CONFIG_DIR`, else the platform's):

- a UserPromptSubmit command hook (`headroom route-hint`) in `settings.json`, and
- three tier agent files, `agents/headroom-small|medium|large.md`, each pinning its own
  model and effort (from the router config, so `router.json` and the files agree).

Rules: nothing is written before the user has seen the diff and agreed; the
old `settings.json` is backed up first; running it twice changes nothing; `remove` takes out
exactly what `install` put in and never touches another entry; an agent file that does not
carry Headroom's marker is someone else's and is left alone. No OS-specific code.
"""

from __future__ import annotations

import difflib
import json
import os
import re
import sys
import tempfile
from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import Path

from headroom.router import config as rconfig

HOOK_ARGS = "-m headroom route-hint"
HOOK_TIMEOUT_SECONDS = 5  # a stuck hook must never stall a prompt
MARKER = "<!-- Managed by Headroom's model router (headroom route install). Remove with: headroom route remove -->"

_TIER_TEXT = {
    "small": (
        "Renames, typo and format fixes, explanations and read-only searches (\"find where X is used\") in one obvious place.",
        "Read, Grep, Glob, Edit, Bash",
    ),
    "medium": ("Ordinary build and fix work: a feature, a bug with a clear symptom, a one-module refactor, with tests.", None),
    "large": (
        "Hard jobs: design, architecture, migrations, security or auth work, concurrency, bugs of unknown cause, changes across many files.",
        None,
    ),
}


class InstallError(Exception):
    """Something stops the install; the message is ready to show."""


@dataclass
class AgentChange:
    name: str
    path: Path
    state: str  # new | same | differs (own file, changed) | foreign (not Headroom's: left alone)
    text: str


@dataclass
class Plan:
    settings_path: Path
    settings_before: str
    settings_after: str
    agents: list[AgentChange] = field(default_factory=list)
    removing: bool = False
    reformats: bool = False  # settings.json will be rewritten in standard JSON layout

    @property
    def settings_changed(self) -> bool:
        return self.settings_before != self.settings_after

    @property
    def changes(self) -> bool:
        if self.removing:
            return self.settings_changed or any(a.state in ("same", "differs") for a in self.agents)
        return self.settings_changed or any(a.state in ("new", "differs") for a in self.agents)

    @property
    def diff(self) -> str:
        lines: list[str] = []
        if self.settings_changed:
            lines += difflib.unified_diff(
                self.settings_before.splitlines(), self.settings_after.splitlines(),
                fromfile=str(self.settings_path), tofile=f"{self.settings_path} (after)", lineterm="",
            )
        for a in self.agents:
            if self.removing and a.state in ("same", "differs"):
                lines.append(f"delete {a.path}")
            elif not self.removing and a.state in ("new", "differs"):
                lines.append(f"{'create' if a.state == 'new' else 'replace (old copy is backed up)'} {a.path}:")
                lines += [f"+ {x}" for x in a.text.splitlines()]
            elif not self.removing and a.state == "foreign":
                lines.append(f"skip {a.path}: a file of yours with this name already exists, left alone")
        return "\n".join(lines)


def claude_dir() -> Path:
    return rconfig.claude_dir()


_DRIVE_PATH = re.compile(r"^[A-Za-z]:[\\/]")
_SHELL_SPECIAL = re.compile(r'(["\\$`])')


def _quote(path: str) -> str:
    """Double-quote a program path for the shell that runs hooks (Git Bash, sh, cmd).

    A Windows path (a drive letter or backslashes) is written with forward slashes: those work in
    all of them and need no escaping. A POSIX path gets backslash, quote, $ and ` escaped.
    """
    if _DRIVE_PATH.match(path) or "\\" in path:
        return '"' + path.replace("\\", "/") + '"'
    return '"' + _SHELL_SPECIAL.sub(r"\\\1", path) + '"'


def hook_command(executable: str | None = None) -> str:
    """The hook's command line: the running Python, then `-m headroom route-hint`.

    Not the bare `headroom` launcher: with Windows App Control the unsigned headroom.exe is blocked
    (see install.ps1) while `python -m headroom` runs.
    """
    return f"{_quote(executable or sys.executable)} {HOOK_ARGS}"


def _read_settings(path: Path) -> tuple[dict, str]:
    if not path.exists():
        return {}, ""
    text = path.read_text(encoding="utf-8")
    if not text.strip():
        return {}, text
    try:
        data = json.loads(text)
    except ValueError as error:
        raise InstallError(f"{path} is not valid JSON ({error}). Fix it first; Headroom did not touch it.") from error
    if not isinstance(data, dict):
        raise InstallError(f"{path} is not a JSON object. Headroom did not touch it.")
    return data, text


def _dump(data: dict) -> str:
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


# the bare launcher (older installs) or any `<python> -m headroom route-hint`, path quoted or not
_OURS = re.compile(r"""^(?:headroom(?:\.exe)?|(?:"[^"]+"|'[^']+'|\S+)\s+-m\s+headroom)\s+route-hint$""")


def _is_ours(entry: object) -> bool:
    return (
        isinstance(entry, dict)
        and entry.get("type") == "command"
        and isinstance(entry.get("command"), str)
        and _OURS.match(entry["command"].strip()) is not None
    )


def _has_hook(data: dict) -> bool:
    groups = (data.get("hooks") or {}).get("UserPromptSubmit") if isinstance(data.get("hooks"), dict) else None
    return isinstance(groups, list) and any(
        isinstance(g, dict) and isinstance(g.get("hooks"), list) and any(_is_ours(h) for h in g["hooks"]) for g in groups
    )


def agent_text(tier: str, cfg: rconfig.Config) -> str:
    t = cfg.tiers[tier]
    summary, tools = _TIER_TEXT[tier]
    head = [
        "---",
        f"name: {t.agent}",
        f"description: Headroom's {tier}-tier helper ({t.model}, {t.effort} effort). {summary} Delegate here when the task fits.",
        f"model: {t.model}",
        f"effort: {t.effort}",
    ]
    if tools:
        head.append(f"tools: {tools}")
    head.append("---")
    escalate = (
        "If the job is bigger than this tier (an unclear root cause, several modules, design, security, concurrency), "
        "stop, commit or change nothing half-done, and reply starting with `ESCALATE:` followed by why it is hard, what you "
        "checked, what you ruled out and your best hypothesis. The main chat re-sends it one tier up."
        if tier != "large"
        else "You are the top tier. If you are stuck, say so plainly and say what you tried."
    )
    body = [
        MARKER,
        "",
        f"You are Headroom's {tier}-tier agent. The prompt you were given is the whole brief: you cannot ask questions mid-task.",
        "Do the task, keep the change small, run the tests if the project has them, and report what you did and what is still open.",
        escalate,
    ]
    return "\n".join(head + body) + "\n"


def _safe_agents(cfg: rconfig.Config) -> rconfig.Config:
    """The config with the packaged agent name for any tier whose own name is not a plain file name."""
    tiers = {
        tier: t if rconfig.valid_agent_name(t.agent) else replace(t, agent=rconfig.default_agent(tier))
        for tier, t in cfg.tiers.items()
    }
    return replace(cfg, tiers=tiers)


def _agent_changes(cfg: rconfig.Config, removing: bool) -> list[AgentChange]:
    cfg = _safe_agents(cfg)
    agents_dir = (claude_dir() / "agents").resolve()
    out = []
    for tier in rconfig.TIERS:
        name = cfg.tiers[tier].agent
        path = claude_dir() / "agents" / f"{name}.md"
        if agents_dir not in path.resolve().parents:
            raise InstallError(f"agent file {path} would be outside {agents_dir}. Headroom did not touch it.")
        text = agent_text(tier, cfg)
        if not path.exists():
            state = "missing" if removing else "new"
        else:
            current = path.read_text(encoding="utf-8", errors="replace")
            if MARKER not in current:
                state = "foreign"
            else:
                state = "same" if current == text else "differs"
        out.append(AgentChange(name, path, state, text))
    return out


def _checked_config() -> rconfig.Config:
    cfg = rconfig.load()
    if cfg.problems:
        raise InstallError("router.json has problems, fix them first: " + "; ".join(cfg.problems))
    return cfg


def plan_install() -> Plan:
    cfg = _checked_config()
    path = claude_dir() / "settings.json"
    data, before = _read_settings(path)
    if not _has_hook(data):
        hooks = data.setdefault("hooks", {})
        if not isinstance(hooks, dict):
            raise InstallError(f"`hooks` in {path} is not an object. Headroom did not touch it.")
        groups = hooks.setdefault("UserPromptSubmit", [])
        if not isinstance(groups, list):
            raise InstallError(f"`hooks.UserPromptSubmit` in {path} is not a list. Headroom did not touch it.")
        groups.append({"hooks": [{"type": "command", "command": hook_command(), "timeout": HOOK_TIMEOUT_SECONDS}]})
        after = _dump(data)
    else:
        after = before
    plan = Plan(path, before, after, _agent_changes(cfg, removing=False))
    plan.reformats = plan.settings_changed and bool(before.strip()) and _dump(_read_settings(path)[0]) != before
    return plan


def plan_remove() -> Plan:
    cfg = rconfig.load()  # a broken router.json must not stop a removal; default names are used for bad tiers
    path = claude_dir() / "settings.json"
    data, before = _read_settings(path)
    after = before
    hooks = data.get("hooks")
    if isinstance(hooks, dict) and isinstance(hooks.get("UserPromptSubmit"), list):
        groups = []
        changed = False
        for g in hooks["UserPromptSubmit"]:
            if isinstance(g, dict) and isinstance(g.get("hooks"), list):
                kept = [h for h in g["hooks"] if not _is_ours(h)]
                if len(kept) != len(g["hooks"]):
                    changed = True
                    if not kept:
                        continue  # the whole group was ours
                    g = {**g, "hooks": kept}
            groups.append(g)
        if changed:
            if groups:
                hooks["UserPromptSubmit"] = groups
            else:
                del hooks["UserPromptSubmit"]
                if not hooks:
                    del data["hooks"]
            after = _dump(data)
    plan = Plan(path, before, after, _agent_changes(cfg, removing=True), removing=True)
    plan.reformats = plan.settings_changed and _dump(_read_settings(path)[0]) != before
    return plan


def _backup(path: Path, stamp: str) -> Path:
    """Copy `path` aside under a free name: an existing backup is never overwritten.

    The owner can always read and write the copy (a read-only original gives a writable backup), and
    nobody else gets more than the original allowed: settings can hold keys, so a private file's
    backup is private too.
    """
    data = path.read_bytes()
    others = path.stat().st_mode & 0o077
    n = 0
    while True:
        target = path.with_name(f"{path.name}.headroom-backup-{stamp}" + (f"-{n}" if n else ""))
        try:
            fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
        except FileExistsError:
            n += 1
            continue
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        try:
            os.chmod(target, 0o600 | others)
        except OSError:
            pass
        return target


def _write_text(path: Path, text: str) -> None:
    """Write `path` via a temp file in the same folder and os.replace, so a crash cannot truncate it.
    A link is written through to the file it points at (a settings file kept in a dotfiles folder),
    never replaced by a plain file."""
    if path.is_symlink():
        path = path.resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        if path.exists():
            try:
                os.chmod(tmp, path.stat().st_mode & 0o777)  # keep the file's permissions
            except OSError:
                pass
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def apply(plan: Plan, done: list[str] | None = None) -> list[str]:
    """Write the plan. The old settings.json and any replaced agent file are copied aside first.

    Installing writes the agent files first and settings.json last, so a hook never points at
    missing agents; removing takes the hook out first and deletes the agents after. Each step is
    appended to `done` as it happens, so a caller that catches an OSError can say how far it got.
    """
    done = [] if done is None else done
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    if plan.settings_changed:
        current = plan.settings_path.read_text(encoding="utf-8") if plan.settings_path.exists() else ""
        if current != plan.settings_before:
            raise InstallError(f"{plan.settings_path} changed after the plan was made. Nothing was written; run the command again.")

    def settings_step() -> None:
        if not plan.settings_changed:
            return
        if plan.settings_path.exists():
            done.append(f"backed up settings to {_backup(plan.settings_path, stamp).name}")
        _write_text(plan.settings_path, plan.settings_after)
        done.append(f"{'removed the hook from' if plan.removing else 'added the hook to'} {plan.settings_path.name}")

    def agents_step() -> None:
        for a in plan.agents:
            if plan.removing:
                if a.state in ("same", "differs"):
                    if a.state == "differs":
                        done.append(f"backed up {_backup(a.path, stamp).name}")
                    a.path.unlink()
                    done.append(f"deleted {a.path.name}")
            elif a.state in ("new", "differs"):
                a.path.parent.mkdir(parents=True, exist_ok=True)
                if a.state == "differs":
                    done.append(f"backed up {_backup(a.path, stamp).name}")
                _write_text(a.path, a.text)
                done.append(f"wrote {a.path.name}")

    if plan.removing:
        settings_step()
        agents_step()
    else:
        agents_step()
        settings_step()
    return done


def status() -> dict:
    cfg = rconfig.load()
    data, _ = _read_settings(claude_dir() / "settings.json")
    agents = {}
    for a in _agent_changes(cfg, removing=False):
        agents[a.name] = {"new": "missing", "same": "installed", "differs": "installed (edited)", "foreign": "a file of yours (not Headroom's)"}[a.state]
    return {"hook": _has_hook(data), "settings": str(claude_dir() / "settings.json"), "agents": agents, "problems": cfg.problems}
