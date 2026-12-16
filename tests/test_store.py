"""The store on its own: tables, repeat-safe writes, project names, rebuild version."""

import sqlite3

import pytest

from headroom import store
from headroom.ingest.parse import Event, Prompt, SessionInfo, Turn


@pytest.fixture
def conn(tmp_path):
    c = store.connect(tmp_path / "data" / store.DB_NAME)
    yield c
    c.close()


def _turn(**counts):
    return Turn("m1", "s1", "2026-04-01T10:00:00Z", "m", None, **counts)


def test_creates_only_the_agreed_tables(conn):
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert tables == {
        "sessions",
        "prompts",
        "turns",
        "agent_turns",
        "agent_files",
        "events",
        "limit_hits",
        "files",
        "prompt_scores",
    }


def test_a_new_store_needs_no_rebuild_and_an_older_one_does(tmp_path, conn):
    assert not store.needs_rebuild(conn)
    old = sqlite3.connect(tmp_path / "old.db")
    old.execute("CREATE TABLE prompts (id INTEGER)")
    old.execute("PRAGMA user_version = 0")
    old.commit()
    old.close()
    reopened = store.connect(tmp_path / "old.db")
    assert store.needs_rebuild(reopened)
    reopened.close()


def test_one_reply_written_twice_keeps_the_largest_counts(conn):
    store.save(conn, _turn(input_tokens=5, output_tokens=40, cache_write_1h_tokens=0))
    store.save(conn, _turn(input_tokens=5, output_tokens=85, cache_write_1h_tokens=900))
    store.save(conn, _turn(input_tokens=5, output_tokens=85, cache_write_1h_tokens=900))
    [row] = conn.execute("SELECT * FROM turns").fetchall()
    assert (row["output_tokens"], row["cache_write_1h_tokens"]) == (85, 900)


def test_a_repeated_prompt_or_event_is_a_duplicate(conn):
    prompt = Prompt("u1", "s1", "2026-04-01T10:00:00Z", "typed", "typed", "hi", "hi")
    assert store.save(conn, prompt) == "prompt"
    assert store.save(conn, prompt) == "duplicate"
    event = Event("u2", "s1", None, "interrupt")
    assert store.save(conn, event) == "event"
    assert store.save(conn, event) == "duplicate"


def test_sub_agent_replies_are_filed_under_their_chat(conn):
    store.save_agent_turn(conn, _turn(output_tokens=8), "agent-x1")
    store.save_agent_turn(conn, _turn(output_tokens=8), "agent-x1")
    [row] = conn.execute("SELECT * FROM agent_turns").fetchall()
    assert (row["session_id"], row["agent_id"], row["output_tokens"]) == ("s1", "agent-x1", 8)


@pytest.mark.parametrize(
    "cwd, name",
    [
        ("/home/dev/demo-app", "demo-app"),
        ("/Users/sam/Code/Headroom", "Headroom"),
        ("C:\\Users\\dev\\shop-site", "shop-site"),
        ("D:/work/api", "api"),
    ],
)
def test_project_name_from_mac_and_windows_folders(cwd, name):
    assert store.project_name(cwd) == name


@pytest.mark.parametrize(
    "cwd, name",
    [
        ("/Users/sam/projects/Headroom/.claude/worktrees/github-repo-sync-53d306", "Headroom"),
        ("/Users/sam/projects/Headroom/.claude/worktrees/fix-x/", "Headroom"),
        ("/Users/sam/Acme A.I./.claude/worktrees/bench-cbefd2", "Acme A.I."),
        ("/Users/sam/site/.claude/worktrees/redesign/web", "web"),  # as if started in site/web
        ("C:\\Users\\dev\\shop\\.claude\\worktrees\\checkout-1a2b3c", "shop"),
        ("D:/work/api/.claude/worktrees/v2", "api"),
        ("/Users/sam/projects/Headroom/.claude", ".claude"),  # not a worktree
        ("/Users/sam/projects/Headroom/.claude/worktrees", "worktrees"),  # no worktree named
        ("/Users/sam/notes/worktrees/old", "old"),  # only Claude Code's own folder counts
    ],
)
def test_a_worktree_counts_as_its_repository(cwd, name):
    assert store.project_name(cwd) == name


def test_a_worktree_and_its_repository_share_one_project_key():
    repo = "/Users/sam/projects/Headroom"
    assert store.project_key(repo + "/.claude/worktrees/a-1") == store.project_key(repo)
    assert store.project_key(repo + "/.claude/worktrees/b-2") == store.project_key(repo)
    assert store.project_key("/Users/sam/projects/Other") != store.project_key(repo)


def test_a_chat_spans_its_first_and_last_record(conn):
    for ts in ("2026-04-01T10:05:00Z", "2026-04-01T10:00:00Z", "2026-04-01T10:09:00Z"):
        store.save(conn, SessionInfo("s1", ts=ts, cwd="/home/dev/demo-app"))
    row = conn.execute("SELECT * FROM sessions").fetchone()
    assert (row["first_ts"], row["last_ts"]) == ("2026-04-01T10:00:00Z", "2026-04-01T10:09:00Z")
    assert row["project_name"] == "demo-app" and len(row["project_key"]) == 12


def test_forget_session_clears_only_that_chat(conn):
    store.save(conn, Prompt("u1", "s1", None, "typed", None, "a", "a"))
    store.save(conn, Prompt("u2", "s2", None, "typed", None, "b", "b"))
    store.save_agent_turn(conn, _turn(output_tokens=1), "agent-x1")
    store.forget_session(conn, "s1")
    assert [r[0] for r in conn.execute("SELECT uuid FROM prompts")] == ["u2"]
    # Sub-agent counts come from their own files, so re-reading the chat's log keeps them.
    assert conn.execute("SELECT COUNT(*) FROM agent_turns").fetchone()[0] == 1
