"""The snapshot file the mod reads (`memory/snapshot.py`): written after every ingest, atomically,
with counts, rates and point names only; a failure to write never fails the ingest."""

import json
import os
from datetime import UTC, datetime, timedelta

import pytest
from test_profile import ALL_BUT, NOW, PROMPT_TEXT, _add

from headroom import cli, ingest, store
from headroom.memory import MIN_TASKS, build_profile, snapshot
from headroom.rubric import RULES

KEYS = {"snapshot_version", "generated_at", "rules_version", "enough_data", "tasks", "weakest", "miss_rate", "projects"}


def _store(data, n, missed="where", now=None):
    """A store in `data` with `n` scored tasks sent at `now` (default: this moment), each missing
    `missed` and, for every third one, `example` too."""
    data.mkdir(parents=True, exist_ok=True)
    conn = store.connect(data / store.DB_NAME)
    when = now or datetime.now(UTC)
    for i in range(n):
        met = [p for p in ALL_BUT[missed] if not (i % 3 == 0 and p == "example")]
        _add(conn, i, (NOW - when).total_seconds() / 86400, met)
    conn.commit()
    conn.close()


def _read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def test_build_snapshot_has_only_the_seven_keys(tmp_path):
    _store(tmp_path, MIN_TASKS, now=NOW)
    conn = store.connect(tmp_path / store.DB_NAME)
    profile = build_profile(conn, NOW)
    conn.close()

    data = snapshot.build_snapshot(profile, RULES.version)
    assert set(data) == KEYS - {"projects"}  # projects only when given
    assert data["snapshot_version"] == snapshot.SNAPSHOT_VERSION == 1
    assert data["generated_at"] == "2026-12-04T12:00:00Z"
    assert (data["rules_version"], data["enough_data"], data["tasks"]) == (RULES.version, True, MIN_TASKS)
    assert data["weakest"] == ["where", "example"]  # most missed first
    assert set(data["miss_rate"]) == set(RULES.points)
    assert data["miss_rate"]["where"] == 1.0
    assert data["miss_rate"]["example"] == round(4 / 10, 3)
    assert data["miss_rate"]["goal"] == 0.0
    assert PROMPT_TEXT not in json.dumps(data)


def test_too_few_tasks_say_so(tmp_path):
    _store(tmp_path, MIN_TASKS - 1, now=NOW)
    conn = store.connect(tmp_path / store.DB_NAME)
    data = snapshot.build_snapshot(build_profile(conn, NOW), RULES.version)
    conn.close()
    assert data["enough_data"] is False
    assert data["tasks"] == MIN_TASKS - 1


def test_write_is_small_sorted_utf8_and_leaves_no_temp_file(tmp_path):
    path = tmp_path / "deeper" / "snapshot.json"
    data = {"weakest": ["where"], "enough_data": True, "snapshot_version": 1, "note": "café"}
    snapshot.write_snapshot(path, data)
    raw = path.read_bytes()
    assert raw.endswith(b"\n") and b"\n" not in raw[:-1]  # one line
    assert "café".encode() in raw  # UTF-8, not escaped
    assert list(json.loads(raw.decode("utf-8"))) == sorted(data)
    assert os.listdir(path.parent) == ["snapshot.json"]

    snapshot.write_snapshot(path, {"snapshot_version": 1})  # replaces the old file
    assert _read(path) == {"snapshot_version": 1}
    assert os.listdir(path.parent) == ["snapshot.json"]


def test_a_failed_write_keeps_the_old_file_and_no_temp_file(tmp_path, monkeypatch):
    path = tmp_path / "snapshot.json"
    snapshot.write_snapshot(path, {"snapshot_version": 1, "tasks": 1})

    def refuse(src, dst):
        raise OSError("disk full")

    monkeypatch.setattr(snapshot.os, "replace", refuse)
    with pytest.raises(OSError):
        snapshot.write_snapshot(path, {"snapshot_version": 1, "tasks": 2})
    assert _read(path) == {"snapshot_version": 1, "tasks": 1}
    assert os.listdir(tmp_path) == ["snapshot.json"]


def test_every_ingest_writes_the_snapshot_to_the_data_folder(tmp_path):
    data = ingest.data_dir()  # HEADROOM_DATA (conftest): the same folder as the store
    _store(data, MIN_TASKS + 2)
    ingest.ingest(tmp_path / "no-logs-here")
    path = data / "snapshot.json"
    first = _read(path)
    assert set(first) == KEYS
    assert (first["enough_data"], first["tasks"], first["weakest"]) == (True, MIN_TASKS + 2, ["where", "example"])

    # More tasks, then another ingest: the snapshot follows.
    conn = store.connect(data / store.DB_NAME)
    for i in range(100, 120):
        _add(conn, i, (NOW - datetime.now(UTC)).total_seconds() / 86400, ALL_BUT["plan"])
    conn.commit()
    conn.close()
    ingest.ingest(tmp_path / "no-logs-here")
    assert _read(path)["tasks"] == MIN_TASKS + 22
    assert _read(path)["weakest"][0] == "plan"

    # A rebuild from the raw copies writes it too (here: an empty store, so too few tasks).
    path.unlink()
    ingest.rebuild()
    assert _read(path)["tasks"] == 0 and _read(path)["enough_data"] is False
    assert PROMPT_TEXT not in path.read_text(encoding="utf-8")


def test_a_snapshot_that_cannot_be_written_never_fails_ingest(tmp_path, monkeypatch):
    data = ingest.data_dir()
    _store(data, 3)
    (data / "snapshot.json").mkdir()  # a folder in the way: the replace fails
    report = ingest.ingest(tmp_path / "no-logs-here")
    assert report.files_seen == 0
    assert (data / "snapshot.json").is_dir()
    assert [p.name for p in data.iterdir() if p.name.startswith(".snapshot-")] == []

    def broken(*args, **kwargs):
        raise RuntimeError("profile could not be built")

    monkeypatch.setattr(snapshot, "build_profile", broken)
    assert ingest.ingest(tmp_path / "no-logs-here").files_seen == 0
    assert snapshot.refresh(data) is False


def test_headroom_ingest_and_profile_write_it_with_the_default_half_life(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("HEADROOM_SOURCE", str(tmp_path / "projects"))
    data = ingest.data_dir()
    _store(data, MIN_TASKS)
    assert cli.main(["ingest"]) == 0
    assert (data / "snapshot.json").exists()
    (data / "snapshot.json").unlink()

    # A task from 30 days ago that missed Plan only: with a 1-day half-life it would weigh
    # nothing, with the default 14 days it still counts. The snapshot always uses 14 days.
    conn = store.connect(data / store.DB_NAME)
    old = datetime.now(UTC) - timedelta(days=30)
    _add(conn, 500, (NOW - old).total_seconds() / 86400, ALL_BUT["plan"])
    conn.commit()
    conn.close()
    capsys.readouterr()
    assert cli.main(["profile", "--json", "--half-life", "1"]) == 0
    printed = json.loads(capsys.readouterr().out)
    written = _read(data / "snapshot.json")
    assert {s["point"]: s["miss_rate"] for s in printed["points"]}["plan"] == 0
    assert written["miss_rate"]["plan"] > 0
    assert "plan" in written["weakest"]


def test_refresh_never_raises(tmp_path):
    blocker = tmp_path / "a-file"
    blocker.write_text("", encoding="utf-8")
    assert snapshot.refresh(blocker / "data") is False  # the data folder cannot even be made


def _project_store(data):
    """Two projects: recipe-app (12 tasks missing where, two chats, one in a worktree) and
    notes (3 tasks missing constraints, newer)."""
    data.mkdir(parents=True, exist_ok=True)
    conn = store.connect(data / store.DB_NAME)
    chats = [("s-a", "/Users/x/recipe-app"), ("s-b", "/Users/x/recipe-app/.claude/worktrees/fix-1"),
             ("s-c", "/Users/x/notes")]
    for sid, cwd in chats:
        conn.execute("INSERT INTO sessions (session_id, cwd) VALUES (?, ?)", (sid, cwd))
    for i in range(12):
        _add(conn, i, 2, ALL_BUT["where"])
        conn.execute("UPDATE prompts SET session_id = ? WHERE uuid = ?", ("s-a" if i < 6 else "s-b", f"u{i}"))
    for i in range(12, 15):
        _add(conn, i, 1, ALL_BUT["constraints"])
        conn.execute("UPDATE prompts SET session_id = 's-c' WHERE uuid = ?", (f"u{i}",))
    conn.commit()
    return conn


def test_projects_count_each_folder_alone_newest_first(tmp_path):
    conn = _project_store(tmp_path)
    projects = snapshot.build_projects(conn, NOW)
    conn.close()

    notes, recipe = projects  # notes has the newest task
    assert notes == {"key": store.project_key("/Users/x/notes"), "tasks": 3, "enough_data": False,
                     "weakest": ["constraints"]}
    # The worktree chat counts toward its repository.
    assert recipe == {"key": store.project_key("/Users/x/recipe-app"), "tasks": 12, "enough_data": True,
                      "weakest": ["where"]}
    text = json.dumps(projects)
    assert PROMPT_TEXT not in text and "recipe" not in text and "/Users" not in text


def test_projects_are_capped_and_refresh_writes_them(tmp_path, monkeypatch):
    conn = _project_store(tmp_path)
    conn.close()
    monkeypatch.setattr(snapshot, "MAX_PROJECTS", 1)

    assert snapshot.refresh(tmp_path, NOW)
    data = _read(tmp_path / snapshot.FILE_NAME)
    assert set(data) == KEYS
    assert [p["key"] for p in data["projects"]] == [store.project_key("/Users/x/notes")]
    assert data["tasks"] == 15  # the top level still counts every project


def test_no_projects_when_chats_have_no_folder(tmp_path):
    _store(tmp_path, MIN_TASKS, now=NOW)  # prompts in chat s1, which has no sessions row
    conn = store.connect(tmp_path / store.DB_NAME)
    assert snapshot.build_projects(conn, NOW) == []
    conn.close()
