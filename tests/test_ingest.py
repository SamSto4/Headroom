"""Reading Claude Code's logs into the store must reproduce the answer key (ported from Pompy).

Uses the made-up logs in tests/fixtures/claude_logs. Imports happen inside the fixture, so until
the reader exists each test fails on its own and the rest of the suite still runs.
"""

import importlib
import json
import shutil
import sqlite3
from pathlib import Path

import pytest

LOGS = Path(__file__).parent / "fixtures" / "claude_logs"
EXPECTED = json.loads((LOGS / "expected.json").read_text(encoding="utf-8"))
DB = "headroom.db"


def _ingest():
    return importlib.import_module("headroom.ingest")


@pytest.fixture
def env(tmp_path):
    source = tmp_path / "projects"
    shutil.copytree(LOGS / "projects", source)
    data = tmp_path / "data"
    _ingest().ingest(source, data)
    conn = sqlite3.connect(data / DB)
    conn.row_factory = sqlite3.Row
    yield source, data, conn
    conn.close()


def _rows(conn, sql):
    return [dict(r) for r in conn.execute(sql)]


def _counts(conn, tables):
    return {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in tables}


TABLES = ("prompts", "turns", "agent_turns", "events", "sessions")


def test_keeps_exactly_the_human_prompts(env):
    _, _, conn = env
    prompts = {r["uuid"]: r for r in _rows(conn, "SELECT * FROM prompts")}
    assert set(prompts) == set(EXPECTED["prompts"])
    for uuid, want in EXPECTED["prompts"].items():
        got = prompts[uuid]
        assert got["kind"] == want["kind"], uuid
        if "text" in want:
            assert got["text"] == want["text"], uuid
        if "source" in want:
            assert got["source"] == want["source"], uuid
        assert bool(got["has_paste"]) == want.get("has_paste", False), uuid
        assert bool(got["has_image"]) == want.get("has_image", False), uuid


def test_injected_blocks_are_stripped(env):
    _, _, conn = env
    texts = [r["text"] for r in _rows(conn, "SELECT text FROM prompts")]
    for marker in (
        "<ide_opened_file",
        "<pasted_content",
        "[Image:",
        "<system-reminder",
    ):
        assert not any(marker in t for t in texts), marker
    pasted = conn.execute("SELECT text FROM prompts WHERE uuid='b-u3'").fetchone()[0]
    assert "KeyError" in pasted and pasted.endswith("why does this happen")


def test_sessions(env):
    _, _, conn = env
    sessions = {r["session_id"]: r for r in _rows(conn, "SELECT * FROM sessions")}
    assert set(sessions) == set(EXPECTED["sessions"])
    for sid, want in EXPECTED["sessions"].items():
        for key, value in want.items():
            assert sessions[sid][key] == value, (sid, key)
        assert len(sessions[sid]["project_key"]) == 12


def test_events(env):
    _, _, conn = env
    for sid, want in EXPECTED["events"].items():
        got = dict(
            conn.execute(
                "SELECT kind, COUNT(*) FROM events WHERE session_id=? GROUP BY kind",
                (sid,),
            ).fetchall()
        )
        assert got == want, sid


def test_turns_merge_split_messages(env):
    _, _, conn = env
    turns = {r["message_id"]: r for r in _rows(conn, "SELECT * FROM turns")}
    assert set(turns) == set(EXPECTED["turns"])
    for mid, want in EXPECTED["turns"].items():
        assert turns[mid]["model"] == want["model"], mid
        assert turns[mid]["effort"] == want["effort"], mid
        assert turns[mid]["cache_write_1h_tokens"] == want["cache_write_1h"], mid
        if "output_tokens" in want:
            assert turns[mid]["output_tokens"] == want["output_tokens"], mid


def test_subagent_tokens_are_kept_with_their_chat(env):
    _, _, conn = env
    [row] = _rows(conn, "SELECT * FROM agent_turns")
    assert (row["message_id"], row["session_id"], row["agent_id"]) == (
        "msg_x1",
        "sess-alpha",
        "agent-x1",
    )
    assert row["input_tokens"] + row["output_tokens"] == 208


def test_second_run_adds_nothing(env):
    source, data, _ = env
    report = _ingest().ingest(source, data)
    assert report.files_read == 0
    assert sum(report.new.values()) == 0


def test_reads_only_new_complete_lines(env):
    source, data, conn = env
    transcript = source / "-home-dev-notes-api" / "sess-beta.jsonl"
    new = {
        "type": "user",
        "uuid": "b-new",
        "sessionId": "sess-beta",
        "timestamp": "2026-04-03T09:00:00.000Z",
        "promptSource": "typed",
        "message": {"role": "user", "content": "add tests for pagination"},
    }
    line = json.dumps(new) + "\n"
    with transcript.open("a", encoding="utf-8") as f:
        f.write(line[:20])  # Claude Code is mid-write
    assert sum(_ingest().ingest(source, data).new.values()) == 0
    with transcript.open("a", encoding="utf-8") as f:
        f.write(line[20:])
    assert _ingest().ingest(source, data).new["prompt"] == 1
    assert conn.execute("SELECT text FROM prompts WHERE uuid='b-new'").fetchone()[
        0
    ] == ("add tests for pagination")


def test_raw_copy_survives_cleanup_and_rebuilds(env):
    """Keep raw copies, so history outlives Claude Code's clean-up."""
    source, data, conn = env
    before = _counts(conn, TABLES)
    raw = data / "raw" / "-home-dev-demo-app" / "sess-alpha.jsonl"
    assert (
        raw.read_bytes()
        == (source / "-home-dev-demo-app" / "sess-alpha.jsonl").read_bytes()
    )

    shutil.rmtree(source)  # Claude Code deleted its old logs
    conn.close()
    _ingest().rebuild(data)
    conn2 = sqlite3.connect(data / DB)
    assert _counts(conn2, TABLES) == before
    assert (
        conn2.execute(
            "SELECT subagent_files FROM sessions WHERE session_id='sess-alpha'"
        ).fetchone()[0]
        == 1
    )
    conn2.close()


def test_reingest_after_rebuild_is_safe(env):
    """After a rebuild, a normal run must not re-read files or double-count anything."""
    source, data, conn = env
    before = _counts(conn, TABLES)
    conn.close()
    _ingest().rebuild(data)
    report = _ingest().ingest(source, data)
    assert report.files_read == 0
    conn2 = sqlite3.connect(data / DB)
    assert _counts(conn2, TABLES) == before
    conn2.close()


def test_rereading_a_file_never_double_counts(env):
    """Even a forced full re-read leaves every count unchanged (all writes can repeat safely)."""
    source, data, conn = env
    before = _counts(conn, TABLES)
    conn.execute("DELETE FROM files")
    conn.execute("DELETE FROM agent_files")
    conn.commit()
    _ingest().ingest(source, data)
    assert _counts(conn, TABLES) == before


def test_resumed_session_copies_are_deduplicated(env):
    """A resumed session's file repeats earlier records; only the new ones count."""
    source, data, conn = env
    original = (source / "-home-dev-notes-api" / "sess-beta.jsonl").read_text(
        encoding="utf-8"
    )
    new = {
        "type": "user",
        "uuid": "g-u1",
        "sessionId": "sess-gamma",
        "timestamp": "2026-04-05T10:00:00.000Z",
        "promptSource": "typed",
        "message": {"role": "user", "content": "continue with the pagination tests"},
    }
    resumed = source / "-home-dev-notes-api" / "sess-gamma.jsonl"
    resumed.write_text(
        original.splitlines()[0] + "\n" + json.dumps(new) + "\n", encoding="utf-8"
    )
    before = conn.execute("SELECT COUNT(*) FROM prompts").fetchone()[0]
    report = _ingest().ingest(source, data)
    assert report.new["prompt"] == 1
    assert report.new["duplicate"] == 1
    assert conn.execute("SELECT COUNT(*) FROM prompts").fetchone()[0] == before + 1


def test_claudes_reply_text_is_not_stored(env):
    """Prompts and token numbers only. No reply text, no tool-call list.
    (Rubric scores were added later; of a reply's text only 'ended with a question' is kept.)"""
    _, data, conn = env
    tables = {
        r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
    }
    assert not tables & {
        "replies",
        "tool_uses",
        "excerpts",
        "embeddings",
    }
    conn.close()
    db_bytes = (data / DB).read_bytes()
    for said in ("Which bug do you mean?", "Found 1 login form."):
        assert said.encode() not in db_bytes


def test_windows_folder_gives_the_project_name(tmp_path):
    record = {
        "type": "user",
        "uuid": "w-u1",
        "sessionId": "sess-win",
        "timestamp": "2026-04-06T09:00:00.000Z",
        "cwd": "C:\\Users\\dev\\shop-site",
        "promptSource": "typed",
        "message": {"role": "user", "content": "añade la página de pago"},
    }
    folder = tmp_path / "projects" / "C--Users-dev-shop-site"
    folder.mkdir(parents=True)
    (folder / "sess-win.jsonl").write_text(
        json.dumps(record, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    _ingest().ingest(tmp_path / "projects", tmp_path / "data")
    conn = sqlite3.connect(tmp_path / "data" / DB)
    assert (
        conn.execute("SELECT project_name FROM sessions").fetchone()[0] == "shop-site"
    )
    assert (
        conn.execute("SELECT text FROM prompts").fetchone()[0]
        == "añade la página de pago"
    )
    conn.close()


def test_where_it_reads_and_writes(monkeypatch, tmp_path):
    ingest = _ingest()
    monkeypatch.delenv("HEADROOM_SOURCE", raising=False)
    monkeypatch.delenv("HEADROOM_DATA", raising=False)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    assert ingest.source_dir() == tmp_path / "claude" / "projects"
    monkeypatch.setenv("HEADROOM_SOURCE", str(tmp_path / "logs"))
    monkeypatch.setenv("HEADROOM_DATA", str(tmp_path / "data"))
    assert ingest.source_dir() == tmp_path / "logs"
    assert ingest.data_dir() == tmp_path / "data"


def test_sub_agent_logs_get_raw_copies_too(env):
    """So a rebuild needs nothing from the old store (a change from Pompy)."""
    source, data, _ = env
    name = Path("-home-dev-demo-app", "sess-alpha", "subagents", "agent-x1.jsonl")
    assert (data / "raw" / name).read_bytes() == (source / name).read_bytes()


def test_an_older_store_is_rebuilt_from_the_raw_copies(env):
    source, data, conn = env
    before = _counts(conn, TABLES)
    conn.execute("PRAGMA user_version = 0")  # as if an older Headroom had made it
    conn.commit()
    conn.close()
    shutil.rmtree(source)
    _ingest().ingest(source, data)
    conn2 = sqlite3.connect(data / DB)
    assert _counts(conn2, TABLES) == before
    assert conn2.execute("PRAGMA user_version").fetchone()[0] >= 1
    conn2.close()


def test_damaged_lines_are_skipped_and_counted(tmp_path):
    folder = tmp_path / "projects" / "-home-dev-x"
    folder.mkdir(parents=True)
    good = {"type": "user", "uuid": "x1", "sessionId": "s", "message": {"content": "hello"}}
    (folder / "s.jsonl").write_bytes(b"{not json\n" + json.dumps(good).encode() + b"\n\xff\xfe\n")
    report = _ingest().ingest(tmp_path / "projects", tmp_path / "data")
    assert report.new["prompt"] == 1 and report.bad_lines == 2


def test_no_claude_code_logs_yet_is_fine(tmp_path):
    report = _ingest().ingest(tmp_path / "nothing-here", tmp_path / "data")
    assert report.files_seen == 0 and (tmp_path / "data" / DB).exists()


def test_reading_the_same_lines_twice_never_doubles_the_raw_copy(env):
    """As if two runs read the same new lines at once (the page open in two tabs)."""
    source, data, conn = env
    name = Path("-home-dev-notes-api", "sess-beta.jsonl")
    first_line = len((source / name).read_bytes().splitlines(keepends=True)[0])
    conn.execute("UPDATE files SET offset = ?, size = ?", (first_line, first_line))
    conn.commit()
    _ingest().ingest(source, data)  # re-reads everything after the first line
    assert (data / "raw" / name).read_bytes() == (source / name).read_bytes()
