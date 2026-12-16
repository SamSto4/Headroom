"""Edge cases for the snapshot file the mod reads (`memory/snapshot.py`), beyond test_snapshot.py:
the whole chain from made-up Claude Code logs, odd timestamps, odd data folders, a reader racing
the writer, and folders or files that refuse the write. Synthetic data only."""

import json
import os
import re
import sys
import threading
from datetime import UTC, datetime, timedelta

import pytest
from test_profile import ALL_BUT, NOW, _add

from headroom import ingest, store
from headroom.memory import MIN_TASKS, build_profile, snapshot
from headroom.rubric import RULES
from headroom.rubric.engine import ordered_missing, score

KEYS = {"snapshot_version", "generated_at", "rules_version", "enough_data", "tasks", "weakest", "miss_rate", "projects"}
PROJECT_KEYS = {"key", "tasks", "enough_data", "weakest"}
# Made-up strings that look like secrets: none may ever reach the snapshot.
SECRETS = [
    "sk-ant-api03-FAKEFAKEFAKEFAKEFAKEFAKE0000",
    "AKIAFAKEFAKEFAKE0000",
    "ghp_FAKEfakeFAKEfakeFAKEfakeFAKEfake0000",
    "hunter2-not-a-real-password",
    "fake.person@example.invalid",
]


def _record(n, text, ts):
    """One typed user prompt as Claude Code logs it (made up)."""
    record = {
        "type": "user",
        "uuid": f"edge-u{n}",
        "sessionId": "sess-edge",
        "cwd": "/home/dev/edge-app",
        "promptSource": "typed",
        "message": {"role": "user", "content": text},
    }
    if ts is not ...:
        record["timestamp"] = ts
    return record


def _write_logs(source, records):
    folder = source / "-home-dev-edge-app"
    folder.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps(r, ensure_ascii=False) for r in records]
    (folder / "sess-edge.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")


def _prompts(n):
    """`n` weak task prompts, each carrying a made-up secret."""
    return [f"build me a dashboard for the sales team, use key {SECRETS[i % len(SECRETS)]} #{i}" for i in range(n)]


def _read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _check_shape(data):
    """Only the seven keys; every text in it is a point name or the time it was made."""
    assert set(data) == KEYS
    assert data["snapshot_version"] == 1
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", data["generated_at"])
    assert isinstance(data["enough_data"], bool)
    assert isinstance(data["tasks"], int) and data["tasks"] >= 0
    assert set(data["miss_rate"]) == set(RULES.points)
    assert all(isinstance(r, float | int) and 0 <= r <= 1 for r in data["miss_rate"].values())
    # Most missed first, each once, only points with a rate above 0; ties in rubric priority.
    weakest = data["weakest"]
    assert len(set(weakest)) == len(weakest) and set(weakest) <= set(RULES.points)
    assert set(weakest) == {p for p, r in data["miss_rate"].items() if r > 0}
    keys = [(-data["miss_rate"][p], RULES.priority.index(p)) for p in weakest]
    assert keys == sorted(keys)


def test_a_full_ingest_of_logs_with_secrets_writes_no_prompt_text(tmp_path):
    source, data = tmp_path / "projects", tmp_path / "data"
    now = datetime.now(UTC)
    texts = _prompts(MIN_TASKS + 2)
    _write_logs(source, [
        _record(i, t, (now - timedelta(hours=i)).strftime("%Y-%m-%dT%H:%M:%S.000Z")) for i, t in enumerate(texts)
    ])
    ingest.ingest(source, data)

    raw = (data / "snapshot.json").read_bytes()
    written = json.loads(raw.decode("utf-8"))
    _check_shape(written)
    assert written["enough_data"] is True and written["tasks"] == MIN_TASKS + 2
    assert written["weakest"]  # weak prompts: something is usually missing
    assert written["rules_version"] == RULES.version
    for secret in SECRETS + texts + ["dashboard", "sales team", "edge-app", "sess-edge"]:
        assert secret.encode("utf-8") not in raw
    # Every text in the file is a point name, a key or the time: nothing else to leak.
    strings = re.findall(r'"([^"]*)"', raw.decode("utf-8"))
    project_keys = {p["key"] for p in written["projects"]}
    assert all(re.fullmatch(r"[0-9a-f]{12}", k) for k in project_keys)  # hashes, never folder names
    assert set(strings) <= KEYS | PROJECT_KEYS | project_keys | set(RULES.points) | {written["generated_at"]}


@pytest.mark.parametrize("odd", [
    ...,  # no timestamp at all
    None,
    "",
    "not a time",
    "1733300000",
    1733300000,
    1.5,
    True,
    "9999-12-31T23:59:59Z",  # far in the future
    "0001-01-01T00:00:00Z",  # long ago
    "2026-12-04T12:00:00",  # no time zone
    "2026-12-04T12:00:00+14:00",
    "20261204",
], ids=repr)
def test_odd_timestamps_still_give_a_fresh_snapshot(tmp_path, odd):
    """A snapshot that silently stops being written leaves the mod on a stale order: any task
    time Claude Code might log must still let `refresh` write it."""
    source, data = tmp_path / "projects", tmp_path / "data"
    now = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    texts = _prompts(MIN_TASKS + 1)
    _write_logs(source, [_record(i, t, odd if i == 0 else now) for i, t in enumerate(texts)])
    ingest.ingest(source, data)
    written = _read(data / "snapshot.json")
    _check_shape(written)
    assert written["tasks"] == MIN_TASKS + 1
    assert snapshot.refresh(data) is True


@pytest.mark.parametrize("name", ["dàta ü 数据", "with space & 'quotes'", "emoji-🙂", "dots.and..dots", "#hash%20"])
def test_odd_data_folder_names(tmp_path, monkeypatch, name):
    data = tmp_path / name / ".headroom"
    monkeypatch.setenv("HEADROOM_DATA", str(data))
    assert ingest.data_dir() == data
    data.mkdir(parents=True)
    conn = store.connect(data / store.DB_NAME)
    for i in range(MIN_TASKS):
        _add(conn, i, (NOW - datetime.now(UTC)).total_seconds() / 86400, ALL_BUT["context"])
    conn.commit()
    conn.close()
    ingest.ingest(tmp_path / "no-logs-here")
    written = _read(data / "snapshot.json")
    _check_shape(written)
    assert written["weakest"] == ["context"]
    assert "snapshot.json" in os.listdir(data)
    assert [p for p in os.listdir(data) if p.startswith(".snapshot-")] == []


def test_a_reader_racing_the_writer_never_sees_half_a_file(tmp_path):
    """Written with a temp file and `os.replace`: every read is a whole old or a whole new file."""
    path = tmp_path / "snapshot.json"
    small = {"snapshot_version": 1, "weakest": ["plan"], "tasks": 1}
    # Big enough that a plain write would be caught half done.
    big = {"snapshot_version": 1, "weakest": list(RULES.points), "tasks": 2, "pad": "x" * 200_000}
    snapshot.write_snapshot(path, small)
    done = threading.Event()
    seen, errors = [], []

    def writer():
        try:
            for i in range(150):
                try:
                    snapshot.write_snapshot(path, big if i % 2 else small)
                except PermissionError:  # Windows: replacing a file another handle has open
                    if sys.platform != "win32":
                        raise
        except BaseException as e:  # noqa: BLE001
            errors.append(e)
        finally:
            done.set()

    def reader():
        try:
            while not done.is_set() or len(seen) < 50:
                try:
                    text = path.read_text(encoding="utf-8")
                except PermissionError:
                    if sys.platform != "win32":
                        raise
                    continue
                seen.append(json.loads(text)["tasks"])  # raises on a partial file
        except BaseException as e:  # noqa: BLE001
            errors.append(e)

    w, r = threading.Thread(target=writer), threading.Thread(target=reader)
    w.start()
    r.start()
    w.join(timeout=60)
    r.join(timeout=60)
    assert not w.is_alive() and not r.is_alive()
    assert errors == []
    assert len(seen) >= 50 and set(seen) <= {1, 2}
    assert [p.name for p in tmp_path.iterdir()] == ["snapshot.json"]  # no temp file left


def test_two_ingests_at_once_leave_one_whole_snapshot(tmp_path):
    data = ingest.data_dir()
    data.mkdir(parents=True)
    conn = store.connect(data / store.DB_NAME)
    for i in range(MIN_TASKS):
        _add(conn, i, (NOW - datetime.now(UTC)).total_seconds() / 86400, ALL_BUT["done"])
    conn.commit()
    conn.close()
    errors = []

    def run():
        try:
            ingest.ingest(tmp_path / "no-logs-here")
        except BaseException as e:  # noqa: BLE001
            errors.append(e)

    threads = [threading.Thread(target=run) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)
    assert errors == []
    written = _read(data / "snapshot.json")
    _check_shape(written)
    assert written["weakest"] == ["done"]
    assert [p.name for p in data.iterdir() if p.name.startswith(".snapshot-")] == []


def test_a_refused_temp_file_or_replace_keeps_the_old_snapshot_and_the_ingest(tmp_path, monkeypatch):
    data = ingest.data_dir()
    data.mkdir(parents=True)
    conn = store.connect(data / store.DB_NAME)
    for i in range(MIN_TASKS):
        _add(conn, i, (NOW - datetime.now(UTC)).total_seconds() / 86400, ALL_BUT["where"])
    conn.commit()
    conn.close()
    ingest.ingest(tmp_path / "no-logs-here")
    before = (data / "snapshot.json").read_bytes()

    def refuse(*args, **kwargs):
        raise PermissionError(13, "Permission denied")

    for target, name in ((snapshot.tempfile, "mkstemp"), (snapshot.os, "replace"), (snapshot.os, "fsync")):
        with monkeypatch.context() as m:
            m.setattr(target, name, refuse)
            report = ingest.ingest(tmp_path / "no-logs-here")
            assert report.files_seen == 0
            assert snapshot.refresh(data) is False
        assert (data / "snapshot.json").read_bytes() == before
        assert [p.name for p in data.iterdir() if p.name.startswith(".snapshot-")] == []


@pytest.mark.skipif(sys.platform == "win32" or os.geteuid() == 0, reason="POSIX folder modes; root ignores them")
def test_a_read_only_data_folder_never_raises_and_keeps_the_old_snapshot(tmp_path):
    """(The ingest itself needs a writable folder for its database, before and after snapshots.)"""
    data = ingest.data_dir()
    data.mkdir(parents=True)
    conn = store.connect(data / store.DB_NAME)
    for i in range(MIN_TASKS):
        _add(conn, i, (NOW - datetime.now(UTC)).total_seconds() / 86400, ALL_BUT["plan"])
    conn.commit()
    conn.close()
    ingest.ingest(tmp_path / "no-logs-here")
    before = (data / "snapshot.json").read_bytes()
    mode = data.stat().st_mode
    data.chmod(0o555)  # no new files in the folder: no temp file, so no new snapshot
    try:
        assert snapshot.refresh(data) is False
        with pytest.raises(OSError):
            snapshot.write_snapshot(data / snapshot.FILE_NAME, {"snapshot_version": 1})
    finally:
        data.chmod(mode)
    assert (data / "snapshot.json").read_bytes() == before
    assert [p.name for p in data.iterdir() if p.name.startswith(".snapshot-")] == []


def test_the_snapshot_order_is_the_order_python_names_points_in(tmp_path):
    """What Python writes, used as `usual`, gives each prompt's missing points with the user's
    usual ones first, in the file's order (ties broken by rubric priority)."""
    conn = store.connect(tmp_path / store.DB_NAME)
    # Every task misses `example`; half miss `plan`, half `constraints` (a tie); none miss goal.
    for i in range(MIN_TASKS * 2):
        met = [p for p in ALL_BUT["example"] if p != ("plan" if i % 2 else "constraints")]
        _add(conn, i, 0, met)
    data = snapshot.build_snapshot(build_profile(conn, NOW), RULES.version)
    conn.close()
    tie = sorted(["plan", "constraints"], key=RULES.priority.index)
    assert data["weakest"] == ["example", *tie]

    result = score("Let's make a web page.")
    order = ordered_missing(result, data["weakest"])
    assert sorted(order) == sorted(result.missing)  # the same points, only reordered
    assert order[:3] == [p for p in data["weakest"] if p in result.missing]
    assert order[3:] == [p for p in result.missing if p not in data["weakest"]]
