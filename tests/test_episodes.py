"""Episodes: each task with its score, its token cost and how it went (made-up store only)."""

import shutil
from pathlib import Path

from headroom import store
from headroom.ingest import ingest
from headroom.ingest.parse import Event, Prompt, Turn
from headroom.memory import episodes
from headroom.rubric.history import score_history

LOGS = Path(__file__).parent / "fixtures" / "claude_logs"

TASK = "Add a dark mode toggle to src/settings/page.tsx; done when the toggle switches themes"
VAGUE = "lets make a web page"


def prompt(conn, uuid, ts, text, chat="c1", kind="typed", source="typed"):
    store.save(conn, Prompt(uuid, chat, ts, kind, source, text, text))


def reply(conn, mid, ts, chat="c1", read=0, write=0, inp=0, out=0, question=False):
    store.save(conn, Turn(mid, chat, ts, "m", None, inp, out, read, write, 0, question))


def t(minute, second=0):
    return f"2026-05-01T10:{minute:02d}:{second:02d}.000Z"


def test_each_task_owns_what_follows_it_until_the_next_task(tmp_path):
    conn = store.connect(tmp_path / store.DB_NAME)
    reply(conn, "early", t(0))  # before the chat's first task: belongs to no episode
    prompt(conn, "p1", t(1), TASK)
    reply(conn, "r1", t(2), read=100, write=10, inp=5, out=20, question=True)
    prompt(conn, "p2", t(3), "yes please")  # an answer to Claude's question
    reply(conn, "r2", t(4), read=200, out=30)
    prompt(conn, "p3", t(5), "/compact", kind="command")
    store.save(conn, Event("e1", "c1", t(5, 30), "interrupt"))  # a real interrupt
    store.save(conn, Event("e2", "c1", t(5, 40), "tool_rejected"))
    store.save(conn, Event("e2b", "c1", t(5, 41), "interrupt"))  # written for the refusal: not counted
    prompt(conn, "p4", t(6), VAGUE)  # the next task
    reply(conn, "r3", t(7), inp=50, out=5)
    conn.execute(
        "INSERT INTO agent_turns VALUES ('h1', 'c1', 'agent-1', ?, 'm', 1, 2, 3, 4, 0)", (t(6, 30),)
    )
    store.save(conn, Event("e3", "c1", t(8), "compaction"))
    score_history(conn)
    found = episodes.build(conn)
    assert [(e.uuid, e.end_ts, e.verdict) for e in found] == [("p1", t(6), "nudge"), ("p4", None, "hold")]
    first, second = found
    assert (first.replies, first.follow_ups, first.redos, first.interrupts, first.tool_rejections, first.compacted) == (
        2, 2, 0, 1, 1, False,
    )
    assert first.tokens == {"cached": 300, "new": 65, "total": 365, "helpers": 0}
    assert (second.replies, second.follow_ups, second.compacted) == (1, 0, True)
    assert second.tokens == {"cached": 0, "new": 55, "total": 55, "helpers": 10}
    assert first.text == TASK and first.words == len(TASK.split())
    assert first.missing == ["context", "example", "constraints", "plan"]
    assert second.missing == ["where", "context", "done", "example", "constraints", "plan"]
    assert episodes.summarize(found) == {
        "episodes": 2, "complex": 2, "with_redo": 0, "interrupted": 1, "with_refused_tool": 1,
        "compacted": 1, "queued": 0, "tokens": 420,
    }
    assert TASK not in repr(first)  # the words never show in a repr
    conn.close()


def test_a_vague_rejection_after_claudes_reply_is_a_redo_not_a_new_task(tmp_path):
    conn = store.connect(tmp_path / store.DB_NAME)
    prompt(conn, "p1", t(1), TASK)
    reply(conn, "r1", t(2), out=10)
    prompt(conn, "p2", t(3), "no, not like that")
    reply(conn, "r2", t(4), out=10)
    score_history(conn)
    (only,) = episodes.build(conn)
    assert (only.follow_ups, only.redos, only.replies) == (1, 1, 2)
    conn.close()


def test_chats_are_kept_apart_and_a_chat_with_no_task_has_no_episode(tmp_path):
    conn = store.connect(tmp_path / store.DB_NAME)
    prompt(conn, "a1", t(1), TASK, chat="a")
    prompt(conn, "b1", t(1), "yes", chat="b")  # only an answer: no task
    reply(conn, "b-r", t(2), chat="b", out=99)
    prompt(conn, "c1", t(0), VAGUE, chat="c")
    reply(conn, "a-r", t(2), chat="a", out=7)
    store.save(conn, Event("ci", "c", t(3), "interrupt"))
    conn.execute("INSERT INTO agent_turns VALUES ('ch', 'c', 'agent-c', ?, 'm', 0, 0, 0, 4, 0)", (t(3),))
    score_history(conn)
    found = episodes.build(conn)
    assert [(e.uuid, e.session_id, e.tokens["total"], e.tokens["helpers"], e.interrupts) for e in found] == [
        ("c1", "c", 0, 4, 1),
        ("a1", "a", 7, 0, 0),
    ]
    assert [e.uuid for e in episodes.build(conn, sessions=["a"])] == ["a1"]
    assert episodes.build(conn, sessions=[]) == []
    conn.close()


def test_a_helper_run_stays_with_the_task_that_started_it(tmp_path):
    conn = store.connect(tmp_path / store.DB_NAME)
    prompt(conn, "p1", t(1), TASK)
    prompt(conn, "p2", t(2), VAGUE)
    for mid, agent, ts, n in (("h1", "run-a", t(1, 30), 1), ("h2", "run-a", t(5), 1000), ("h3", "run-b", t(3), 7)):
        conn.execute("INSERT INTO agent_turns VALUES (?, 'c1', ?, ?, 'm', 0, ?, 0, 0, 0)", (mid, agent, ts, n))
    score_history(conn)
    first, second = episodes.build(conn)
    assert (first.tokens["helpers"], second.tokens["helpers"]) == (1001, 7)
    conn.close()


def test_two_tasks_at_one_moment_and_a_queued_task(tmp_path):
    conn = store.connect(tmp_path / store.DB_NAME)
    prompt(conn, "p1", t(1), TASK)
    prompt(conn, "p2", t(1), VAGUE)  # the same second, logged after p1
    reply(conn, "r", t(1), out=5)
    prompt(conn, "p3", t(2), "Add a logout button to src/header/nav.tsx; done when it signs out", source="queued")
    score_history(conn)
    found = episodes.build(conn)
    assert [(e.uuid, e.replies, e.queued) for e in found] == [("p1", 0, False), ("p2", 1, False), ("p3", 0, True)]
    assert episodes.summarize(found)["queued"] == 1
    conn.close()


def test_a_reply_at_the_same_moment_as_a_task_belongs_to_that_task(tmp_path):
    conn = store.connect(tmp_path / store.DB_NAME)
    prompt(conn, "p1", t(1), TASK)
    prompt(conn, "p2", t(2), VAGUE)
    reply(conn, "r", t(2), out=5)
    reply(conn, "undated", "not a time", out=5)
    score_history(conn)
    first, second = episodes.build(conn)
    assert (first.replies, second.replies, second.tokens["total"]) == (0, 1, 5)
    conn.close()


def test_the_made_up_logs_give_their_episodes(tmp_path):
    source = tmp_path / "projects"
    shutil.copytree(LOGS / "projects", source)
    ingest(source, tmp_path / "data")
    conn = store.connect(tmp_path / "data" / store.DB_NAME)
    found = episodes.build(conn)
    # a-u1 meets 5 points since rules version 4 ("It should have ..." is a Finished product), so
    # it is silent; at version 3 it met 4 and was nudged.
    assert [(e.uuid, e.project, e.verdict) for e in found] == [
        ("a-u1", "demo-app", "silent"),
        ("a-u17", "demo-app", "hold"),
        ("b-u1", "notes-api", "hold"),
        ("b-u4", "notes-api", "hold"),
    ]
    a1 = found[0]
    # The reply, the /command, the shell command and the accepted suggestion after it, and its
    # interrupt, refused tool and compaction.
    # The refused tool's own "interrupted" line is not a second interrupt.
    assert (a1.follow_ups, a1.interrupts, a1.tool_rejections, a1.compacted) == (4, 0, 1, True)
    assert found[1].tokens["helpers"] > 0  # the sub-agent ran during the second task
    assert [(e.tokens["helpers"], e.interrupts, e.tool_rejections) for e in found[2:]] == [(0, 0, 0), (0, 0, 0)]
    # Every reply after a chat's first task is counted once, in exactly one episode.
    turns = conn.execute(
        "SELECT COALESCE(SUM(cache_read_tokens + cache_creation_tokens + input_tokens + output_tokens), 0) FROM turns"
    ).fetchone()[0]
    assert sum(e.tokens["total"] for e in found) == turns
    conn.close()


def test_summarize_has_counts_only(tmp_path):
    conn = store.connect(tmp_path / store.DB_NAME)
    prompt(conn, "p1", t(1), TASK)
    score_history(conn)
    summary = episodes.summarize(episodes.build(conn))
    assert TASK not in repr(summary)
    assert episodes.summarize([]) == {
        "episodes": 0, "complex": 0, "with_redo": 0, "interrupted": 0, "with_refused_tool": 0,
        "compacted": 0, "queued": 0, "tokens": 0,
    }
    conn.close()
