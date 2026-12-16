"""The mod package: a zip of just the mod, with its own installers.

The zip is built from the repository's tracked files, so these tests build it from this
checkout and look inside. The installers are run against a recorder that stands in for
`claude`, in a throwaway home, so nothing is installed for real.
"""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import stat
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from headroom import mod

ROOT = Path(__file__).resolve().parents[1]
TOP = "headroom-mod"


def _load():
    spec = importlib.util.spec_from_file_location("package_mod", ROOT / "scripts" / "package_mod.py")
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


package_mod = _load()


@pytest.fixture(scope="module")
def built(tmp_path_factory) -> Path:
    return package_mod.build(ROOT, tmp_path_factory.mktemp("dist"), allow_dirty=True)


@pytest.fixture(scope="module")
def names(built) -> set[str]:
    with zipfile.ZipFile(built) as z:
        return set(z.namelist())


@pytest.fixture
def unpacked(built, tmp_path) -> Path:
    with zipfile.ZipFile(built) as z:
        z.extractall(tmp_path / "unzipped")
    folder = tmp_path / "unzipped" / TOP
    # zipfile does not restore modes; a person's unzip tool does. Match that.
    for script in folder.glob("*.sh"):
        script.chmod(script.stat().st_mode | stat.S_IXUSR)
    return folder


def _tracked(prefix: str) -> list[str]:
    out = subprocess.run(["git", "ls-files", prefix], cwd=ROOT, capture_output=True, text=True, check=True)
    return [line for line in out.stdout.splitlines() if line]


# --- What is in the zip ---------------------------------------------------------------


def test_the_zip_holds_the_same_mod_files_as_headroom_mod_install(names, tmp_path):
    # Copy the tracked mod, then let `headroom mod install`'s own filter decide what a user gets.
    source = tmp_path / "source"
    for rel in _tracked("mod"):
        (source / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / rel, source / rel)
    shutil.copytree(source / "mod", tmp_path / "installed", ignore=mod._SKIP)
    expected = {f"{TOP}/marketplace/mod/{p.relative_to(tmp_path / 'installed').as_posix()}"
                for p in (tmp_path / "installed").rglob("*") if p.is_file()}

    shipped = {n for n in names if n.startswith(f"{TOP}/marketplace/mod/") and not n.endswith("/")}
    assert shipped == expected
    assert f"{TOP}/marketplace/.claude-plugin/marketplace.json" in names


def test_the_zip_leaves_tests_and_developer_files_behind(names):
    for name in names:
        assert not name.endswith((".test.ts", ".test.tsx")), name
        assert "/design/" not in name, name
        assert not name.endswith(("golden-cases.ts", "sandbox-test.sh", "tsconfig.json", "tsconfig.check.json")), name
        assert not name.endswith(".gitignore"), name


def test_the_zip_has_the_installers_the_readme_and_the_feedback_form(names):
    for part in ("READ-ME-FIRST.md", "FEEDBACK.md", "install.sh", "install.ps1", "uninstall.sh", "uninstall.ps1"):
        assert f"{TOP}/{part}" in names, part


def test_the_feedback_form_is_the_repositorys(built):
    with zipfile.ZipFile(built) as z:
        assert z.read(f"{TOP}/FEEDBACK.md") == (ROOT / "FEEDBACK.md").read_bytes()


def test_the_zip_carries_nothing_but_the_package(names):
    allowed = (f"{TOP}/marketplace/", f"{TOP}/READ-ME-FIRST.md", f"{TOP}/FEEDBACK.md",
               f"{TOP}/install.sh", f"{TOP}/install.ps1", f"{TOP}/uninstall.sh", f"{TOP}/uninstall.ps1")
    for name in names:
        assert name.startswith(allowed), name


def test_the_shell_scripts_are_executable_once_unzipped(built):
    with zipfile.ZipFile(built) as z:
        for name in ("install.sh", "uninstall.sh"):
            mode = z.getinfo(f"{TOP}/{name}").external_attr >> 16
            assert mode & stat.S_IXUSR, name


def test_two_builds_of_the_same_files_are_identical(tmp_path):
    first = package_mod.build(ROOT, tmp_path / "a", allow_dirty=True)
    second = package_mod.build(ROOT, tmp_path / "b", allow_dirty=True)
    assert first.read_bytes() == second.read_bytes()


# --- Which build it is ----------------------------------------------------------------


def test_a_build_before_rules_version_3_says_so(tmp_path, monkeypatch):
    monkeypatch.setattr(package_mod, "rules_version", lambda root: 2)
    built = package_mod.build(ROOT, tmp_path, allow_dirty=True)
    assert built.name.endswith("-test.zip")
    with zipfile.ZipFile(built) as z:
        readme = z.read(f"{TOP}/READ-ME-FIRST.md").decode()
    assert "test build" in readme.lower()
    assert "rules version 2" in readme


def test_a_build_on_rules_version_3_is_the_one_to_share(tmp_path, monkeypatch):
    # A build on rules version 3 or later carries no test mark.
    monkeypatch.setattr(package_mod, "rules_version", lambda root: 3)
    built = package_mod.build(ROOT, tmp_path, allow_dirty=True)
    assert "test" not in built.name and "pre-v4" not in built.name
    with zipfile.ZipFile(built) as z:
        readme = z.read(f"{TOP}/READ-ME-FIRST.md").decode()
    assert "test build" not in readme.lower()
    assert "{" not in readme  # every placeholder is filled


def test_the_rules_version_is_read_from_the_rules_the_zip_ships():
    # The zip ships mod/hooks/rules.generated.ts, kept in sync with rules.json by its own test.
    shared = json.loads((ROOT / "src" / "headroom" / "rubric" / "rules.json").read_text())
    assert package_mod.rules_version(ROOT) == shared["version"]


@pytest.fixture
def clone(tmp_path, monkeypatch) -> Path:
    # Under a git hook or in a linked worktree, git passes GIT_DIR and friends down; left set,
    # the `git rm` below would act on the real checkout's index instead of this scratch clone.
    for name in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_PREFIX", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY"):
        monkeypatch.delenv(name, raising=False)
    target = tmp_path / "clone"
    subprocess.run(["git", "clone", "-q", "--local", str(ROOT), str(target)], check=True)
    return target


def test_a_clean_clone_builds_without_being_told_to_ignore_changes(clone, tmp_path):
    assert package_mod.build(clone, tmp_path / "out").is_file()


def test_a_build_refuses_an_uncommitted_mod_change(clone, tmp_path):
    (clone / "mod" / "hooks" / "gate.ts").write_text("// changed\n")
    with pytest.raises(package_mod.PackageError, match="mod/hooks/gate.ts"):
        package_mod.build(clone, tmp_path / "out")


def test_a_build_refuses_a_staged_deletion(clone, tmp_path):
    # A file removed with `git rm` is no longer tracked, but the commit still has it.
    subprocess.run(["git", "rm", "-q", "mod/hooks/topic.ts"], cwd=clone, check=True)
    with pytest.raises(package_mod.PackageError, match="topic.ts"):
        package_mod.build(clone, tmp_path / "out")


def test_line_endings_do_not_depend_on_the_checkout(built):
    with zipfile.ZipFile(built) as z:
        for name in ("install.ps1", "uninstall.ps1"):
            text = z.read(f"{TOP}/{name}")
            assert text.count(b"\r\n") == text.count(b"\n"), name
        for name in ("install.sh", "uninstall.sh"):
            assert b"\r" not in z.read(f"{TOP}/{name}"), name


def test_the_readme_says_what_it_writes_and_how_to_remove_it(built):
    with zipfile.ZipFile(built) as z:
        readme = z.read(f"{TOP}/READ-ME-FIRST.md").decode()
    for needed in ("mod-log", "uninstall.sh", "uninstall.ps1", "FEEDBACK.md", "stays on your computer"):
        assert needed in readme, needed


def test_the_readme_fits_the_desktop_app_as_well_as_the_terminal(built):
    # A desktop-app user sees no live score and gets no held prompt back in the box: without
    # these lines the mod looks broken there.
    with zipfile.ZipFile(built) as z:
        readme = z.read(f"{TOP}/READ-ME-FIRST.md").decode()
    for needed in ("Send anyway", "desktop app", "build request", "!!", "claude-mod", "Extract"):
        assert needed in readme, needed
    assert "never holds the same prompt twice" not in readme


def test_the_scripts_are_plain_ascii(built):
    # Windows PowerShell 5.1 reads a .ps1 without a byte-order mark as the local code page.
    with zipfile.ZipFile(built) as z:
        for name in ("install.sh", "uninstall.sh", "install.ps1", "uninstall.ps1"):
            z.read(f"{TOP}/{name}").decode("ascii")


def test_a_build_refuses_an_uncommitted_change_to_the_packager_or_its_filter(clone, tmp_path):
    with open(clone / "src" / "headroom" / "mod.py", "a") as f:
        f.write("# changed\n")
    with pytest.raises(package_mod.PackageError, match="mod.py"):
        package_mod.build(clone, tmp_path / "out")


# --- The macOS and Linux installers ---------------------------------------------------

posix_only = pytest.mark.skipif(sys.platform == "win32", reason="the .sh installers are for macOS and Linux")


def _fake_claude(bin_dir: Path, log: Path, fail_on: str = "") -> None:
    bin_dir.mkdir(parents=True, exist_ok=True)
    script = bin_dir / "claude"
    script.write_text(
        "#!/bin/sh\n"
        f'printf "%s\\n" "$*" >> "{log}"\n'
        + (f'case "$*" in *"{fail_on}"*) echo "boom" >&2; exit 1;; esac\n' if fail_on else "")
        + "exit 0\n"
    )
    script.chmod(0o755)


def _run(script: Path, home: Path, bin_dir: Path, **env: str) -> subprocess.CompletedProcess[str]:
    environment = {"HOME": str(home), "PATH": f"{bin_dir}:/usr/bin:/bin"}
    environment.update(env)
    return subprocess.run(["sh", str(script)], cwd=script.parent, env=environment,
                          capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=60,
                          # No controlling terminal, as for a person piping the script: it must not wait to ask.
                          start_new_session=True)


@posix_only
def test_install_copies_the_mod_into_the_data_folder_and_registers_it(unpacked, tmp_path):
    home, log = tmp_path / "home", tmp_path / "calls.log"
    home.mkdir()
    _fake_claude(tmp_path / "bin", log)

    result = _run(unpacked / "install.sh", home, tmp_path / "bin", HEADROOM_MOD="yes")

    assert result.returncode == 0, result.stderr
    target = home / ".headroom" / "claude-mod"
    assert (target / ".claude-plugin" / "marketplace.json").is_file()
    assert (target / "mod" / "hooks" / "register.tsx").is_file()
    assert log.read_text().splitlines() == [
        "plugin marketplace remove headroom",
        f"plugin marketplace add {target}",
        "plugin install headroom@headroom --scope user",
    ]


@posix_only
def test_install_honours_headroom_data(unpacked, tmp_path):
    home, log = tmp_path / "home", tmp_path / "calls.log"
    home.mkdir()
    _fake_claude(tmp_path / "bin", log)

    result = _run(unpacked / "install.sh", home, tmp_path / "bin", HEADROOM_MOD="yes",
                  HEADROOM_DATA=str(tmp_path / "elsewhere"))

    assert result.returncode == 0, result.stderr
    assert (tmp_path / "elsewhere" / "claude-mod" / "mod" / "hooks" / "register.tsx").is_file()
    assert not (home / ".headroom").exists()


@posix_only
def test_install_without_an_answer_changes_nothing(unpacked, tmp_path):
    home, log = tmp_path / "home", tmp_path / "calls.log"
    home.mkdir()
    _fake_claude(tmp_path / "bin", log)

    # No terminal to ask on and no HEADROOM_MOD: it must not register a plugin.
    result = _run(unpacked / "install.sh", home, tmp_path / "bin")

    assert result.returncode == 0
    assert not log.exists()
    assert list(home.iterdir()) == []


@posix_only
def test_install_no_changes_nothing(unpacked, tmp_path):
    home, log = tmp_path / "home", tmp_path / "calls.log"
    home.mkdir()
    _fake_claude(tmp_path / "bin", log)

    result = _run(unpacked / "install.sh", home, tmp_path / "bin", HEADROOM_MOD="no")

    assert result.returncode == 0
    assert not log.exists()
    assert list(home.iterdir()) == []


@posix_only
def test_install_without_claude_code_stops_calmly(unpacked, tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    (tmp_path / "empty-bin").mkdir()

    result = _run(unpacked / "install.sh", home, tmp_path / "empty-bin", HEADROOM_MOD="yes")

    assert result.returncode == 1
    assert "Claude Code" in result.stderr
    assert "Traceback" not in result.stderr
    assert list(home.iterdir()) == []


@posix_only
def test_install_that_claude_refuses_says_so_and_fails(unpacked, tmp_path):
    home, log = tmp_path / "home", tmp_path / "calls.log"
    home.mkdir()
    _fake_claude(tmp_path / "bin", log, fail_on="plugin install")

    result = _run(unpacked / "install.sh", home, tmp_path / "bin", HEADROOM_MOD="yes")

    assert result.returncode == 1
    assert "not installed" in result.stderr.lower()
    # Nothing half-done is left: no files, and the registration is taken back.
    assert not (home / ".headroom").exists()
    assert log.read_text().splitlines()[-1] == "plugin marketplace remove headroom"


@posix_only
def test_uninstall_removes_the_mod_and_with_yes_its_log(unpacked, tmp_path):
    home, log = tmp_path / "home", tmp_path / "calls.log"
    home.mkdir()
    _fake_claude(tmp_path / "bin", log)
    assert _run(unpacked / "install.sh", home, tmp_path / "bin", HEADROOM_MOD="yes").returncode == 0
    (home / ".headroom" / "mod-log").mkdir()
    (home / ".headroom" / "mod-log" / "s1.jsonl").write_text("{}\n")
    log.unlink()

    result = _run(unpacked / "uninstall.sh", home, tmp_path / "bin", HEADROOM_DELETE_LOG="yes")

    assert result.returncode == 0, result.stderr
    assert log.read_text().splitlines() == [
        "plugin uninstall headroom@headroom",
        "plugin marketplace remove headroom",
    ]
    # Nothing is left behind.
    assert list(home.iterdir()) == []


def _cache_copy(home: Path, orphaned: bool) -> Path:
    copy = home / ".claude" / "plugins" / "cache" / "headroom" / "headroom" / "0.1.0"
    (copy / "hooks").mkdir(parents=True)
    (copy / "hooks" / "register.tsx").write_text("// mod")
    if orphaned:
        (copy / ".orphaned_at").write_text("1")
    return copy.parents[1]


@posix_only
def test_uninstall_clears_the_copy_claude_code_marked_orphaned(unpacked, tmp_path):
    # `claude plugin uninstall` keeps the mod's cached copy, marked .orphaned_at, to clear later.
    home, log = tmp_path / "home", tmp_path / "calls.log"
    home.mkdir()
    _fake_claude(tmp_path / "bin", log)
    cache = _cache_copy(home, orphaned=True)

    result = _run(unpacked / "uninstall.sh", home, tmp_path / "bin")

    assert result.returncode == 0, result.stderr
    assert not cache.exists()


@posix_only
def test_uninstall_keeps_a_cached_copy_claude_code_still_uses(unpacked, tmp_path):
    home, log = tmp_path / "home", tmp_path / "calls.log"
    home.mkdir()
    _fake_claude(tmp_path / "bin", log)
    cache = _cache_copy(home, orphaned=False)

    result = _run(unpacked / "uninstall.sh", home, tmp_path / "bin")

    assert result.returncode == 0, result.stderr
    assert (cache / "headroom" / "0.1.0" / "hooks" / "register.tsx").is_file()


@posix_only
def test_uninstall_finds_the_cache_under_claude_config_dir(unpacked, tmp_path):
    home, log = tmp_path / "home", tmp_path / "calls.log"
    home.mkdir()
    _fake_claude(tmp_path / "bin", log)
    cache = _cache_copy(tmp_path / "config-parent", orphaned=True)

    result = _run(unpacked / "uninstall.sh", home, tmp_path / "bin",
                  CLAUDE_CONFIG_DIR=str(tmp_path / "config-parent" / ".claude"))

    assert result.returncode == 0, result.stderr
    assert not cache.exists()


@posix_only
def test_uninstall_without_claude_changes_nothing_and_says_how(unpacked, tmp_path):
    # Deleting the files while Claude Code still lists the mod leaves it "failed to load".
    home, log = tmp_path / "home", tmp_path / "calls.log"
    home.mkdir()
    _fake_claude(tmp_path / "bin", log)
    assert _run(unpacked / "install.sh", home, tmp_path / "bin", HEADROOM_MOD="yes").returncode == 0
    (tmp_path / "empty-bin").mkdir()

    result = _run(unpacked / "uninstall.sh", home, tmp_path / "empty-bin")

    assert result.returncode == 1
    assert "/plugin" in result.stderr
    assert (home / ".headroom" / "claude-mod" / "mod" / "hooks" / "register.tsx").is_file()


@posix_only
def test_install_names_the_command_line_tool_when_claude_is_missing(unpacked, tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    (tmp_path / "empty-bin").mkdir()
    result = _run(unpacked / "install.sh", home, tmp_path / "empty-bin", HEADROOM_MOD="yes")
    assert "command-line" in result.stderr


@posix_only
def test_uninstall_keeps_the_log_unless_asked(unpacked, tmp_path):
    home, log = tmp_path / "home", tmp_path / "calls.log"
    home.mkdir()
    _fake_claude(tmp_path / "bin", log)
    assert _run(unpacked / "install.sh", home, tmp_path / "bin", HEADROOM_MOD="yes").returncode == 0
    (home / ".headroom" / "mod-log").mkdir()
    (home / ".headroom" / "mod-log" / "s1.jsonl").write_text("{}\n")

    result = _run(unpacked / "uninstall.sh", home, tmp_path / "bin")

    assert result.returncode == 0, result.stderr
    assert not (home / ".headroom" / "claude-mod").exists()
    assert (home / ".headroom" / "mod-log" / "s1.jsonl").is_file()


@posix_only
def test_uninstall_leaves_the_headroom_apps_files_alone(unpacked, tmp_path):
    home, log = tmp_path / "home", tmp_path / "calls.log"
    home.mkdir()
    _fake_claude(tmp_path / "bin", log)
    assert _run(unpacked / "install.sh", home, tmp_path / "bin", HEADROOM_MOD="yes").returncode == 0
    (home / ".headroom" / "headroom.db").write_text("app data")

    result = _run(unpacked / "uninstall.sh", home, tmp_path / "bin", HEADROOM_DELETE_LOG="yes")

    assert result.returncode == 0, result.stderr
    assert (home / ".headroom" / "headroom.db").read_text() == "app data"


# --- The Windows installers -----------------------------------------------------------
# PowerShell is not on the Mac that builds the zip, so these read the scripts. A run on
# Windows installs from the zip for real.


@pytest.mark.parametrize("script", ["install.ps1", "uninstall.ps1"])
def test_the_windows_scripts_run_the_same_claude_commands(unpacked, script):
    text = (unpacked / script).read_text()
    if script == "install.ps1":
        for needed in ("plugin marketplace remove headroom", "plugin marketplace add",
                       "plugin install headroom@headroom --scope user", "HEADROOM_MOD", "USERPROFILE",
                       "HEADROOM_DATA", "claude-mod"):
            assert needed in text.replace("'", "").replace('"', ""), needed
    else:
        for needed in ("plugin uninstall headroom@headroom", "plugin marketplace remove headroom",
                       "HEADROOM_DELETE_LOG", "mod-log", "claude-mod", ".orphaned_at", "CLAUDE_CONFIG_DIR"):
            assert needed in text.replace("'", "").replace('"', ""), needed


@pytest.mark.parametrize("script", ["install.ps1", "uninstall.ps1"])
def test_the_windows_scripts_survive_claudes_error_messages(unpacked, script):
    # In Windows PowerShell 5.1, redirecting a program's error output under
    # $ErrorActionPreference = 'Stop' turns its first line into a fatal error, and
    # `claude plugin marketplace remove` prints one on every first install.
    text = (unpacked / script).read_text()
    assert "*> $null" not in text
    # claude runs only inside one helper, which lets its error output through.
    assert len([line for line in text.splitlines() if "& claude" in line]) == 1
    assert "function Invoke-Claude" in text
    assert "$ErrorActionPreference = 'Continue'" in text


@pytest.mark.parametrize("script", ["install.ps1", "uninstall.ps1"])
def test_the_windows_scripts_show_claudes_messages_as_plain_text(unpacked, script):
    # In 5.1, `2>&1 | Out-String` prints "NativeCommandError" blocks; each line is made a string first.
    text = (unpacked / script).read_text()
    assert 'ForEach-Object { "$_" }' in text


@pytest.mark.parametrize("script", ["install.ps1", "uninstall.ps1"])
def test_the_windows_scripts_stop_calmly_without_claude(unpacked, script):
    text = (unpacked / script).read_text()
    assert "command-line" in text
    if script == "uninstall.ps1":
        assert "/plugin" in text


def test_uninstall_ps1_names_the_log_in_its_question(unpacked):
    # "$log?" reads a variable called "log?"; the question would show no path.
    assert "$log?" not in (unpacked / "uninstall.ps1").read_text()


@pytest.mark.skipif(not os.environ.get("HEADROOM_PS1_TESTS"), reason="set HEADROOM_PS1_TESTS=1 on Windows to run")
def test_install_ps1_installs_and_uninstall_ps1_removes(unpacked, tmp_path):
    # Windows PowerShell 5.1 first: the README's line starts it, and it is the strict one.
    shell = shutil.which("powershell") or shutil.which("pwsh")
    assert shell is not None
    home, log = tmp_path / "home", tmp_path / "calls.log"
    home.mkdir()
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    # Like the real one: "marketplace remove" with nothing to remove complains on stderr and fails.
    (bin_dir / "claude.cmd").write_text(
        f'@echo off\r\necho %* >> "{log}"\r\n'
        'if "%2"=="marketplace" if "%3"=="remove" (echo Failed to remove marketplace: not found 1>&2 & exit /b 1)\r\n'
        'exit /b 0\r\n'
    )
    env = {**os.environ, "USERPROFILE": str(home), "HEADROOM_MOD": "yes", "HEADROOM_DELETE_LOG": "yes",
           "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}"}
    env.pop("HEADROOM_DATA", None)
    env["CLAUDE_CONFIG_DIR"] = str(tmp_path / "claude-config")  # never the developer's own

    for script in ("install.ps1", "uninstall.ps1"):
        result = subprocess.run([shell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(unpacked / script)],
                                env=env, capture_output=True, text=True, timeout=120)
        assert result.returncode == 0, result.stdout + result.stderr
        if script == "install.ps1":
            target = home / ".headroom" / "claude-mod"
            assert (target / "mod" / "hooks" / "register.tsx").is_file()
            assert (target / ".claude-plugin" / "marketplace.json").is_file()
            assert "plugin install headroom@headroom --scope user" in log.read_text()

    assert list(home.iterdir()) == []


# --- The feedback questionnaire -----------------------------------------------------


def test_the_feedback_form_is_about_the_mod_alone():
    # The mod zip holds only the mod, so the form asks nothing about the Headroom app.
    form = (ROOT / "FEEDBACK.md").read_text(encoding="utf-8")
    assert "headroom` command" not in form and "Headroom app installed" not in form
    assert "nudge" not in form.lower()  # nudges need the app's skill catalog
    assert "don't paste your prompts" in form.lower()
    for section in ("Installing", "Holds", "The score", "The panel", "Overall"):
        assert f". {section}" in form


def test_the_google_form_has_the_same_sections_as_the_feedback_form():
    # scripts/feedback_form.gs builds FEEDBACK.md as a Google Form; keep the two in step.
    form = (ROOT / "FEEDBACK.md").read_text(encoding="utf-8")
    path = ROOT / "scripts" / "feedback_form.gs"
    if not path.is_file():
        pytest.skip("the Google Form script is not part of this copy")
    script = path.read_text(encoding="utf-8")
    sections = [line[3:] for line in form.splitlines() if line.startswith("## ")]
    assert len(sections) == 7
    for title in sections:
        assert f"'{title}'" in script
    assert "setCollectEmail(false)" in script  # no names or emails
