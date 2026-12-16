"""The app zip: Headroom's dashboard and its mod in one zip (scripts/package_app.py).

The zip is built from the repository's tracked files, so these tests build it from this checkout and
look inside. The scripts that run on a person's computer are run against recorders that stand in for
`uv`, `headroom` and `claude`, in a throwaway home, so nothing is installed for real. (The real thing,
with the real `claude`, was run in a throwaway home when the zip was made.)
"""

from __future__ import annotations

import importlib.util
import io
import re
import shutil
import stat
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TOP = "headroom-app"


def _load():
    spec = importlib.util.spec_from_file_location("package_app", ROOT / "scripts" / "package_app.py")
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


package_app = _load()

# Building the wheel needs uv, which CI and `uv run` both have. A machine without it skips these.
needs_uv = pytest.mark.skipif(shutil.which("uv") is None, reason="building the wheel needs uv")
posix_only = pytest.mark.skipif(sys.platform == "win32", reason="the .sh scripts are for macOS and Linux")

pytestmark = needs_uv


@pytest.fixture(scope="module")
def built(tmp_path_factory) -> Path:
    return package_app.build(ROOT, tmp_path_factory.mktemp("dist"), allow_dirty=True)


@pytest.fixture(scope="module")
def names(built) -> set[str]:
    with zipfile.ZipFile(built) as z:
        return set(z.namelist())


@pytest.fixture(scope="module")
def wheel(built) -> zipfile.ZipFile:
    with zipfile.ZipFile(built) as z:
        (member,) = [n for n in z.namelist() if n.endswith(".whl")]
        return zipfile.ZipFile(io.BytesIO(z.read(member)))


@pytest.fixture
def unpacked(built, tmp_path) -> Path:
    with zipfile.ZipFile(built) as z:
        z.extractall(tmp_path / "unzipped")
    folder = tmp_path / "unzipped" / TOP
    # zipfile does not restore modes; a person's unzip tool does. Match that.
    for script in [*folder.glob("*.sh"), *(folder / "files").glob("*.sh")]:
        script.chmod(script.stat().st_mode | stat.S_IXUSR)
    return folder


# --- What is in the zip ----------------------------------------------------------------


def test_the_zip_holds_the_readme_the_form_the_scripts_and_one_wheel(names):
    top_level = {n.split("/", 1)[1] for n in names if n.count("/") == 1}
    assert top_level == {"READ-ME-FIRST.md", "FEEDBACK.md", "install.sh", "install.ps1", "uninstall.sh", "uninstall.ps1"}
    files = sorted(n.split("/", 2)[2] for n in names if n.startswith(f"{TOP}/files/"))
    assert [f for f in files if f.endswith(".whl")] == [re.sub(r".*/", "", n) for n in names if n.endswith(".whl")]
    assert len([f for f in files if f.endswith(".whl")]) == 1
    assert {f for f in files if not f.endswith(".whl")} == {
        "install-core.sh", "install-core.ps1", "uninstall-mod.sh", "uninstall-mod.ps1",
    }
    assert all(n.startswith(f"{TOP}/") for n in names), "everything sits under one folder"


def test_the_name_says_which_commit_it_was_built_from(built):
    assert re.fullmatch(r"headroom-app-[0-9a-f]{7,}(-dirty)?\.zip", built.name)


def test_the_wheel_is_the_whole_app_with_its_dashboard(wheel):
    names = set(wheel.namelist())
    for needed in ("headroom/cli.py", "headroom/web/app.py", "headroom/web/server.py", "headroom/mod.py",
                   "headroom/ingest/reader.py"):
        assert needed in names, needed
    assert any(n.startswith("headroom/web/templates/") for n in names), "the dashboard's pages"
    assert any(n.startswith("headroom/web/static/") for n in names), "the dashboard's files"
    entry_points = wheel.read(next(n for n in names if n.endswith("entry_points.txt"))).decode()
    assert "headroom = headroom.cli:main" in entry_points


def test_the_wheel_carries_the_mod_and_skills_headroom_mod_install_copies(wheel):
    names = set(wheel.namelist())
    assert "headroom/_marketplace/.claude-plugin/marketplace.json" in names
    assert any(n.startswith("headroom/_marketplace/mod/hooks/") for n in names)
    assert "headroom/_skills/nudges.json" in names


def test_the_wheel_carries_no_caches_or_developer_files(wheel):
    for name in wheel.namelist():
        assert "__pycache__" not in name and not name.endswith(".pyc"), name
        assert "node_modules" not in name and ".DS_Store" not in name, name
        assert not name.startswith(("tests/", "docs/", "benchmarks/", "ralph/", ".claude/")), name


def test_the_core_installers_are_the_repositorys_own(built):
    # Someone installing from the zip must get exactly what `install.sh` gives anyone else: only the source differs.
    with zipfile.ZipFile(built) as z:
        for source, shipped in (("install.sh", "install-core.sh"), ("install.ps1", "install-core.ps1")):
            expected = (ROOT / source).read_bytes().replace(b"\r\n", b"\n")
            expected = expected.replace(b"\n", b"\r\n") if source.endswith(".ps1") else expected
            assert z.read(f"{TOP}/files/{shipped}") == expected, shipped


def test_the_mods_uninstaller_is_the_mod_zips_own(built):
    with zipfile.ZipFile(built) as z:
        for source, shipped in (("uninstall.sh", "uninstall-mod.sh"), ("uninstall.ps1", "uninstall-mod.ps1")):
            expected = (ROOT / "scripts" / "friend-package" / source).read_bytes().replace(b"\r\n", b"\n")
            expected = expected.replace(b"\n", b"\r\n") if source.endswith(".ps1") else expected
            assert z.read(f"{TOP}/files/{shipped}") == expected, shipped


def test_the_feedback_form_is_the_repositorys(built):
    with zipfile.ZipFile(built) as z:
        assert z.read(f"{TOP}/FEEDBACK.md") == (ROOT / "FEEDBACK.md").read_bytes()


def test_line_endings_do_not_depend_on_the_checkout(built):
    with zipfile.ZipFile(built) as z:
        for name in z.namelist():
            if name.endswith(".sh"):
                assert b"\r" not in z.read(name), name
            if name.endswith(".ps1"):
                data = z.read(name)
                assert b"\n" not in data.replace(b"\r\n", b""), name


def test_the_scripts_are_plain_ascii(built):
    # Windows PowerShell 5.1 reads a .ps1 without a byte-order mark as the local code page.
    with zipfile.ZipFile(built) as z:
        for name in ("install.sh", "uninstall.sh", "install.ps1", "uninstall.ps1"):
            z.read(f"{TOP}/{name}").decode("ascii")


def test_the_shell_scripts_are_executable_once_unzipped(built):
    with zipfile.ZipFile(built) as z:
        for info in z.infolist():
            if info.filename.endswith(".sh"):
                assert (info.external_attr >> 16) & stat.S_IXUSR, info.filename


def test_two_builds_of_the_same_files_are_identical(tmp_path):
    first = package_app.build(ROOT, tmp_path / "a", allow_dirty=True)
    second = package_app.build(ROOT, tmp_path / "b", allow_dirty=True)
    assert first.read_bytes() == second.read_bytes()


# --- The readme ------------------------------------------------------------------------


def _readme(built) -> str:
    with zipfile.ZipFile(built) as z:
        return z.read(f"{TOP}/READ-ME-FIRST.md").decode()


def test_the_readme_names_the_build_and_leaves_no_blank_to_fill(built):
    readme = _readme(built)
    commit = built.name.removeprefix("headroom-app-").removesuffix(".zip")
    assert f"Build {commit}" in readme
    assert f"rules version {package_app.rules_version(ROOT)}" in readme
    assert "{" not in readme


def test_the_readme_only_names_files_the_zip_has(built, names):
    readme = _readme(built)
    for name in set(re.findall(r"`((?:un)?install\.(?:sh|ps1)|FEEDBACK\.md)`", readme)):
        assert f"{TOP}/{name}" in names, name


def test_the_readme_says_what_it_keeps_and_how_to_remove_it(built):
    readme = _readme(built)
    # The app keeps the text of the prompts it reads from Claude Code's logs; the mod's log does not.
    # The reader has to be told both, in plain words.
    for needed in ("~/.headroom", "~/.claude/projects", "your prompts' text", "mod-log", "never your prompt text",
                   "uninstall.sh", "uninstall.ps1", "nothing is sent anywhere", "Extract All", "only your computer"):
        assert needed in readme, needed


def test_the_readme_says_what_the_first_five_minutes_look_like(built):
    # Right after Install, what a
    # new user should see (the Headroom line, a weak request held once, "No data yet" until a few
    # tasks are in) and the first thing to try. The words are the app's: chat, never "session".
    readme = _readme(built)
    sections = re.findall(r"^## (.+)$", readme, flags=re.MULTILINE)
    assert "Your first five minutes" in sections
    assert sections.index("Your first five minutes") == sections.index("Install") + 1
    first = readme.split("## Your first five minutes", 1)[1].split("\n## ", 1)[0]
    for needed in ("Headroom", "above the prompt box", "holds it once", "`headroom`", "No data yet", "Plan and write"):
        assert needed in first, needed
    assert not re.search(r"\bsessions?\b", first, re.IGNORECASE)


def test_the_readme_does_not_promise_what_main_does_not_have(built):
    # The zip's readme says nothing about the model router.
    assert "router" not in _readme(built).lower()


# --- A zip must match a commit ---------------------------------------------------------


@pytest.fixture
def clone(tmp_path, monkeypatch) -> Path:
    # Under a git hook or in a linked worktree, git passes GIT_DIR and friends down; left set,
    # the git commands below would act on the real checkout's index instead of this scratch clone.
    for name in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_PREFIX", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY"):
        monkeypatch.delenv(name, raising=False)
    target = tmp_path / "clone"
    subprocess.run(["git", "clone", "-q", "--local", str(ROOT), str(target)], check=True)
    return target


def test_a_clean_clone_builds_without_being_told_to_ignore_changes(clone, tmp_path):
    assert package_app.build(clone, tmp_path / "out").is_file()


def test_a_build_refuses_an_uncommitted_change_to_the_app(clone, tmp_path):
    with open(clone / "src" / "headroom" / "web" / "app.py", "a") as f:
        f.write("# changed\n")
    with pytest.raises(package_app.PackageError, match="web/app.py"):
        package_app.build(clone, tmp_path / "out")


def test_a_build_refuses_an_uncommitted_change_to_the_scripts_it_ships(clone, tmp_path):
    for path in ("scripts/friend-package-app/uninstall.sh", "install.sh", "scripts/friend-package/uninstall.sh"):
        with open(clone / path, "a") as f:
            f.write("# changed\n")
        with pytest.raises(package_app.PackageError, match=re.escape(path)):
            package_app.build(clone, tmp_path / "out")
        subprocess.run(["git", "checkout", "-q", "--", path], cwd=clone, check=True)


def test_a_build_refuses_a_script_git_does_not_know(clone, tmp_path):
    # `git status` ignores files that were never added, but the zip would still ship them.
    subprocess.run(["git", "rm", "-q", "--cached", "scripts/friend-package-app/install.sh"], cwd=clone, check=True)
    with pytest.raises(package_app.PackageError, match="friend-package-app/install.sh"):
        package_app.build(clone, tmp_path / "out")


# --- The macOS and Linux scripts -------------------------------------------------------


def _bin(path: Path, name: str, body: str) -> None:
    path.mkdir(parents=True, exist_ok=True)
    script = path / name
    script.write_text("#!/bin/sh\n" + body)
    script.chmod(0o755)


def _run(script: Path, home: Path, bin_dir: Path, **env: str) -> subprocess.CompletedProcess[str]:
    environment = {"HOME": str(home), "PATH": f"{bin_dir}:/usr/bin:/bin"}
    environment.update(env)
    return subprocess.run(["sh", str(script)], cwd=script.parent, env=environment,
                          capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=60,
                          # No controlling terminal, as for a person piping the script: it must not wait to ask.
                          start_new_session=True)


@posix_only
def test_install_points_headrooms_own_installer_at_the_wheel_in_the_zip(unpacked, tmp_path):
    # A stand-in for the real installer, which would install uv and Python: it reports what it was given.
    (unpacked / "files" / "install-core.sh").write_text('#!/bin/sh\nprintf "%s\\n" "$HEADROOM_SOURCE"\n')
    result = _run(unpacked / "install.sh", tmp_path / "home", tmp_path / "bin", HEADROOM_SOURCE="/somewhere/else")
    assert result.returncode == 0, result.stderr
    (wheel,) = (unpacked / "files").glob("headroom-*.whl")
    assert result.stdout.strip() == str(wheel), "it installs the wheel in the zip, not what the environment says"


@posix_only
def test_install_stops_with_a_plain_message_when_the_files_folder_is_missing(unpacked, tmp_path):
    shutil.rmtree(unpacked / "files")
    result = _run(unpacked / "install.sh", tmp_path / "home", tmp_path / "bin")
    assert result.returncode == 1
    assert "'files' folder is missing" in result.stderr and "Unzip the whole package" in result.stderr


def _uninstall_setup(tmp_path: Path, claude: bool = True) -> tuple[Path, Path, Path]:
    """A home with Headroom's data and fake tools that write each call to one log, in order."""
    home, bin_dir, log = tmp_path / "home", tmp_path / "bin", tmp_path / "calls.log"
    data = home / ".headroom"
    (data / "claude-mod" / "mod").mkdir(parents=True)
    (data / "mod-log").mkdir()
    (data / "headroom.db").write_text("scores")
    _bin(bin_dir, "headroom", f'printf "headroom %s\\n" "$*" >> "{log}"\ncase "$*" in "mod status") echo "Installed.";; esac\n')
    _bin(bin_dir, "uv", f'printf "uv %s\\n" "$*" >> "{log}"\ncase "$*" in "tool dir --bin") echo "{bin_dir}";; '
                        f'"tool list") printf "headroom v0.0.1\\n- headroom\\n";; esac\n')
    if claude:
        _bin(bin_dir, "claude", f'printf "claude %s\\n" "$*" >> "{log}"\n')
    return home, bin_dir, log


@posix_only
def test_uninstall_stops_the_app_then_removes_the_mod_then_the_command_and_keeps_the_data(unpacked, tmp_path):
    home, bin_dir, log = _uninstall_setup(tmp_path)
    result = _run(unpacked / "uninstall.sh", home, bin_dir)
    assert result.returncode == 0, result.stderr
    calls = log.read_text().splitlines()
    order = [calls.index(c) for c in ("headroom stop", "claude plugin uninstall headroom@headroom", "uv tool uninstall headroom")]
    assert order == sorted(order), calls
    assert not (home / ".headroom" / "claude-mod").exists(), "the mod's files go"
    assert (home / ".headroom" / "headroom.db").exists(), "without an answer, the data stays"
    assert (home / ".headroom" / "mod-log").exists()
    assert "Kept" in result.stdout


@posix_only
def test_uninstall_with_yes_deletes_the_data_folder_and_nothing_outside_it(unpacked, tmp_path):
    home, bin_dir, _ = _uninstall_setup(tmp_path)
    (home / ".claude").mkdir()
    (home / ".claude" / "keep.txt").write_text("Claude Code's own")
    (home / ".headroom-notes").write_text("a neighbour with a similar name")
    result = _run(unpacked / "uninstall.sh", home, bin_dir, HEADROOM_DELETE_DATA="yes")
    assert result.returncode == 0, result.stderr
    assert not (home / ".headroom").exists()
    assert (home / ".claude" / "keep.txt").exists() and (home / ".headroom-notes").exists()


@posix_only
def test_uninstall_with_no_keeps_the_data(unpacked, tmp_path):
    home, bin_dir, _ = _uninstall_setup(tmp_path)
    assert _run(unpacked / "uninstall.sh", home, bin_dir, HEADROOM_DELETE_DATA="no").returncode == 0
    assert (home / ".headroom" / "headroom.db").exists()


@posix_only
def test_uninstall_that_cannot_reach_claude_changes_nothing_further(unpacked, tmp_path):
    # Deleting the mod's files while Claude Code still lists it would leave it "failed to load".
    home, bin_dir, log = _uninstall_setup(tmp_path, claude=False)
    result = _run(unpacked / "uninstall.sh", home, bin_dir, HEADROOM_DELETE_DATA="yes")
    assert result.returncode == 1
    assert "uv tool uninstall headroom" not in log.read_text(), "the command stays so it can be run again"
    assert (home / ".headroom" / "claude-mod").exists() and (home / ".headroom" / "headroom.db").exists()
    assert "nothing else was changed" in result.stderr


@posix_only
def test_uninstall_when_nothing_is_installed_says_so_and_succeeds(unpacked, tmp_path):
    home, bin_dir = tmp_path / "home", tmp_path / "bin"
    home.mkdir()
    bin_dir.mkdir()
    result = _run(unpacked / "uninstall.sh", home, bin_dir)
    assert result.returncode == 0, result.stderr
    assert "none to remove" in result.stdout
    assert "was not installed" in result.stdout


# --- The Windows scripts (read here; run on Windows by hand) -----------------------------


def test_the_windows_scripts_take_the_same_steps_as_the_shell_ones(unpacked):
    install = (unpacked / "install.ps1").read_text()
    assert "files\\install-core.ps1" in install and "HEADROOM_SOURCE" in install and "headroom-*.whl" in install
    uninstall = (unpacked / "uninstall.ps1").read_text()
    for step in ("Invoke-Quiet headroom stop", "files\\uninstall-mod.ps1", "uv tool uninstall headroom",
                 "HEADROOM_DELETE_DATA", "HEADROOM_DELETE_LOG"):
        assert step in uninstall, step
    # The scripts that read the data folder are only ever pointed at the one under the user's own profile.
    assert "$env:USERPROFILE" in uninstall
