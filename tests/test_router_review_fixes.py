"""Fixes to the router before its first real use.

A long unbroken paste must not stall Enter; a private settings file gets a private backup; a
linked settings file is written through, not replaced; a model named in any phrasing gets no hint.
"""

from __future__ import annotations

import json
import os
import stat
import sys
import time
from pathlib import Path

import pytest

from headroom.router import engine, features, install


@pytest.fixture(autouse=True)
def claude_home(tmp_path, monkeypatch):
    home = tmp_path / "claude-home"
    home.mkdir()
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(home))
    return home


# ── a long unbroken run of letters and digits is scanned once ──

@pytest.mark.parametrize("blob", ["0123456789abcdef" * 2000, "a/b_c-d." * 4000, "x" * 40_000])
def test_a_long_unbroken_paste_is_scored_quickly(blob):
    start = time.perf_counter()
    found = features.extract("please fix this value: " + blob)
    assert time.perf_counter() - start < 1.0  # it took 7.8 s before; the hook's limit is 5 s
    assert found.n_files == 0


def test_file_names_are_still_counted():
    found = features.extract("Rename tmp in src/app/utils.py and tests\\test_utils.py, then update README.md and utils.py")
    assert found.n_files == 4
    assert features.extract("see (config.yaml), 'a.json' and b.toml.").n_files == 3


# ── the backup of a private settings file is private ──

@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no POSIX modes")
@pytest.mark.parametrize(("mode", "expected"), [(0o600, 0o600), (0o400, 0o600), (0o644, 0o644), (0o640, 0o640)])
def test_the_backup_is_no_more_open_than_the_settings_file(claude_home, mode, expected):
    path = claude_home / "settings.json"
    path.write_text(json.dumps({"env": {"MADE_UP_KEY": "not-a-real-key"}}), encoding="utf-8")
    os.chmod(path, mode)
    backup = install._backup(path, "20260309-000000-000000")
    assert stat.S_IMODE(backup.stat().st_mode) == expected
    assert backup.read_bytes() == path.read_bytes()
    os.chmod(path, 0o600)


def test_a_backup_never_overwrites_an_earlier_one(claude_home):
    path = claude_home / "settings.json"
    path.write_text("{}", encoding="utf-8")
    first = install._backup(path, "20260309-000000-000000")
    path.write_text('{"a": 1}', encoding="utf-8")
    second = install._backup(path, "20260309-000000-000000")
    assert first != second and first.read_text(encoding="utf-8") == "{}"


# ── a linked settings file stays a link ──

@pytest.mark.skipif(sys.platform == "win32", reason="making a link needs extra rights on Windows")
def test_a_linked_settings_file_is_written_through(claude_home, tmp_path):
    real = tmp_path / "dotfiles" / "claude-settings.json"
    real.parent.mkdir()
    real.write_text(json.dumps({"model": "sonnet"}), encoding="utf-8")
    link = claude_home / "settings.json"
    link.symlink_to(real)
    install.apply(install.plan_install())
    assert link.is_symlink() and Path(os.readlink(link)) == real
    data = json.loads(real.read_text(encoding="utf-8"))
    assert data["model"] == "sonnet" and "UserPromptSubmit" in data["hooks"]
    install.apply(install.plan_remove())
    assert link.is_symlink()
    assert json.loads(real.read_text(encoding="utf-8")) == {"model": "sonnet"}


# ── a model the user names, in any phrasing, gets no hint ──

@pytest.mark.parametrize("prompt", [
    "Opus, please refactor the payment module in billing.py and add tests for the retry path",
    "Let Opus handle this: migrate the auth tables and update every endpoint that reads them",
    "I want haiku to list every place the logger is created in this repository",
    "Refactor the payment module in billing.py and add tests, Sonnet is fine for it",
])
def test_a_named_model_in_any_phrasing_is_silent(prompt):
    found = features.extract(prompt)
    assert found.named_model
    verdict = engine.decide(prompt)
    assert verdict.level is None and verdict.abstain_reason == "user_named_model"


def test_a_prompt_that_names_no_model_still_gets_a_verdict():
    prompt = "Refactor the payment module in billing.py and add tests for the retry path"
    assert not features.extract(prompt).named_model
    assert engine.decide(prompt).abstain_reason != "user_named_model"
