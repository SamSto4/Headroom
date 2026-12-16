"""`headroom scores`: the summary of stored prompt scores (made-up store; counts only)."""

import json
from datetime import UTC, datetime

import pytest

from headroom import cli, store
from headroom.analytics.scores import report, summarize
from headroom.rubric import RULES

NOW = datetime(2026, 5, 10, 12, 0, tzinfo=UTC)
PROMPT_TEXT = "a made-up prompt that must never be printed"


def _add(conn, n, ts, verdict, role, met_points=()):
    """One typed prompt and its score; `met_points` are the points it met."""
    uuid = f"u{n}"
    conn.execute(
        "INSERT INTO prompts (uuid, session_id, ts, kind, text, own_text) VALUES (?,?,?,?,?,?)",
        (uuid, "s1", ts, "typed", PROMPT_TEXT, PROMPT_TEXT),
    )
    is_task = role == "task"
    met = len(met_points)
    conn.execute(
        """INSERT INTO prompt_scores (uuid, session_id, rules_version, verdict, role, met, score10,
               goal, "where", context, done, example, constraints, plan)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            uuid, "s1", RULES.version, verdict, role,
            met if is_task else None,
            round(met / 7 * 10, 1) if is_task else None,
            *[(int(p in met_points) if is_task else None) for p in RULES.points],
        ),
    )


@pytest.fixture
def conn(tmp_path):
    c = store.connect(tmp_path / store.DB_NAME)
    _add(c, 1, "2026-05-01T10:00:00Z", "hold", "task", ["goal"])
    _add(c, 2, "2026-05-01T10:01:00Z", "bypass", "reply")
    _add(c, 3, "2026-05-01T10:02:00Z", "hold", "vague_rejection")
    _add(c, 4, "2026-05-09T09:00:00Z", "nudge", "task", ["goal", "where", "done"])
    _add(c, 5, "2026-05-09T09:05:00Z", "silent", "task", ["goal", "where", "done", "context", "plan"])
    _add(c, 6, "2026-05-09T09:10:00Z", "pass", "task", ["goal", "where"])
    _add(c, 7, "2026-05-09T09:15:00Z", "bypass", "quick_ask")
    c.commit()
    yield c
    c.close()


def test_counts_averages_and_most_missed(conn):
    s = summarize(conn, now=NOW)
    assert (s["typed"], s["tasks"], s["replies"], s["questions"], s["vague_rejections"]) == (7, 4, 1, 1, 1)
    assert s["average"] == round((1.4 + 4.3 + 7.1 + 2.9) / 4, 1)
    assert (s["complex"], s["held"], s["tip"], s["quiet"], s["small"]) == (3, 1, 1, 1, 1)
    assert s["complex_average"] == round((1.4 + 4.3 + 7.1) / 3, 1)
    missed = {m["point"]: m["missed"] for m in s["most_missed"]}
    assert missed == {"goal": 0, "where": 1, "context": 3, "done": 2, "example": 4, "constraints": 4, "plan": 3}
    assert [m["point"] for m in s["most_missed"]][:2] == ["example", "constraints"]  # ties: rubric order
    assert (s["first"], s["last"]) == ("2026-05-01", "2026-05-09")


def test_days_keeps_only_recent_prompts(conn):
    s = summarize(conn, days=3, now=NOW)
    assert (s["typed"], s["tasks"], s["held"]) == (4, 3, 0)
    assert s["first"] == "2026-05-09"


def test_report_is_readable_and_has_no_prompt_text(conn):
    text = report(summarize(conn, now=NOW))
    assert "Typed prompts scored: 7" in text
    assert "held 1 (33%), tip 1 (33%), quiet 1 (33%)" in text
    assert "Example" in text and "Points missed most (of 4 tasks)" in text
    assert PROMPT_TEXT not in text
    assert report(summarize(conn, days=3, now=NOW)).startswith("Prompt scores (last 3 days: ")
    assert report(summarize(conn, days=1, now=NOW)).startswith("Prompt scores (last 1 day")


def test_empty_store(tmp_path):
    c = store.connect(tmp_path / store.DB_NAME)
    assert "no typed prompts scored yet" in report(summarize(c))
    c.close()


def test_the_command_ingests_then_prints(capsys, monkeypatch, tmp_path):
    from test_rubric_history import _chat

    source = tmp_path / "projects" / "-shop"
    source.mkdir(parents=True)
    (source / "sess-score.jsonl").write_text(
        "".join(json.dumps(r) + "\n" for r in _chat("/nowhere")), encoding="utf-8"
    )
    monkeypatch.setenv("HEADROOM_SOURCE", str(tmp_path / "projects"))
    monkeypatch.setenv("HEADROOM_DATA", str(tmp_path / "data"))
    assert cli.main(["scores"]) == 0
    out = capsys.readouterr().out
    assert "Typed prompts scored: 4" in out
    assert "Let's make a web page" not in out
    assert cli.main(["scores", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["held"] == 2  # "make a web page" and "fix the crash in two files"
    assert cli.main(["scores", "--days", "0"]) == 2
