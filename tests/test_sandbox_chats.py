"""Chats run by mod/sandbox-test.sh are tests, never the user's own work.

The script runs real Claude Code chats in a temp folder named `headroom-sandbox-XXXXXX`. An
ingest that runs while a test is going (the Analytics page re-ingests every 90 s) must not store,
score, copy or show them. Synthetic logs only.
"""

import json
import shutil
import sqlite3
from datetime import UTC, datetime, timedelta

import pytest

from headroom import ingest, store
from headroom.analytics import logs, roadmap, scores, tokens
from headroom.memory import profile, snapshot

NOW = datetime.now(UTC).replace(microsecond=0)
REAL_CWD = "/home/dev/recipe-app"
SANDBOX = "headroom-sandbox-Ab12Cd"
SANDBOX_CWD = f"/private/var/folders/xy/abc/T/{SANDBOX}"
SANDBOX_FOLDER = "-private-var-folders-xy-abc-T-" + SANDBOX  # Claude Code's name for its log folder
_ids = iter(range(10**6))


def at(minutes_ago):
    return (NOW - timedelta(minutes=minutes_ago)).isoformat().replace("+00:00", "Z")


def prompt(text, ts, cwd):
    return {"type": "user", "uuid": f"u{next(_ids)}", "cwd": cwd, "timestamp": ts,
            "message": {"role": "user", "content": text}}


def reply(ts, cwd, out=40, read=500):
    usage = {"input_tokens": 3, "output_tokens": out, "cache_read_input_tokens": read,
             "cache_creation_input_tokens": 100}
    record = {"type": "assistant", "uuid": f"a{next(_ids)}", "timestamp": ts,
              "message": {"id": f"msg_{next(_ids)}", "model": "claude-test", "usage": usage,
                          "content": [{"type": "text", "text": "Done."}]}}
    if cwd:
        record["cwd"] = cwd
    return record


def write(root, folder, name, records, helper=None):
    path = root / folder / f"{name}.jsonl"
    if helper:
        path = root / folder / name / "subagents" / f"{helper}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write("".join(json.dumps(r) + "\n" for r in records))
    return path


def real_chats(root):
    write(root, "-home-dev-recipe-app", "chat-real", [
        prompt("Add a search box to src/recipes/list.py that filters by title", at(90), REAL_CWD),
        reply(at(89), REAL_CWD),
        prompt("Let's make a web page.", at(60), REAL_CWD),
        reply(at(59), REAL_CWD),
    ])
    write(root, "-home-dev-recipe-app", "chat-real", [reply(at(58), REAL_CWD)], helper="agent-1")


def sandbox_chat(root, minutes=30):
    write(root, SANDBOX_FOLDER, "chat-sandbox", [
        prompt("Let's make a web page.", at(minutes), SANDBOX_CWD),
        reply(at(minutes - 1), SANDBOX_CWD, out=9000, read=90000),
    ])
    write(root, SANDBOX_FOLDER, "chat-sandbox", [reply(at(minutes - 2), SANDBOX_CWD, out=7000)],
          helper="agent-9")


def everything(data):
    """What the user sees from a store: rows, the roadmap, scores, profile and the mod's snapshot."""
    conn = sqlite3.connect(data / store.DB_NAME)
    conn.row_factory = sqlite3.Row
    try:
        tables = {t: sorted(tuple(r) for r in conn.execute(f"SELECT * FROM {t}"))
                  for t in ("sessions", "prompts", "turns", "agent_turns", "events")}
        tables["prompt_scores"] = sorted(tuple(r) for r in conn.execute(
            "SELECT uuid, session_id, verdict, met FROM prompt_scores"))
        replies = tokens.read_replies(conn)
        shown = {
            "roadmap": roadmap.build(replies, now=NOW),
            "scores": scores.summarize(conn),
            "profile": profile.build_profile(conn, NOW),
        }
    finally:
        conn.close()
    shown["snapshot"] = json.loads((data / snapshot.FILE_NAME).read_text(encoding="utf-8"))
    # The wall-clock time the file was written: two ingests can fall in different seconds
    # (seen on Windows CI), so it is not part of what the user sees from the data.
    shown["snapshot"].pop("generated_at", None)
    return tables, shown


def test_sandbox_chat_is_not_stored_scored_copied_or_shown(tmp_path):
    plain, mixed = tmp_path / "plain", tmp_path / "mixed"
    real_chats(plain / "projects")
    shutil.copytree(plain / "projects", mixed / "projects")
    sandbox_chat(mixed / "projects")

    ingest.ingest(plain / "projects", plain / "data")
    report = ingest.ingest(mixed / "projects", mixed / "data")

    assert report.sandbox == 2  # the chat log and its helper's log
    tables, shown = everything(mixed / "data")
    want_tables, want_shown = everything(plain / "data")
    assert tables == want_tables
    assert shown == want_shown
    assert tables["prompts"] and tables["prompt_scores"]  # the real chats are there
    assert {p["name"] for p in shown["roadmap"]["projects"]} == {"recipe-app"}
    assert not list((mixed / "data" / "raw").glob(f"{SANDBOX_FOLDER}*"))  # no raw copy
    # The independent log reader leaves it out too, so both readers agree.
    assert {r.chat_id for r in logs.read_replies(mixed / "projects")} == {"chat-real"}


def test_ingest_while_the_test_is_running(tmp_path):
    """The page re-ingests mid-test: each new piece of the sandbox chat is left out too."""
    source, data = tmp_path / "projects", tmp_path / "data"
    real_chats(source)
    write(source, SANDBOX_FOLDER, "chat-sandbox", [prompt("Let's make a web page.", at(30), SANDBOX_CWD)])
    ingest.ingest(source, data)
    write(source, SANDBOX_FOLDER, "chat-sandbox", [reply(at(29), SANDBOX_CWD),
                                                   prompt("Build it in index.html", at(28), SANDBOX_CWD)])
    ingest.ingest(source, data)

    conn = sqlite3.connect(data / store.DB_NAME)
    try:
        for table in ("sessions", "prompts", "turns", "prompt_scores"):
            n = conn.execute(f"SELECT COUNT(*) FROM {table} WHERE session_id = 'chat-sandbox'").fetchone()[0]
            assert n == 0, table
    finally:
        conn.close()


def test_sandbox_chats_already_stored_go_on_the_rebuild(tmp_path, monkeypatch):
    """A store made before this rule (version 3) holds sandbox chats and their raw copies; the
    version bump rebuilds it from raw copies, and they are left out."""
    source, data = tmp_path / "projects", tmp_path / "data"
    real_chats(source)
    sandbox_chat(source)
    with monkeypatch.context() as m:  # an older Headroom, without the rule
        m.setattr(store, "is_sandbox_chat", lambda cwds, folder: False)
        ingest.ingest(source, data)
    conn = sqlite3.connect(data / store.DB_NAME)
    assert conn.execute("SELECT COUNT(*) FROM sessions WHERE session_id = 'chat-sandbox'").fetchone()[0] == 1
    conn.execute("PRAGMA user_version = 3")
    conn.commit()
    conn.close()
    for path in source.glob(f"{SANDBOX_FOLDER}/**/*.jsonl"):  # the script deleted its transcripts
        path.unlink()

    ingest.ingest(source, data)

    conn = sqlite3.connect(data / store.DB_NAME)
    try:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == store.SCHEMA_VERSION >= 4
        assert [r[0] for r in conn.execute("SELECT session_id FROM sessions")] == ["chat-real"]
        assert not conn.execute("SELECT 1 FROM agent_turns WHERE session_id = 'chat-sandbox'").fetchone()
        assert not conn.execute("SELECT 1 FROM prompt_scores WHERE session_id = 'chat-sandbox'").fetchone()
    finally:
        conn.close()


@pytest.mark.parametrize("folder", [
    "headroom-sandbox-results-Ab12Cd",  # the script's results folder, not a chat folder
    "my-headroom-sandbox-Ab12Cd",
    "headroom-sandbox",
    "headroom-sandbox-Ab12Cd7",  # 7 characters, not mktemp's 6
    "headroom",
])
def test_look_alike_folders_are_still_the_users_work(tmp_path, folder):
    source, data = tmp_path / "projects", tmp_path / "data"
    cwd = f"/home/dev/{folder}"
    write(source, "-home-dev-" + folder, "chat-x", [prompt("Fix the build", at(10), cwd), reply(at(9), cwd)])
    ingest.ingest(source, data)
    conn = sqlite3.connect(data / store.DB_NAME)
    try:
        assert conn.execute("SELECT project_name FROM sessions").fetchall() == [(folder,)]
    finally:
        conn.close()
    assert len(logs.read_replies(source)) == 1


@pytest.mark.parametrize(("cwd", "want"), [
    (SANDBOX_CWD, True),
    (f"{SANDBOX_CWD}/site", True),  # a folder inside the sandbox
    ("/tmp/headroom-sandbox-zz99YY", True),
    (r"C:\Users\dev\AppData\Local\Temp\headroom-sandbox-Ab12Cd", True),
    ("/home/dev/headroom-sandbox-results-Ab12Cd", False),
    ("/home/dev/headroom", False),
    (r"C:\Users\dev\headroom-sandbox", False),
])
def test_is_sandbox_cwd(cwd, want):
    assert store.is_sandbox_cwd(cwd) is want


def test_log_folder_decides_only_when_no_folder_is_logged(tmp_path):
    source, data = tmp_path / "projects", tmp_path / "data"
    # No record names a folder: the log folder's name decides.
    write(source, SANDBOX_FOLDER, "chat-nocwd", [reply(at(10), None)])
    # Claude Code shortens very long log folder names: the records' folder still decides.
    write(source, "-private-var-folders-shortened-1a2b3c", "chat-long", [
        prompt("Let's make a web page.", at(10), SANDBOX_CWD), reply(at(9), SANDBOX_CWD)])
    # A real chat whose log folder only looks like the sandbox's: its records say otherwise.
    write(source, "-home-dev-my-" + SANDBOX, "chat-mine", [
        prompt("Fix the build", at(10), "/home/dev/my-" + SANDBOX), reply(at(9), "/home/dev/my-" + SANDBOX)])
    ingest.ingest(source, data)
    conn = sqlite3.connect(data / store.DB_NAME)
    try:
        assert [r[0] for r in conn.execute("SELECT DISTINCT session_id FROM turns")] == ["chat-mine"]
    finally:
        conn.close()
    assert {r.chat_id for r in logs.read_replies(source)} == {"chat-mine"}
