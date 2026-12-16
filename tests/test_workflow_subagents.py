"""Sub-agent logs from the Workflow tool live one folder deeper.

Claude Code writes an ordinary helper's log at `<chat>/subagents/agent-X.jsonl`, but a helper run by
the Workflow tool at `<chat>/subagents/workflows/<run>/agent-X.jsonl`. Headroom only looked one folder
down, so those replies were never counted (about a tenth of one real user's tokens, all sub-agent
work). A helper's log anywhere under `subagents/` is read, and its replies are filed under the *chat*,
never under the folder the log happens to sit in. Synthetic logs only.
"""

import json
import shutil
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

from headroom import ingest, store
from headroom.analytics import logs, tokens

NOW = datetime.now(UTC).replace(microsecond=0)
FOLDER = "-home-dev-recipe-app"
CWD = "/home/dev/recipe-app"
SANDBOX_FOLDER = "-private-var-folders-xy-abc-T-headroom-sandbox-Ab12Cd"
SUMS = "SUM(input_tokens + output_tokens + cache_read_tokens + cache_creation_tokens)"
_ids = iter(range(10**6))


def at(minutes_ago):
    return (NOW - timedelta(minutes=minutes_ago)).isoformat().replace("+00:00", "Z")


def prompt(text, ts):
    return {"type": "user", "uuid": f"u{next(_ids)}", "cwd": CWD, "timestamp": ts,
            "message": {"role": "user", "content": text}}


def reply(ts, read=1000, write=100, out=40, with_cwd=True):
    usage = {"input_tokens": 3, "output_tokens": out, "cache_read_input_tokens": read,
             "cache_creation_input_tokens": write}
    record = {"type": "assistant", "uuid": f"a{next(_ids)}", "timestamp": ts,
              "message": {"id": f"msg_{next(_ids)}", "model": "claude-test", "usage": usage,
                          "content": [{"type": "text", "text": "Done."}]}}
    if with_cwd:
        record["cwd"] = CWD
    return record


def put(root, rel, records):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in records), encoding="utf-8")
    return path


SHALLOW = Path(FOLDER, "chat1", "subagents", "agent-a1.jsonl")
WORKFLOW = Path(FOLDER, "chat1", "subagents", "workflows", "wf_run1", "agent-w1.jsonl")
WORKFLOW_2 = Path(FOLDER, "chat1", "subagents", "workflows", "wf_run2", "agent-w2.jsonl")
JOURNAL = Path(FOLDER, "chat1", "subagents", "workflows", "wf_run1", "journal.jsonl")
JOURNAL_2 = Path(FOLDER, "chat1", "subagents", "workflows", "wf_run2", "journal.jsonl")


def make_logs(root):
    """One chat, one ordinary helper, and two helpers run by the Workflow tool."""
    put(root, Path(FOLDER, "chat1.jsonl"), [prompt("Add a search box to the recipe list", at(60)), reply(at(59))])
    put(root, SHALLOW, [reply(at(58), read=2000)])
    put(root, WORKFLOW, [reply(at(57), read=3000), reply(at(56), read=3500)])
    put(root, WORKFLOW_2, [reply(at(55), read=4000)])
    for journal in (JOURNAL, JOURNAL_2):  # a run's own notes: no reply, no token counts
        put(root, journal, [{"type": "launched", "run": "wf"}, {"type": "started", "agent": "w"},
                            {"type": "result", "text": "Done."}])
    return root


def helper_rows(data):
    conn = sqlite3.connect(data / store.DB_NAME)
    try:
        return conn.execute(
            "SELECT session_id, agent_id, cache_read_tokens FROM agent_turns ORDER BY cache_read_tokens"
        ).fetchall()
    finally:
        conn.close()


def test_workflow_helper_replies_are_stored_under_their_chat(tmp_path):
    source, data = make_logs(tmp_path / "projects"), tmp_path / "data"
    ingest.ingest(source, data)
    assert helper_rows(data) == [
        ("chat1", "agent-a1", 2000),
        ("chat1", "agent-w1", 3000),
        ("chat1", "agent-w1", 3500),
        ("chat1", "agent-w2", 4000),
    ]  # never "workflows" or a run's folder name as the chat


def test_workflow_helpers_count_toward_the_chats_project_and_context(tmp_path):
    source, data = make_logs(tmp_path / "projects"), tmp_path / "data"
    ingest.ingest(source, data)
    conn = sqlite3.connect(data / store.DB_NAME)
    try:
        replies = tokens.read_replies(conn)
    finally:
        conn.close()
    helpers = [r for r in replies if r.helper]
    assert len(helpers) == 4
    assert {r.chat_id for r in helpers} == {"chat1"}
    assert {r.context_id for r in helpers} == {"chat1/agent-a1", "chat1/agent-w1", "chat1/agent-w2"}
    assert {r.project for r in replies} == {"recipe-app"}


def test_the_independent_reader_agrees_with_the_store(tmp_path):
    """`logs.read_replies` is the check on the store; it must see the same replies."""
    source, data = make_logs(tmp_path / "projects"), tmp_path / "data"
    ingest.ingest(source, data)
    direct = logs.read_replies(source)
    assert len(direct) == 5 and sum(r.helper for r in direct) == 4
    assert {r.chat_id for r in direct} == {"chat1"}
    assert {r.context_id for r in direct if r.helper} == {"chat1/agent-a1", "chat1/agent-w1", "chat1/agent-w2"}
    conn = sqlite3.connect(data / store.DB_NAME)
    try:
        from_store = tokens.read_replies(conn)
    finally:
        conn.close()
    key = lambda r: (r.message_id, r.chat_id, r.context_id, r.project, r.helper, r.cached, r.new)  # noqa: E731
    assert sorted(map(key, from_store)) == sorted(map(key, direct))


def test_each_workflow_run_counts_as_a_helper_run_of_its_chat(tmp_path):
    source, data = make_logs(tmp_path / "projects"), tmp_path / "data"
    ingest.ingest(source, data)
    conn = sqlite3.connect(data / store.DB_NAME)
    try:
        assert conn.execute("SELECT subagent_files FROM sessions WHERE session_id = 'chat1'").fetchone()[0] == 3
    finally:
        conn.close()


def test_a_workflow_runs_journal_is_not_a_helper(tmp_path):
    """Every run writes a `journal.jsonl` beside its agents: not a helper run, not copied, and
    (all runs of a chat share the name) never a context of its own."""
    source, data = make_logs(tmp_path / "projects"), tmp_path / "data"
    ingest.ingest(source, data)
    assert not (data / "raw" / JOURNAL).exists()
    conn = sqlite3.connect(data / store.DB_NAME)
    try:
        assert conn.execute("SELECT COUNT(*) FROM agent_files WHERE path LIKE '%journal%'").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM agent_files").fetchone()[0] == 3
    finally:
        conn.close()


def test_workflow_logs_get_raw_copies_and_survive_a_rebuild(tmp_path):
    source, data = make_logs(tmp_path / "projects"), tmp_path / "data"
    ingest.ingest(source, data)
    assert (data / "raw" / WORKFLOW).read_bytes() == (source / WORKFLOW).read_bytes()
    before = helper_rows(data)
    shutil.rmtree(source)  # Claude Code's clean-up removed the originals
    ingest.rebuild(data)
    assert helper_rows(data) == before


def test_reading_unchanged_workflow_logs_again_changes_nothing(tmp_path):
    source, data = make_logs(tmp_path / "projects"), tmp_path / "data"
    ingest.ingest(source, data)
    before = helper_rows(data)
    ingest.ingest(source, data)
    assert helper_rows(data) == before


def test_a_workflow_log_that_grows_is_read_again_without_doubling(tmp_path):
    source, data = make_logs(tmp_path / "projects"), tmp_path / "data"
    ingest.ingest(source, data)
    with (source / WORKFLOW).open("a", encoding="utf-8") as f:
        f.write(json.dumps(reply(at(54), read=5000)) + "\n")
    ingest.ingest(source, data)
    assert [row[2] for row in helper_rows(data)] == [2000, 3000, 3500, 4000, 5000]


def test_a_sandbox_chats_workflow_helpers_are_left_out(tmp_path):
    """The sandbox test is told apart by its log folder when a helper's records name no folder, so
    the folder to look at is the project's, not the one the nested log sits in."""
    source, data = make_logs(tmp_path / "projects"), tmp_path / "data"
    put(source, Path(SANDBOX_FOLDER, "chat-sb.jsonl"), [reply(at(30), with_cwd=False)])
    put(source, Path(SANDBOX_FOLDER, "chat-sb", "subagents", "workflows", "wf_x", "agent-sb.jsonl"),
        [reply(at(29), read=9_000_000, with_cwd=False)])
    report = ingest.ingest(source, data)
    assert report.sandbox == 2  # the chat log and its helper's log
    assert 9_000_000 not in [row[2] for row in helper_rows(data)]
    assert not list((data / "raw").glob(f"{SANDBOX_FOLDER}*"))
    assert {r.chat_id for r in logs.read_replies(source)} == {"chat1"}  # and the direct reader agrees


def test_a_nested_helper_of_a_sandbox_chat_read_later_is_left_out(tmp_path):
    """The chat's log is unchanged on the second run, so only the log folder tells the nested helper
    (whose records name no folder) is a sandbox test: the lookup must use the project's folder."""
    source, data = make_logs(tmp_path / "projects"), tmp_path / "data"
    put(source, Path(SANDBOX_FOLDER, "chat-sb.jsonl"), [reply(at(30), with_cwd=False)])
    ingest.ingest(source, data)
    put(source, Path(SANDBOX_FOLDER, "chat-sb", "subagents", "workflows", "wf_x", "agent-sb.jsonl"),
        [reply(at(29), read=9_000_000, with_cwd=False)])
    report = ingest.ingest(source, data)
    assert report.sandbox == 1  # the helper's log; the chat's own log was unchanged
    assert 9_000_000 not in [row[2] for row in helper_rows(data)]
    assert not list((data / "raw").glob(f"{SANDBOX_FOLDER}*"))


def test_the_direct_reader_leaves_out_a_sandbox_helper_whose_chat_log_is_gone(tmp_path):
    source = make_logs(tmp_path / "projects")
    put(source, Path(SANDBOX_FOLDER, "chat-sb", "subagents", "workflows", "wf_x", "agent-sb.jsonl"),
        [reply(at(29), read=9_000_000, with_cwd=False)])
    assert {r.chat_id for r in logs.read_replies(source)} == {"chat1"}


def test_a_helper_log_at_any_depth_under_subagents_is_read(tmp_path):
    source, data = tmp_path / "projects", tmp_path / "data"
    put(source, Path(FOLDER, "chat1.jsonl"), [prompt("Fix the login loop in auth.py", at(60)), reply(at(59))])
    put(source, Path(FOLDER, "chat1", "subagents", "a", "b", "c", "agent-deep.jsonl"), [reply(at(58), read=777)])
    ingest.ingest(source, data)
    assert helper_rows(data) == [("chat1", "agent-deep", 777)]
