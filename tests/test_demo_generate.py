"""Demo mode's made-up Claude Code logs: lively, relative to today, synthetic only, readable by the real reader."""

import json
import re
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

from headroom import store
from headroom.demo import build

NOW = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)


def _demo(tmp_path, now=NOW):
    return build.build(tmp_path / "demo", now=now)


def _rows(demo, sql):
    conn = sqlite3.connect(demo.data / store.DB_NAME)
    try:
        return conn.execute(sql).fetchall()
    finally:
        conn.close()


def _day(when):
    return when.strftime("%Y-%m-%d")


def test_several_projects_and_chats_in_the_last_three_weeks(tmp_path):
    demo = _demo(tmp_path)
    chats = _rows(demo, "SELECT session_id, project_name FROM sessions")
    assert len({p for _, p in chats}) >= 4
    assert len(chats) >= 15
    stamps = [r[0] for r in _rows(demo, "SELECT ts FROM prompts")]
    assert min(stamps)[:10] >= _day(NOW - timedelta(days=22))
    assert max(stamps) <= NOW.strftime("%Y-%m-%dT%H:%M:%S.999Z")  # nothing in the future


def test_this_week_is_not_empty_and_dates_follow_today(tmp_path):
    later = NOW + timedelta(days=40)
    demo = _demo(tmp_path, now=later)
    stamps = [r[0] for r in _rows(demo, "SELECT ts FROM prompts")]
    assert any(s[:10] >= _day(later - timedelta(days=7)) for s in stamps)
    assert all(s[:10] >= _day(later - timedelta(days=22)) for s in stamps)


def test_a_spread_of_scores_with_holds_and_strong_prompts(tmp_path):
    demo = _demo(tmp_path)
    verdicts = {v for (v,) in _rows(demo, "SELECT verdict FROM prompt_scores WHERE role = 'task'")}
    assert "hold" in verdicts and "silent" in verdicts
    scores = [s for (s,) in _rows(demo, "SELECT score10 FROM prompt_scores WHERE role = 'task'")]
    assert len(scores) >= 30 and min(scores) <= 3 and max(scores) >= 7


def test_a_few_limit_hits(tmp_path):
    demo = _demo(tmp_path)
    assert 2 <= _rows(demo, "SELECT COUNT(*) FROM limit_hits")[0][0] <= 8


def test_token_numbers_and_helper_agents_exist(tmp_path):
    demo = _demo(tmp_path)
    assert _rows(demo, "SELECT COUNT(*) FROM turns")[0][0] >= 100
    assert _rows(demo, "SELECT COUNT(*) FROM agent_turns")[0][0] >= 1
    models = {m for (m,) in _rows(demo, "SELECT DISTINCT model FROM turns")}
    assert len(models) >= 2


def test_hold_and_nudge_logs_exist_and_hold_no_prompt_text(tmp_path):
    demo = _demo(tmp_path)
    logs = sorted((demo.data / "mod-log").glob("*.jsonl"))
    assert logs
    entries = [json.loads(line) for f in logs for line in f.read_text().splitlines()]
    events = {e["event"] for e in entries}
    assert {"hold", "sent_edited", "nudge"} <= events
    assert not any("text" in e or "prompt" in e for e in entries)  # scores and point names only


def test_nudges_that_helped_has_enough_examples_for_a_verdict(tmp_path):
    from headroom.analytics import nudges

    demo = _demo(tmp_path)
    result = nudges.build(nudges.read(demo.data / "mod-log"))
    assert {n["verdict"] for n in result["nudges"]} & {"helped", "no_clear_effect"}


def test_same_demo_every_time_and_nothing_real_in_it(tmp_path):
    a = _demo(tmp_path / "a")
    b = _demo(tmp_path / "b")
    assert _rows(a, "SELECT text FROM prompts ORDER BY ts, uuid") == _rows(b, "SELECT text FROM prompts ORDER BY ts, uuid")
    blob = "\n".join(p.read_text(errors="ignore") for p in a.source.rglob("*.jsonl"))
    # The only machine-specific text is where the throwaway folder is (the chats' work folders).
    for form in (str(a.root), a.root.as_posix(), str(a.root).replace("\\", "\\\\")):
        blob = blob.replace(form, "<demo-root>")
    assert not re.search(r"[\w.+-]+@[\w-]+\.\w+", blob)  # no email addresses
    assert "yoshi" not in blob.lower() and "briones" not in blob.lower() and "stokar" not in blob.lower()
    assert "C:\\Users" not in blob and "/Users/" not in blob and "/home/yoshi" not in blob


def test_the_work_folders_the_chats_name_are_inside_the_demo_folder(tmp_path):
    demo = _demo(tmp_path)
    root = (tmp_path / "demo").resolve()
    cwds = [c for (c,) in _rows(demo, "SELECT cwd FROM sessions")]
    assert cwds and all(root in Path(c).resolve().parents for c in cwds)


def test_the_demo_has_its_own_claude_folder_with_the_logs_in_projects(tmp_path):
    demo = _demo(tmp_path)
    assert demo.source == demo.claude / "projects"
    assert list(demo.source.glob("*/*.jsonl"))
    assert list(demo.source.glob("*/*/subagents/*.jsonl"))
