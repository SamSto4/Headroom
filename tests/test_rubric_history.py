"""`headroom ingest` scores every typed prompt, as the mod would have at Enter (made-up chat)."""

import json
import sqlite3

import pytest

from headroom import store
from headroom.ingest import ingest
from headroom.rubric import RULES, load
from headroom.rubric.history import score_history

SID = "sess-score"


def _user(n, text, ts, cwd):
    return {
        "type": "user", "uuid": f"u{n}", "sessionId": SID, "timestamp": ts, "cwd": cwd,
        "promptSource": "typed", "message": {"role": "user", "content": text},
    }


def _claude(mid, ts, block):
    return {
        "type": "assistant", "uuid": f"a-{mid}-{ts}", "sessionId": SID, "timestamp": ts,
        "message": {"id": mid, "role": "assistant", "model": "claude-x", "content": [block],
                    "usage": {"input_tokens": 1, "output_tokens": 1}},
    }


def _text(t):
    return {"type": "text", "text": t}


TOOL = {"type": "tool_use", "id": "t1", "name": "Edit", "input": {}}


def _chat(cwd):
    """A made-up chat: each prompt is labelled with the verdict the mod gives it."""
    return [
        _user(1, "Let's make a web page.", "2026-05-01T10:00:00Z", cwd),  # hold: 1 of 7
        _claude("m1", "2026-05-01T10:00:05Z", _text("Sure. Want me to add a header too?")),
        _user(2, "yes", "2026-05-01T10:01:00Z", cwd),  # bypass: answers Claude's question
        _claude("m2", "2026-05-01T10:01:05Z", _text("Done, the header is in.")),
        _claude("m2", "2026-05-01T10:01:06Z", TOOL),  # same reply, a later record with no text
        _user(3, "no, not like that", "2026-05-01T10:02:00Z", cwd),  # hold: vague rejection
        _user(4, "<command-name>/compact</command-name>", "2026-05-01T10:03:00Z", cwd),  # not scored
        _user(5, "fix the crash in src/app.py and src/gone.py", "2026-05-01T10:04:00Z", cwd),
    ]


@pytest.fixture
def env(tmp_path):
    project = tmp_path / "shop"
    (project / "src").mkdir(parents=True)
    (project / "src" / "app.py").write_text("", encoding="utf-8")
    source = tmp_path / "projects"
    (source / "-shop").mkdir(parents=True)
    log = source / "-shop" / f"{SID}.jsonl"
    log.write_text("".join(json.dumps(r) + "\n" for r in _chat(str(project))), encoding="utf-8")
    data = tmp_path / "data"
    return source, data, log


def _scores(data):
    conn = sqlite3.connect(data / store.DB_NAME)
    conn.row_factory = sqlite3.Row
    rows = {r["uuid"]: dict(r) for r in conn.execute("SELECT * FROM prompt_scores")}
    conn.close()
    return rows


def test_ingest_scores_each_typed_prompt_like_the_mod(env):
    source, data, _ = env
    report = ingest(source, data)
    assert report.scored == 4
    s = _scores(data)
    assert set(s) == {"u1", "u2", "u3", "u5"}  # the /compact command is not scored
    # Scoring v5: u1 is a bare request ("make a web page"), held for 1 point met but with no bar: 0/10.
    assert (s["u1"]["verdict"], s["u1"]["role"], s["u1"]["met"], s["u1"]["score10"]) == ("hold", "task", 1, 0.0)
    assert (s["u2"]["verdict"], s["u2"]["role"], s["u2"]["met"]) == ("bypass", "reply", None)
    assert (s["u3"]["verdict"], s["u3"]["role"]) == ("hold", "vague_rejection")
    assert s["u5"]["is_complex"] == 1  # two files
    assert s["u5"]["goal"] == 1 and s["u5"]["where"] == 1
    assert s["u5"]["where_found"] == 1  # src/app.py, the first file named, is in the folder
    # Rules v4 keep every match as evidence, the first one first.
    assert json.loads(s["u5"]["evidence"])["where"] == ["src/app.py", "src/gone.py"]
    assert {r["rules_version"] for r in s.values()} == {RULES.version}


def test_only_the_question_mark_of_claudes_text_is_kept(env):
    source, data, _ = env
    ingest(source, data)
    conn = sqlite3.connect(data / store.DB_NAME)
    flags = dict(conn.execute("SELECT message_id, ends_question FROM turns"))
    conn.close()
    assert flags == {"m1": 1, "m2": 0}  # m2's later tool-only record did not wipe its flag
    db = (data / store.DB_NAME).read_bytes()
    assert b"Want me to add a header" not in db
    assert b"the header is in" not in db


def test_a_second_run_scores_only_new_prompts(env):
    source, data, log = env
    ingest(source, data)
    assert ingest(source, data).scored == 0
    with log.open("a", encoding="utf-8") as f:
        f.write(json.dumps(_user(6, "rename x to y in src/app.py", "2026-05-01T10:05:00Z", "/x")) + "\n")
    assert ingest(source, data).scored == 1
    assert _scores(data)["u6"]["verdict"] == "pass"  # a small task


def test_new_rules_rescore_everything(env):
    source, data, _ = env
    ingest(source, data)
    raw = dict(RULES.raw)
    raw["version"] = RULES.version + 1
    newer = load(json.dumps(raw))
    conn = store.connect(data / store.DB_NAME)
    assert score_history(conn, newer) == 4
    conn.commit()
    conn.close()
    assert {r["rules_version"] for r in _scores(data).values()} == {RULES.version + 1}


def test_an_older_store_is_rebuilt_from_raw_copies_and_scored(env):
    """A store made before scores existed (version 1) is rebuilt on the next run."""
    source, data, log = env
    ingest(source, data)
    conn = sqlite3.connect(data / store.DB_NAME)
    conn.execute("DROP TABLE prompt_scores")
    conn.execute("PRAGMA user_version = 1")
    conn.commit()
    conn.close()
    log.unlink()  # Claude Code cleaned up the original: only Headroom's raw copy is left
    ingest(source, data)
    assert set(_scores(data)) == {"u1", "u2", "u3", "u5"}
    conn = sqlite3.connect(data / store.DB_NAME)
    assert conn.execute("PRAGMA user_version").fetchone()[0] == store.SCHEMA_VERSION
    conn.close()


def test_a_reread_chat_drops_its_old_scores(env):
    source, data, log = env
    ingest(source, data)
    log.write_text(json.dumps(_user(9, "yes", "2026-05-02T09:00:00Z", "/x")) + "\n", encoding="utf-8")
    ingest(source, data)  # the log shrank: the chat is read again from the start
    assert set(_scores(data)) == {"u9"}
