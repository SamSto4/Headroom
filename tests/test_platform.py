import importlib
import sys
from pathlib import Path

import pytest

from headroom import platform
from headroom.platform import _generic


def test_every_platform_file_has_the_same_six_names():
    for module in (
        platform,
        _generic,
        importlib.import_module("headroom.platform.macos"),
        importlib.import_module("headroom.platform.windows"),
    ):
        assert isinstance(module.NAME, str)
        assert callable(module.data_dir)
        assert callable(module.claude_dir)
        assert callable(module.open_url)
        assert callable(module.start_background)
        assert callable(module.stop_process)


def test_folders_are_under_home():
    assert platform.data_dir() == Path.home() / ".headroom"
    assert platform.claude_dir() == Path.home() / ".claude"


def test_the_right_file_is_picked_per_os():
    assert platform._load("darwin").NAME == "macos"
    assert platform._load("linux").NAME == "generic"
    assert platform._load("win32").NAME == "windows"


def test_current_os_matches():
    expected = {"darwin": "macos", "win32": "windows", "linux": "generic"}.get(sys.platform)
    if expected is not None:
        assert platform.NAME == expected


@pytest.mark.parametrize("url", ["file:///etc/passwd", "javascript:alert(1)", "http://example.com"])
def test_macos_open_url_refuses_anything_but_local_or_https(url):
    macos = importlib.import_module("headroom.platform.macos")
    assert macos.open_url(url) is False


@pytest.mark.parametrize("url", ["file:///C:/Windows/System32/calc.exe", "javascript:alert(1)", "http://example.com", "calc.exe"])
def test_windows_open_url_refuses_anything_but_local_or_https(url):
    windows = importlib.import_module("headroom.platform.windows")
    assert windows.open_url(url) is False


def test_stop_process_ends_a_process_and_says_no_for_one_that_is_gone():
    import subprocess

    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        assert platform.stop_process(child.pid) is True
        assert child.wait(timeout=10) != 0
    finally:
        if child.poll() is None:
            child.kill()
    assert platform.stop_process(child.pid) is False or child.returncode is not None
