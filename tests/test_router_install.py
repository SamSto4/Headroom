"""`headroom route install|remove|status` settings.json hook + three tier agent files.

Every test uses a temp CLAUDE_CONFIG_DIR: the real ~/.claude is never touched.
"""

import json
import os
import sys
from pathlib import Path

import pytest

from headroom import cli
from headroom.router import install

COMMAND = install.hook_command()


@pytest.fixture(autouse=True)
def claude_home(tmp_path, monkeypatch):
    home = tmp_path / "claude-home"
    home.mkdir()
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(home))
    return home


def settings(home: Path) -> dict:
    return json.loads((home / "settings.json").read_text(encoding="utf-8"))


def other_settings() -> dict:
    return {
        "model": "sonnet",
        "permissions": {"allow": ["Bash(git status:*)"]},
        "hooks": {
            "PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "python guard.py"}]}],
            "UserPromptSubmit": [{"hooks": [{"type": "command", "command": "python mine.py"}]}],
        },
    }


def test_plan_shows_a_diff_and_changes_nothing(claude_home, capsys):
    (claude_home / "settings.json").write_text(json.dumps(other_settings(), indent=2) + "\n", encoding="utf-8")
    before = (claude_home / "settings.json").read_text(encoding="utf-8")
    plan = install.plan_install()
    assert plan.changes
    assert json.dumps(COMMAND)[1:-1] in plan.diff and "headroom-large" in plan.diff
    assert (claude_home / "settings.json").read_text(encoding="utf-8") == before
    assert not (claude_home / "agents").exists()


def test_install_adds_hook_and_agents_and_keeps_everything_else(claude_home):
    original = other_settings()
    (claude_home / "settings.json").write_text(json.dumps(original, indent=2), encoding="utf-8")
    install.apply(install.plan_install())
    data = settings(claude_home)
    assert data["model"] == "sonnet" and data["permissions"] == original["permissions"]
    assert data["hooks"]["PreToolUse"] == original["hooks"]["PreToolUse"]
    groups = data["hooks"]["UserPromptSubmit"]
    assert groups[0] == original["hooks"]["UserPromptSubmit"][0], "his own entry is untouched and still first"
    ours = [h for g in groups for h in g["hooks"] if h["command"] == COMMAND]
    assert len(ours) == 1 and ours[0]["type"] == "command"
    for tier, model, effort in (("small", "haiku", "low"), ("medium", "sonnet", "medium"), ("large", "opus", "high")):
        text = (claude_home / "agents" / f"headroom-{tier}.md").read_text(encoding="utf-8")
        assert text.startswith("---\n") and f"name: headroom-{tier}\n" in text
        assert f"model: {model}\n" in text and f"effort: {effort}\n" in text
        assert install.MARKER in text
    assert "ESCALATE" in (claude_home / "agents" / "headroom-small.md").read_text(encoding="utf-8")
    backups = list(claude_home.glob("settings.json.headroom-backup-*"))
    assert len(backups) == 1 and json.loads(backups[0].read_text(encoding="utf-8")) == original


def test_install_on_a_fresh_machine(claude_home):
    install.apply(install.plan_install())
    assert settings(claude_home)["hooks"]["UserPromptSubmit"][0]["hooks"][0]["command"] == COMMAND
    assert not list(claude_home.glob("settings.json.headroom-backup-*")), "nothing to back up"


def test_install_is_idempotent(claude_home):
    install.apply(install.plan_install())
    first = (claude_home / "settings.json").read_text(encoding="utf-8")
    again = install.plan_install()
    assert not again.changes
    install.apply(again)
    assert (claude_home / "settings.json").read_text(encoding="utf-8") == first
    assert len(list(claude_home.glob("settings.json.headroom-backup-*"))) == 0


def test_remove_takes_out_only_headroom_entries(claude_home):
    (claude_home / "settings.json").write_text(json.dumps(other_settings(), indent=2), encoding="utf-8")
    install.apply(install.plan_install())
    install.apply(install.plan_remove())
    assert settings(claude_home) == other_settings()
    assert not list((claude_home / "agents").glob("headroom-*.md"))
    assert not install.plan_remove().changes


def test_remove_drops_the_empty_containers_it_created(claude_home):
    install.apply(install.plan_install())
    install.apply(install.plan_remove())
    assert settings(claude_home) == {}


def test_a_foreign_agent_file_with_the_same_name_is_never_touched(claude_home):
    agents = claude_home / "agents"
    agents.mkdir()
    mine = agents / "headroom-small.md"
    mine.write_text("---\nname: headroom-small\n---\nmy own agent\n", encoding="utf-8")
    plan = install.plan_install()
    assert any(a.state == "foreign" for a in plan.agents)
    install.apply(plan)
    assert mine.read_text(encoding="utf-8").endswith("my own agent\n")
    assert (agents / "headroom-large.md").exists()
    install.apply(install.plan_remove())
    assert mine.exists(), "remove only deletes files that carry Headroom's marker"


def test_a_changed_own_agent_file_is_backed_up_before_it_is_replaced(claude_home):
    install.apply(install.plan_install())
    path = claude_home / "agents" / "headroom-large.md"
    path.write_text(path.read_text(encoding="utf-8") + "\nuser edit\n", encoding="utf-8")
    plan = install.plan_install()
    assert [a.state for a in plan.agents if a.name == "headroom-large"] == ["differs"]
    install.apply(plan)
    assert "user edit" not in path.read_text(encoding="utf-8")
    assert any("user edit" in b.read_text(encoding="utf-8") for b in (claude_home / "agents").glob("headroom-large.md.headroom-backup-*"))


def test_broken_settings_file_is_refused_and_left_alone(claude_home):
    (claude_home / "settings.json").write_text("{not json", encoding="utf-8")
    with pytest.raises(install.InstallError):
        install.plan_install()
    assert (claude_home / "settings.json").read_text(encoding="utf-8") == "{not json"


def test_status_reports_each_piece(claude_home):
    s = install.status()
    assert s["hook"] is False and s["agents"] == {"headroom-small": "missing", "headroom-medium": "missing", "headroom-large": "missing"}
    install.apply(install.plan_install())
    s = install.status()
    assert s["hook"] is True and set(s["agents"].values()) == {"installed"}


def test_cli_asks_first_and_changes_nothing_on_no(claude_home, monkeypatch, capsys):
    monkeypatch.setattr("builtins.input", lambda prompt="": "n")
    assert cli.main(["route", "install"]) == 0
    out = capsys.readouterr().out
    assert json.dumps(COMMAND)[1:-1] in out and "Nothing changed" in out
    assert not (claude_home / "settings.json").exists()


def test_cli_yes_installs_then_remove_undoes(claude_home, capsys):
    assert cli.main(["route", "install", "--yes"]) == 0
    assert settings(claude_home)["hooks"]["UserPromptSubmit"]
    assert cli.main(["route", "status"]) == 0
    assert "hook: installed" in capsys.readouterr().out
    assert cli.main(["route", "remove", "--yes"]) == 0
    assert settings(claude_home) == {}


def test_cli_route_still_explains_a_prompt_named_like_a_word(capsys):
    assert cli.main(["route", "install the new package and write tests for it"]) == 0
    out = capsys.readouterr().out
    assert "Suggestion" in out or "Silent" in out


# ---- fixes --------------------------------------------------------------------------------

SHARED = {"hooks": {"UserPromptSubmit": [{"hooks": [
    {"type": "command", "command": "python mine.py"},
    {"type": "command", "command": "headroom route-hint"},
]}]}}


def test_remove_filters_our_hook_out_of_a_shared_group_and_writes(claude_home, capsys):
    (claude_home / "settings.json").write_text(json.dumps(SHARED, indent=2) + "\n", encoding="utf-8")
    assert install.status()["hook"] is True
    plan = install.plan_remove()
    assert plan.changes and plan.settings_changed
    install.apply(plan)
    assert settings(claude_home)["hooks"]["UserPromptSubmit"] == [{"hooks": [{"type": "command", "command": "python mine.py"}]}]
    assert install.status()["hook"] is False
    assert not install.plan_remove().changes


def test_cli_remove_from_a_shared_group_does_not_say_already_removed(claude_home, capsys):
    (claude_home / "settings.json").write_text(json.dumps(SHARED, indent=2) + "\n", encoding="utf-8")
    assert cli.main(["route", "remove", "--yes"]) == 0
    assert "Nothing to change" not in capsys.readouterr().out
    assert install.status()["hook"] is False


def test_hook_command_uses_the_running_python_quoted():
    cmd = install.hook_command()
    assert cmd.endswith(" -m headroom route-hint") and cmd.startswith('"')
    assert install.hook_command("C:\\Program Files\\Python 313\\python.exe") == '"C:/Program Files/Python 313/python.exe" -m headroom route-hint'
    assert install.hook_command("/opt/my python/bin/python3") == '"/opt/my python/bin/python3" -m headroom route-hint'
    assert install.hook_command('/x/a"b$c`d/python') == '"/x/a\\"b\\$c\\`d/python" -m headroom route-hint'


def test_install_writes_the_python_launcher(claude_home):
    install.apply(install.plan_install())
    assert settings(claude_home)["hooks"]["UserPromptSubmit"][0]["hooks"][0]["command"] == install.hook_command()
    assert sys.executable.replace("\\", "/") in install.hook_command()


@pytest.mark.parametrize("command", [
    "headroom route-hint",
    '"C:/Program Files/Python 313/python.exe" -m headroom route-hint',
    '"/opt/my python/bin/python3" -m headroom route-hint',
    "python -m headroom route-hint",
    "/usr/bin/python3 -m headroom route-hint",
])
def test_status_and_remove_recognise_every_launcher_form(claude_home, command):
    data = {"hooks": {"UserPromptSubmit": [{"hooks": [{"type": "command", "command": command}]}]}}
    (claude_home / "settings.json").write_text(json.dumps(data), encoding="utf-8")
    assert install.status()["hook"] is True
    assert not install.plan_install().settings_changed, "no second copy is added"
    install.apply(install.plan_remove())
    assert install.status()["hook"] is False and settings(claude_home) == {}


@pytest.mark.parametrize("command", ["headroom route-hint --other", "python mine.py", "python -m headroom route", "echo headroom route-hint"])
def test_other_commands_are_not_ours(claude_home, command):
    data = {"hooks": {"UserPromptSubmit": [{"hooks": [{"type": "command", "command": command}]}]}}
    (claude_home / "settings.json").write_text(json.dumps(data), encoding="utf-8")
    assert install.status()["hook"] is False
    assert not install.plan_remove().settings_changed


def write_router_json(agents: dict):
    cfg = {"tiers": {tier: {"agent": name} for tier, name in agents.items()}}
    folder = Path(os.environ["HEADROOM_DATA"])
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "router.json").write_text(json.dumps(cfg), encoding="utf-8")


def test_remove_ignores_invalid_agent_names_and_uses_the_defaults(claude_home):
    install.apply(install.plan_install())
    write_router_json({"small": "Headroom Small", "medium": "../../outside", "large": "headroom-large\n"})
    plan = install.plan_remove()
    assert {a.path for a in plan.agents} == {claude_home / "agents" / f"headroom-{t}.md" for t in ("small", "medium", "large")}
    install.apply(plan)
    assert not list((claude_home / "agents").glob("headroom-*.md"))
    assert set(install.status()["agents"]) == {"headroom-small", "headroom-medium", "headroom-large"}


def test_agent_paths_must_stay_inside_the_agents_folder(claude_home, monkeypatch):
    from headroom.router import config as rconfig
    bad = rconfig.Config({t: rconfig.Tier("haiku", "low", "../../outside", True) for t in rconfig.TIERS})
    monkeypatch.setattr(install.rconfig, "load", lambda *a, **k: bad)
    plan = install.plan_remove()  # falls back to the defaults, never the escaping name
    assert all((claude_home / "agents") in a.path.parents for a in plan.agents)


def test_a_trailing_newline_is_not_a_valid_agent_name():
    from headroom.router import config as rconfig
    assert rconfig.valid_agent_name("headroom-small")
    assert not rconfig.valid_agent_name("headroom-small\n")
    assert not rconfig.valid_agent_name("../x") and not rconfig.valid_agent_name("Headroom Small")


def test_backups_are_never_overwritten_and_are_writable(claude_home):
    (claude_home / "settings.json").write_text(json.dumps(other_settings()), encoding="utf-8")
    (claude_home / "settings.json").chmod(0o444)
    try:
        install.apply(install.plan_install())
    except OSError:
        pass  # a read-only original may refuse the replace on Windows; the backup is what is checked here
    finally:
        (claude_home / "settings.json").chmod(0o644)
    (backup,) = claude_home.glob("settings.json.headroom-backup-*")
    assert backup.stat().st_mode & 0o200, "the backup is writable even when the original was read-only"
    first = install._backup(claude_home / "settings.json", "fixed")
    second = install._backup(claude_home / "settings.json", "fixed")
    third = install._backup(claude_home / "settings.json", "fixed")
    assert len({first, second, third}) == 3 and all(p.exists() for p in (first, second, third))


def test_backup_stamp_has_microseconds(claude_home):
    (claude_home / "settings.json").write_text(json.dumps(other_settings()), encoding="utf-8")
    install.apply(install.plan_install())
    (backup,) = claude_home.glob("settings.json.headroom-backup-*")
    stamp = backup.name.rsplit("headroom-backup-", 1)[1]
    assert len(stamp.split("-")) == 3 and len(stamp.split("-")[2]) == 6


def test_apply_refuses_when_settings_changed_after_the_plan(claude_home):
    (claude_home / "settings.json").write_text(json.dumps(other_settings()), encoding="utf-8")
    plan = install.plan_install()
    edited = json.dumps({"model": "opus"})
    (claude_home / "settings.json").write_text(edited, encoding="utf-8")
    with pytest.raises(install.InstallError, match="changed"):
        install.apply(plan)
    assert (claude_home / "settings.json").read_text(encoding="utf-8") == edited
    assert not (claude_home / "agents").exists()


def test_apply_refuses_when_settings_appeared_after_the_plan(claude_home):
    plan = install.plan_install()
    (claude_home / "settings.json").write_text("{}", encoding="utf-8")
    with pytest.raises(install.InstallError):
        install.apply(plan)


def test_settings_are_written_through_a_temp_file_and_replace(claude_home, monkeypatch):
    (claude_home / "settings.json").write_text(json.dumps(other_settings()), encoding="utf-8")
    before = (claude_home / "settings.json").read_text(encoding="utf-8")
    seen = {}
    real = install.os.replace

    def spy(src, dst):
        seen["src"], seen["dst"] = Path(src), Path(dst)
        return real(src, dst)

    monkeypatch.setattr(install.os, "replace", spy)
    install.apply(install.plan_install())
    assert seen["dst"] == claude_home / "settings.json" and seen["src"].parent == claude_home and seen["src"] != seen["dst"]
    assert not list(claude_home.glob("*.tmp")) and before != (claude_home / "settings.json").read_text(encoding="utf-8")


def test_a_failed_settings_write_leaves_the_file_untouched_and_no_temp(claude_home, monkeypatch, capsys):
    (claude_home / "settings.json").write_text(json.dumps(other_settings()), encoding="utf-8")
    before = (claude_home / "settings.json").read_text(encoding="utf-8")

    real = install.os.replace

    def denied(src, dst):
        if Path(dst).name == "settings.json":
            raise PermissionError("denied")
        return real(src, dst)

    monkeypatch.setattr(install.os, "replace", denied)
    rc = cli.main(["route", "install", "--yes"])
    out = capsys.readouterr().out
    assert rc == 1 and "Traceback" not in out
    assert "denied" in out and "not" in out.lower()
    assert "headroom-backup" in out, "says the backup that was made"
    assert (claude_home / "settings.json").read_text(encoding="utf-8") == before
    assert not list(claude_home.glob("*.tmp"))
    assert list(claude_home.glob("settings.json.headroom-backup-*")), "the backup exists"
    assert install.status()["hook"] is False


def test_agents_are_written_before_settings_so_the_hook_never_points_at_nothing(claude_home, monkeypatch):
    order = []
    real_replace = install.os.replace

    def replace(src, dst):
        if Path(dst).name == "settings.json":
            order.append("settings")
        return real_replace(src, dst)

    monkeypatch.setattr(install.os, "replace", replace)
    real_write = install._write_text

    def write(path, text):
        order.append(Path(path).name)
        return real_write(path, text)

    monkeypatch.setattr(install, "_write_text", write)
    install.apply(install.plan_install())
    agent_positions = [i for i, n in enumerate(order) if n.startswith("headroom-")]
    assert len(agent_positions) == 3 and order.index("settings") > max(agent_positions)


def test_an_agent_write_failure_means_no_hook(claude_home, capsys):
    (claude_home / "agents").write_text("a file where the folder should be", encoding="utf-8")
    rc = cli.main(["route", "install", "--yes"])
    out = capsys.readouterr().out
    assert rc == 1 and "Traceback" not in out
    assert not (claude_home / "settings.json").exists()


def test_cli_eof_at_the_prompt_counts_as_no(claude_home, monkeypatch, capsys):
    def eof(prompt=""):
        raise EOFError

    monkeypatch.setattr("builtins.input", eof)
    assert cli.main(["route", "install"]) == 0
    assert "Nothing changed" in capsys.readouterr().out
    assert not (claude_home / "settings.json").exists() and not (claude_home / "agents").exists()
