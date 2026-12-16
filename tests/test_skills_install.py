"""`headroom skills`: preview, copy, never overwrite the user's own, back up on force."""

import os
from datetime import UTC, datetime
from pathlib import Path

import pytest

from headroom import cli, skills


@pytest.fixture
def source(tmp_path):
    src = tmp_path / "src"
    for name in ("caveman", "handoff"):
        (src / name).mkdir(parents=True)
        (src / name / "SKILL.md").write_text(f"---\nname: {name}\n---\nours\n", encoding="utf-8")
    (src / "nudges.json").write_text("{}", encoding="utf-8")  # not a skill folder: ignored
    return src


def test_plan_changes_nothing_and_names_each_state(tmp_path, source):
    dest = tmp_path / "dest"
    (dest / "caveman").mkdir(parents=True)
    (dest / "caveman" / "SKILL.md").write_text("their own caveman", encoding="utf-8")
    assert {i.name: i.state for i in skills.plan(dest, source)} == {"caveman": "differs", "handoff": "new"}
    assert not (dest / "handoff").exists()


def test_install_copies_new_and_leaves_the_users_own(tmp_path, source):
    dest = tmp_path / "dest"
    (dest / "caveman").mkdir(parents=True)
    (dest / "caveman" / "SKILL.md").write_text("their own caveman", encoding="utf-8")
    done = {i.name: i.done for i in skills.install(dest, source)}
    assert done == {"caveman": "skipped", "handoff": "copied"}
    assert (dest / "caveman" / "SKILL.md").read_text(encoding="utf-8") == "their own caveman"
    assert (dest / "handoff" / "SKILL.md").exists()
    # A second run finds everything in place.
    assert {i.state for i in skills.plan(dest, source)} == {"same", "differs"}


def test_force_moves_theirs_to_a_backup_never_deletes(tmp_path, source):
    dest = tmp_path / "dest"
    (dest / "caveman").mkdir(parents=True)
    (dest / "caveman" / "SKILL.md").write_text("their own caveman", encoding="utf-8")
    when = datetime(2026, 12, 5, 12, 0, 0, tzinfo=UTC)
    done = {i.name: i.done for i in skills.install(dest, source, force=True, now=when)}
    assert done["caveman"] == "replaced"
    assert (dest / "caveman" / "SKILL.md").read_text(encoding="utf-8").endswith("ours\n")
    backup = dest / skills.BACKUP_DIR / "caveman-20261205-120000" / "SKILL.md"
    assert backup.read_text(encoding="utf-8") == "their own caveman"


def test_the_shipped_pack_is_the_agreed_skills():
    assert [i.name for i in skills.plan(skills.default_dest())] == [
        "caveman", "compress-memory", "debug-loop", "done-when", "grill-me", "handoff", "read-lean", "scope-lock",
        "small-task",
    ]


def test_command_previews_by_default_and_asks_before_installing(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(skills, "default_dest", lambda: tmp_path / "dest")
    assert cli.main(["skills"]) == 0
    assert "will be installed" in capsys.readouterr().out
    assert not (tmp_path / "dest").exists()

    monkeypatch.setattr("builtins.input", lambda _: "n")
    assert cli.main(["skills", "install"]) == 0
    assert not (tmp_path / "dest" / "handoff").exists()

    assert cli.main(["skills", "install", "--yes"]) == 0
    assert (tmp_path / "dest" / "handoff" / "SKILL.md").exists()


def test_claude_config_dir_moves_the_skills_folder(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "cfg"))
    assert skills.default_dest() == tmp_path / "cfg" / "skills"
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", "")  # empty counts as unset
    assert skills.default_dest() == Path.home() / ".claude" / "skills"
    monkeypatch.delenv("CLAUDE_CONFIG_DIR")
    assert skills.default_dest() == Path.home() / ".claude" / "skills"


def test_a_file_where_a_skill_goes_is_left_alone_and_backed_up_on_force(tmp_path, source):
    dest = tmp_path / "dest"
    dest.mkdir()
    (dest / "caveman").write_text("a file of theirs", encoding="utf-8")
    assert {i.name: i.state for i in skills.plan(dest, source)}["caveman"] == "differs"
    assert {i.name: i.done for i in skills.install(dest, source)}["caveman"] == "skipped"
    assert (dest / "caveman").read_text(encoding="utf-8") == "a file of theirs"
    when = datetime(2026, 12, 5, 12, 0, 0, tzinfo=UTC)
    assert {i.name: i.done for i in skills.install(dest, source, force=True, now=when)}["caveman"] == "replaced"
    assert (dest / "caveman" / "SKILL.md").exists()
    assert (dest / skills.BACKUP_DIR / "caveman-20261205-120000").read_text(encoding="utf-8") == "a file of theirs"


def _link(target, at):
    try:
        os.symlink(target, at)
    except (OSError, NotImplementedError):
        pytest.skip("this computer does not allow symlinks (Windows without developer mode)")


def test_a_broken_link_where_a_skill_goes_is_not_new(tmp_path, source):
    dest = tmp_path / "dest"
    dest.mkdir()
    _link(tmp_path / "gone", dest / "caveman")
    assert {i.name: i.state for i in skills.plan(dest, source)}["caveman"] == "differs"
    assert {i.name: i.done for i in skills.install(dest, source)}["caveman"] == "skipped"
    assert (dest / "caveman").is_symlink()
    done = {i.name: i.done for i in skills.install(dest, source, force=True, now=datetime(2026, 12, 5, tzinfo=UTC))}
    assert done["caveman"] == "replaced"
    assert (dest / "caveman" / "SKILL.md").exists() and not (dest / "caveman").is_symlink()
    assert (dest / skills.BACKUP_DIR / "caveman-20261205-000000").is_symlink()  # the link itself, moved


def test_a_link_to_the_same_skill_is_same(tmp_path, source):
    dest = tmp_path / "dest"
    dest.mkdir()
    _link(source / "caveman", dest / "caveman")
    assert {i.name: i.state for i in skills.plan(dest, source)}["caveman"] == "same"


def test_the_command_never_says_will_be_installed_for_a_file_in_the_way(tmp_path, monkeypatch, capsys):
    # The installers ask only when the preview says "will be installed".
    dest = tmp_path / "dest"
    dest.mkdir()
    (dest / "caveman").write_text("a file of theirs", encoding="utf-8")
    monkeypatch.setattr(skills, "default_dest", lambda: dest)
    assert cli.main(["skills"]) == 0
    out = capsys.readouterr().out
    assert "caveman: will be installed" not in out and "caveman: you already have" in out
    assert cli.main(["skills", "install", "--yes"]) == 0
    assert (dest / "caveman").read_text(encoding="utf-8") == "a file of theirs"


def test_an_unreadable_skills_folder_is_a_message_not_a_traceback(tmp_path, monkeypatch, capsys):
    blocker = tmp_path / "not-a-folder"
    blocker.write_text("x", encoding="utf-8")
    monkeypatch.setattr(skills, "default_dest", lambda: blocker / "skills")
    assert cli.main(["skills", "install", "--yes"]) == 1
    assert "Headroom skills:" in capsys.readouterr().out


def test_a_skills_folder_that_is_a_file_is_a_message_never_will_be_installed(tmp_path, monkeypatch, capsys):
    dest = tmp_path / "skills"
    dest.write_text("not a folder", encoding="utf-8")
    monkeypatch.setattr(skills, "default_dest", lambda: dest)
    assert cli.main(["skills"]) == 1
    out = capsys.readouterr().out
    assert "will be installed" not in out and "is not a folder" in out
    broken = tmp_path / "broken-skills"
    _link(tmp_path / "gone", broken)
    with pytest.raises(skills.SkillsError):
        skills.plan(broken)
