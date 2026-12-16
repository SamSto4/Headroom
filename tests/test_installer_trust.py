"""Privacy gap 4: the installers pin uv's installer and ask before editing the shell start-up file.

install.sh runs here with a stand-in `uv` that only records what it was asked to do, so nothing
is downloaded or installed. install.ps1 gets the same checks by reading it.
"""

import os
import platform
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SH = ROOT / "install.sh"
PS1 = ROOT / "install.ps1"

FAKE_UV = """#!/bin/sh
printf '%s\\n' "$*" >> "$UV_LOG"
case "$1 $2" in
  "tool dir") printf '%s\\n' "$FAKE_BIN" ;;
esac
exit 0
"""

FAKE_HEADROOM = """#!/bin/sh
[ "$1" = "--version" ] && echo "headroom 0.0.1"
exit 0
"""


# install.sh stops on anything but macOS, so its run-through tests only mean something there
# (Windows checks install.ps1 below).  Without this, the test run fails on Windows.
needs_macos = pytest.mark.skipif(platform.system() != "Darwin", reason="install.sh is macOS-only")


def _run_sh(tmp_path, **env_extra):
    tools = tmp_path / "tools"
    tool_bin = tmp_path / "uvbin"  # where `uv tool dir --bin` says headroom is; not on PATH
    tools.mkdir()
    tool_bin.mkdir()
    (tools / "uv").write_text(FAKE_UV)
    (tools / "uv").chmod(0o755)
    (tool_bin / "headroom").write_text(FAKE_HEADROOM)
    (tool_bin / "headroom").chmod(0o755)
    home = tmp_path / "home"
    home.mkdir()
    log = tmp_path / "uv.log"
    env = {
        "PATH": f"{tools}:/usr/bin:/bin",  # no claude, no headroom on PATH
        "HOME": str(home),
        "UV_LOG": str(log),
        "FAKE_BIN": str(tool_bin),
        "HEADROOM_SOURCE": str(ROOT),
        **env_extra,
    }
    # A new session has no terminal, so /dev/tty can't be opened: no one to ask.
    done = subprocess.run(["sh", str(SH)], env=env, capture_output=True, text=True,
                          stdin=subprocess.DEVNULL, start_new_session=True, timeout=60)
    assert done.returncode == 0, done.stderr
    return done.stdout, log.read_text() if log.exists() else ""


@needs_macos
def test_with_no_one_to_ask_the_shell_start_up_file_is_left_alone(tmp_path):
    out, uv_calls = _run_sh(tmp_path)
    assert "update-shell" not in uv_calls
    # Says how to do it yourself, with uv's full path: a uv just installed isn't on PATH in a new terminal.
    assert f"{tmp_path / 'tools' / 'uv'} tool update-shell" in out


@needs_macos
def test_yes_lets_it_edit_the_shell_start_up_file(tmp_path):
    _, uv_calls = _run_sh(tmp_path, HEADROOM_PATH="yes")
    assert "tool update-shell" in uv_calls


@needs_macos
def test_no_leaves_the_shell_start_up_file_alone(tmp_path):
    out, uv_calls = _run_sh(tmp_path, HEADROOM_PATH="No")
    assert "update-shell" not in uv_calls
    assert "uv tool update-shell" in out


@pytest.mark.parametrize("script", [SH, PS1], ids=["sh", "ps1"])
def test_uvs_installer_is_a_pinned_version(script):
    text = script.read_text(encoding="utf-8")
    version = re.search(r"""(?:UV_VERSION|\$UvVersion)\s*=\s*["'](\d+\.\d+\.\d+)["']""", text)
    assert version, "no fixed uv version"
    assert re.search(r"https://astral\.sh/uv/(\$UV_VERSION|\$UvVersion|\$\{UvVersion\})/install\.(sh|ps1)", text)
    assert "https://astral.sh/uv/install." not in text  # the unpinned, always-latest address


@pytest.mark.parametrize("script", [SH, PS1], ids=["sh", "ps1"])
def test_uvs_installer_is_told_not_to_edit_the_path_itself(script):
    # uv's own installer edits the shell start-up file (or the user PATH) unless told not to.
    assert "UV_NO_MODIFY_PATH" in script.read_text(encoding="utf-8")


def test_the_powershell_installer_asks_before_update_shell():
    text = PS1.read_text(encoding="utf-8")
    call = text.index("uv tool update-shell *> $null")  # the call, not the comments
    # The call sits inside the answer check, after the question.
    before = text[:call]
    assert text.count("uv tool update-shell *> $null") == 1
    assert "HEADROOM_PATH" in before
    assert before.rfind("Read-Host") > before.rfind("function Offer-Path") > 0


def test_the_powershell_installer_reads_update_shells_exit_code():
    # Under $ErrorActionPreference = "Stop", PowerShell 5.1 throws on any stderr line from a program,
    # so a try/catch would report "left alone" after uv had changed the PATH.
    body = PS1.read_text(encoding="utf-8")
    body = body[body.index("function Offer-Path"):body.index("function Offer-Mod")]
    assert "$LASTEXITCODE" in body
    assert "'Continue'" in body or '"Continue"' in body


def test_the_powershell_installer_puts_uv_no_modify_path_back():
    # Run through `irm | iex`, the variable would stay set in the user's window.
    text = PS1.read_text(encoding="utf-8")
    assert text.count("UV_NO_MODIFY_PATH") >= 2
    assert re.search(r"finally\s*\{[^}]*UV_NO_MODIFY_PATH", text)


def test_the_powershell_hint_names_uvs_full_path():
    text = PS1.read_text(encoding="utf-8")
    assert "(Get-Command uv" in text[text.index("Your user PATH was left alone") - 400:text.index("Your user PATH was left alone") + 200]
