"""Token counting from the store: exact sums of Claude's own numbers, each reply credited to one
prompt, sub-agents marked but rolled into their chat's project (Pompy's rules, Headroom's shape).

The Token roadmap reads these replies instead of re-reading every log, and must not change.
"""

import importlib
import json
import shutil
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

import pytest

from headroom.analytics import logs, roadmap

LOGS = Path(__file__).parent / "fixtures" / "claude_logs"
EXPECTED = json.loads((LOGS / "expected.json").read_text(encoding="utf-8"))
SUMS = "SUM(input_tokens + output_tokens + cache_read_tokens + cache_creation_tokens)"


@pytest.fixture
def setup(tmp_path):
    source = tmp_path / "projects"
    shutil.copytree(LOGS / "projects", source)
    importlib.import_module("headroom.ingest").ingest(source, tmp_path / "data")
    conn = sqlite3.connect(tmp_path / "data" / "headroom.db")
    tokens = importlib.import_module("headroom.analytics.tokens")
    yield source, conn, tokens
    conn.close()


def test_every_reply_matches_the_answer_key(setup):
    _, conn, tokens = setup
    got = {r.message_id: r for r in tokens.read_replies(conn)}
    want = {k: v for k, v in EXPECTED["replies"].items() if not k.startswith("_")}
    assert set(got) == set(want)
    for mid, w in want.items():
        r = got[mid]
        assert (r.chat_id, r.context_id, r.project, r.helper) == (
            w["chat_id"],
            w["context_id"],
            w["project"],
            w["helper"],
        ), mid
        assert r.prompt_no == w["prompt_no"], mid
        assert (r.cached, r.new, r.cache_write_1h) == (
            w["cached"],
            w["new"],
            w["cache_write_1h"],
        ), mid


def test_totals_are_the_stored_numbers_nothing_estimated(setup):
    _, conn, tokens = setup
    replies = tokens.read_replies(conn)
    own = conn.execute(f"SELECT {SUMS} FROM turns WHERE ts IS NOT NULL").fetchone()[0]
    helpers = conn.execute(f"SELECT {SUMS} FROM agent_turns").fetchone()[0]
    assert sum(r.cached + r.new for r in replies if not r.helper) == own > 0
    assert sum(r.cached + r.new for r in replies if r.helper) == helpers > 0


def test_replies_are_oldest_first(setup):
    _, conn, tokens = setup
    times = [r.ts for r in tokens.read_replies(conn)]
    assert times == sorted(times) and all(t.tzinfo for t in times)


def test_same_counts_as_reading_the_logs_directly(setup):
    """The store gives the same tokens as today's full read; only the prompt count is better."""
    source, conn, tokens = setup

    def key(r):
        return (
            r.message_id,
            r.chat_id,
            r.context_id,
            r.project,
            r.helper,
            r.ts,
            r.cache_read,
            r.cache_write,
            r.input,
            r.output,
            r.cache_write_1h,
        )

    assert sorted(map(key, tokens.read_replies(conn))) == sorted(
        map(key, logs.read_replies(source))
    )


def test_the_token_roadmap_does_not_change(setup):
    source, conn, tokens = setup
    now = datetime(2026, 4, 3, 12, tzinfo=UTC)
    from_store = roadmap.build(tokens.read_replies(conn), now=now)
    from_logs = roadmap.build(logs.read_replies(source), now=now)
    assert from_store == from_logs and not from_store["empty"]


def test_the_analytics_page_reads_the_store(monkeypatch, tmp_path):
    from headroom.web import server

    monkeypatch.setenv("HEADROOM_SOURCE", str(LOGS / "projects"))
    monkeypatch.setenv("HEADROOM_DATA", str(tmp_path / "data"))
    data = json.loads(server.component_json("token-roadmap"))
    assert "empty" in data
    assert (tmp_path / "data" / "headroom.db").exists()
    assert (tmp_path / "data" / "raw").is_dir()
