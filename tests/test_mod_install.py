"""`headroom mod`: the files it ships and the `claude` commands it runs.
The real `claude` command is replaced by a recorder, so nothing is installed."""

import json
import subprocess
from pathlib import Path

import pytest

from headroom import cli, mod, platform


@pytest.fixture
def fake_claude(monkeypatch, tmp_path):
    calls: list[list[str]] = []
    monkeypatch.setattr(platform, "data_dir", lambda: tmp_path / "data")
    monkeypatch.setattr(mod.shutil, "which", lambda name: "/fake/claude")

    def run(command, **_):
        calls.append(command[1:])
        listing = "headroom@headroom" if ["plugin", "install"] == command[1:3] or any(
            c[:2] == ["plugin", "install"] for c in calls
        ) else ""
        return subprocess.CompletedProcess(command, 0, stdout=listing, stderr="")

    monkeypatch.setattr(mod.subprocess, "run", run)
    return calls


def test_the_shipped_marketplace_lists_the_mod():
    root = mod.bundled_dir()
    listing = json.loads((root / ".claude-plugin" / "marketplace.json").read_text())
    manifest = json.loads((root / "mod" / ".claude-plugin" / "plugin.json").read_text())

    assert listing["name"] == mod.MARKETPLACE
    assert [p["name"] for p in listing["plugins"]] == [manifest["name"]] == ["headroom"]
    assert (root / listing["plugins"][0]["source"] / "hooks" / "hooks.json").is_file()


def test_install_copies_the_mod_and_registers_it(fake_claude):
    folder = mod.install()

    assert folder == mod.installed_dir()
    assert (folder / ".claude-plugin" / "marketplace.json").is_file()
    assert (folder / "mod" / "hooks" / "register.tsx").is_file()
    assert (folder / "mod" / "types" / "index.d.ts").is_file()
    # Tests and design files stay behind.
    assert not list(folder.rglob("*.test.ts*"))
    assert not (folder / "mod" / "components" / "design").exists()
    # The local type-check config is for developers; the installed mod has no use for it.
    assert not (folder / "mod" / "tsconfig.check.json").exists()
    assert fake_claude == [
        ["plugin", "marketplace", "remove", "headroom"],
        ["plugin", "marketplace", "add", str(folder)],
        ["plugin", "install", "headroom@headroom", "--scope", "user"],
    ]


def test_install_twice_replaces_the_files(fake_claude):
    folder = mod.install()
    (folder / "mod" / "stale.txt").write_text("left over")
    mod.install()

    assert not (folder / "mod" / "stale.txt").exists()


def test_uninstall_removes_everything(fake_claude):
    folder = mod.install()
    fake_claude.clear()
    mod.uninstall()

    assert not folder.exists()
    assert fake_claude == [
        ["plugin", "uninstall", "headroom@headroom"],
        ["plugin", "marketplace", "remove", "headroom"],
    ]


def test_without_claude_code_the_command_explains_and_fails(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(platform, "data_dir", lambda: tmp_path / "data")
    monkeypatch.setattr(mod.shutil, "which", lambda name: None)

    assert cli.main(["mod", "install"]) == 1
    assert "Install Claude Code" in capsys.readouterr().out
    assert not (tmp_path / "data").exists()


def test_a_failed_claude_step_is_reported(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(platform, "data_dir", lambda: tmp_path / "data")
    monkeypatch.setattr(mod.shutil, "which", lambda name: "/fake/claude")
    monkeypatch.setattr(
        mod.subprocess,
        "run",
        lambda command, **_: subprocess.CompletedProcess(command, 1, stdout="", stderr="no network"),
    )

    assert cli.main(["mod", "install"]) == 1
    assert "no network" in capsys.readouterr().out


def test_cli_status(fake_claude, capsys):
    assert cli.main(["mod", "status"]) == 0
    assert "Not installed" in capsys.readouterr().out

    assert cli.main(["mod", "install"]) == 0
    assert cli.main(["mod", "status"]) == 0
    assert capsys.readouterr().out.strip().endswith("Installed.")


def test_claude_output_is_read_as_utf8_so_windows_cannot_crash_on_it(monkeypatch):
    seen = {}
    monkeypatch.setattr(mod.shutil, "which", lambda name: "/fake/claude")

    def run(command, **kwargs):
        seen.update(kwargs)
        return subprocess.CompletedProcess(command, 0, stdout="ok", stderr="")

    monkeypatch.setattr(mod.subprocess, "run", run)
    mod._run("list")
    assert seen["encoding"] == "utf-8"
    assert seen["errors"] == "replace"
