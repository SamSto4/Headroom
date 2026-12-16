"""The days Claude Code's stats cache recorded, and the note that names the ones with no chats left.

Every date and count is made up. The cache is read for its dates only; a missing, odd or oversized
file means "no answer" and the note falls back to where Headroom's data starts.
"""

from __future__ import annotations

import json
import re
from datetime import timedelta

import pytest
from test_analytics_notes import BANNED, _card, _data, _note, _replies
from test_roadmap import NOW, at, prompt, reply, write_chat

from headroom.analytics import components, logs, period, roadmap, statscache


def _cache(folder, rows, **more):
    """A stats cache beside a `projects` folder: rows are (date, {model: tokens})."""
    doc = {"version": 5, "lastComputedDate": "2026-11-28",
           "dailyModelTokens": [{"date": d, "tokensByModel": m} for d, m in rows],
           "modelUsage": {"claude-x": {"inputTokens": 1}}, "hourCounts": {"9": 4}} | more
    (folder / statscache.CACHE).write_text(json.dumps(doc), encoding="utf-8")


def _day(days_ago):
    """The day `days_ago` before NOW, in NOW's own zone: what `coverage(now=NOW)` buckets by."""
    return (NOW - timedelta(days=days_ago)).astimezone(NOW.tzinfo).date().isoformat()


def _local(days_ago):
    """The same day in the computer's zone: what the route answers in."""
    return (NOW - timedelta(days=days_ago)).astimezone().date().isoformat()


# ── reading the file: dates only, and no answer rather than a guess ──

def test_it_returns_the_days_that_recorded_tokens(tmp_path):
    _cache(tmp_path, [("2026-03-09", {"claude-x": 500}), ("2026-03-10", {"claude-x": 7, "claude-y": 3})])
    assert statscache.days(tmp_path) == {"2026-03-09", "2026-03-10"}


def test_a_day_with_no_tokens_is_not_a_day_it_recorded(tmp_path):
    _cache(tmp_path, [("2026-03-09", {}), ("2026-03-10", {"claude-x": 0}), ("2026-03-11", {"claude-x": 4})])
    assert statscache.days(tmp_path) == {"2026-03-11"}


def test_a_nan_or_a_negative_count_adds_nothing(tmp_path):
    (tmp_path / statscache.CACHE).write_text(
        '{"dailyModelTokens": [{"date": "2026-03-09", "tokensByModel": {"m": NaN, "n": -5}}]}', encoding="utf-8")
    assert statscache.days(tmp_path) == set()


def test_a_cache_with_no_days_yet_is_an_answer(tmp_path):
    _cache(tmp_path, [])
    assert statscache.days(tmp_path) == set()


def test_it_hands_back_dates_and_nothing_else(tmp_path):
    _cache(tmp_path, [("2026-03-09", {"claude-x": 500})])
    found = statscache.days(tmp_path)
    assert all(isinstance(d, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", d) for d in found)


def test_no_file_is_no_answer(tmp_path):
    assert statscache.days(tmp_path) is None
    assert statscache.days(tmp_path / "nowhere") is None


@pytest.mark.parametrize("text", [
    "", "not json", "[]", "null", "42", "{}",
    '{"dailyModelTokens": {}}',
    '{"dailyModelTokens": "x"}',
    '{"dailyModelTokens": [1]}',
    '{"dailyModelTokens": [{"tokensByModel": {"m": 1}}]}',                            # no date
    '{"dailyModelTokens": [{"date": 20260309, "tokensByModel": {"m": 1}}]}',          # date not text
    '{"dailyModelTokens": [{"date": "9 Mar", "tokensByModel": {"m": 1}}]}',           # not a date
    '{"dailyModelTokens": [{"date": "2026-02-30", "tokensByModel": {"m": 1}}]}',      # no such day
    '{"dailyModelTokens": [{"date": "2026-03-09"}]}',                                 # no tokens
    '{"dailyModelTokens": [{"date": "2026-03-09", "tokensByModel": []}]}',
    '{"dailyModelTokens": [{"date": "2026-03-09", "tokensByModel": {"m": "9"}}]}',
    '{"dailyModelTokens": [{"date": "2026-03-09", "tokensByModel": {"m": true}}]}',
    '{"dailyModelTokens": [{"date": "2026-03-09", "tokensByModel": {"m": 1}}, "odd"]}',  # one odd row, odd file
])
def test_an_unexpected_file_is_no_answer(tmp_path, text):
    (tmp_path / statscache.CACHE).write_text(text, encoding="utf-8")
    assert statscache.days(tmp_path) is None


def test_a_file_that_is_not_text_is_no_answer(tmp_path):
    (tmp_path / statscache.CACHE).write_bytes(b"\xff\xfe\x00\x01")
    assert statscache.days(tmp_path) is None


def test_an_oversized_file_is_not_read(tmp_path, monkeypatch):
    _cache(tmp_path, [("2026-03-09", {"claude-x": 5})])
    monkeypatch.setattr(statscache, "MAX_BYTES", 10)
    assert statscache.days(tmp_path) is None


def test_a_folder_in_its_place_is_no_answer(tmp_path):
    (tmp_path / statscache.CACHE).mkdir()
    assert statscache.days(tmp_path) is None


# ── which folder: the one beside the projects Headroom was given ──

def test_it_reads_the_folder_that_holds_the_projects_folder(tmp_path):
    projects = tmp_path / "projects"
    projects.mkdir()
    _cache(tmp_path, [("2026-03-09", {"claude-x": 5})])
    assert statscache.days_beside(projects) == {"2026-03-09"}


def test_without_a_projects_folder_it_follows_claude_config_dir(tmp_path, monkeypatch):
    _cache(tmp_path, [("2026-03-10", {"claude-x": 5})])
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path))
    assert statscache.days_beside() == {"2026-03-10"}


def test_the_real_cache_is_not_read_when_a_projects_folder_is_given(tmp_path, monkeypatch):
    real = tmp_path / "real"
    real.mkdir()
    _cache(real, [("2026-03-09", {"claude-x": 5})])
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(real))
    mine = tmp_path / "mine" / "projects"
    mine.mkdir(parents=True)
    assert statscache.days_beside(mine) is None


# ── the days with nothing left, from Headroom's replies and the cache's days ──

def test_days_claude_recorded_and_headroom_has_no_reply_for_are_missing(tmp_path):
    rows = _replies(tmp_path, [200, 40, 2])
    have = {r.ts.astimezone(NOW.tzinfo).date().isoformat() for r in rows}
    gone = [_day(100), _day(99)]
    found = roadmap.coverage(rows, now=NOW, days=None, claude_days=have | set(gone))
    assert found["missing"] == sorted(gone)
    assert found["since"] == _day(200)


def test_a_day_with_a_reply_is_not_missing(tmp_path):
    rows = _replies(tmp_path, [200, 40, 2])
    day = rows[1].ts.astimezone(NOW.tzinfo).date().isoformat()
    assert "missing" not in roadmap.coverage(rows, now=NOW, days=None, claude_days={day})


def test_only_the_days_of_the_timeframe_count(tmp_path):
    rows = _replies(tmp_path, [200, 40, 2])
    cache = {_day(100), _day(20), _day(12), _day(3)}
    assert roadmap.coverage(rows, now=NOW, days=30, claude_days=cache) == {"missing": sorted({_day(20), _day(12), _day(3)})}
    assert roadmap.coverage(rows, now=NOW, days=7, claude_days=cache) == {"missing": [_day(3)]}


def test_a_day_after_today_is_not_missing(tmp_path):
    rows = _replies(tmp_path, [40, 2])
    tomorrow = (NOW + timedelta(days=2)).astimezone().date().isoformat()
    assert roadmap.coverage(rows, now=NOW, days=None, claude_days={tomorrow}) == {"since": _day(40)}


def test_a_timeframe_inside_the_data_has_a_note_when_days_are_missing(tmp_path):
    rows = _replies(tmp_path, [200, 2])
    found = roadmap.coverage(rows, now=NOW, days=30, claude_days={_day(10)})
    assert found == {"missing": [_day(10)]}  # no "since": the timeframe does not reach back to it


def test_nothing_missing_leaves_the_first_day_note_as_it_was(tmp_path):
    rows = _replies(tmp_path, [200, 40, 2])
    have = {r.ts.astimezone(NOW.tzinfo).date().isoformat() for r in rows}
    assert roadmap.coverage(rows, now=NOW, days=None, claude_days=have) == {"since": _day(200)}
    assert roadmap.coverage(rows, now=NOW, days=7, claude_days=have) is None


@pytest.mark.parametrize("cache", [None, set()])
def test_no_cache_days_means_the_old_note(tmp_path, cache):
    rows = _replies(tmp_path, [200, 40, 2])
    assert roadmap.coverage(rows, now=NOW, days=None, claude_days=cache) == {"since": _day(200)}
    assert roadmap.coverage(rows, now=NOW, days=7, claude_days=cache) is None


def test_no_replies_means_no_note_even_with_days(tmp_path):
    assert roadmap.coverage([], now=NOW, days=None, claude_days={_day(5)}) is None


def test_the_cache_is_compared_by_day_never_by_amount(tmp_path):
    rows = _replies(tmp_path, [200, 2])
    found = roadmap.coverage(rows, now=NOW, days=None, claude_days={_day(100)})
    assert set(found) <= {"since", "missing"}
    assert all(isinstance(d, str) for d in found["missing"])


def test_the_card_data_looks_at_the_whole_history_whatever_the_filter(tmp_path):
    write_chat(tmp_path, "-home-dev-recipe-app", "c1", [prompt("Old one", at(120)), reply(at(120), read=10)])
    write_chat(tmp_path, "-home-dev-shop", "c2", [prompt("New one", at(3), cwd="/home/dev/shop"), reply(at(3), read=10)])
    rows = logs.read_replies(tmp_path)
    old_day = rows[0].ts.astimezone(NOW.tzinfo).date().isoformat()
    shop = components._roadmap(rows, days=None, now=NOW, where={"project": "shop"}, claude_days={old_day, _day(60)})
    assert shop["coverage"]["missing"] == [_day(60)]  # the recipe-app day counts as a day Headroom has


def test_the_roadmap_asks_for_the_days_and_the_others_do_not():
    asked = {c.id for c in components.COMPONENTS if c.wants_claude_days}
    assert asked == {"token-roadmap"}


# ── the route ──

def _app(tmp_path, monkeypatch, rows):
    from headroom.web.app import create_app

    source, data = tmp_path / "projects", tmp_path / "data"
    source.mkdir()
    data.mkdir()
    monkeypatch.setenv("HEADROOM_DATA", str(data))
    monkeypatch.setattr(period, "now", lambda: NOW)
    write_chat(source, "-home-dev-recipe-app", "c1", [prompt("Old", at(45)), reply(at(45), read=10)])
    write_chat(source, "-home-dev-recipe-app", "c2", [prompt("New", at(2)), reply(at(2), read=10)])
    if rows is not None:
        _cache(tmp_path, rows)
    return create_app(source, data).test_client()


def test_the_route_names_the_days_the_cache_has_and_headroom_does_not(tmp_path, monkeypatch):
    client = _app(tmp_path, monkeypatch, [(_local(21), {"claude-x": 9}), (_local(20), {"claude-x": 9})])
    body = client.get("/api/analytics/token-roadmap?period=30d").get_json()
    assert body["coverage"] == {"missing": [_local(21), _local(20)]}
    assert client.get("/api/analytics/token-roadmap?period=7d").get_json()["coverage"] is None
    assert client.get("/api/analytics/token-roadmap?period=all").get_json()["coverage"]["missing"] == [_local(21), _local(20)]


def test_the_route_without_a_cache_says_only_where_the_data_starts(tmp_path, monkeypatch):
    client = _app(tmp_path, monkeypatch, None)
    body = client.get("/api/analytics/token-roadmap?period=all").get_json()
    assert body["coverage"] == {"since": _local(45)}


def test_the_route_with_an_odd_cache_says_only_where_the_data_starts(tmp_path, monkeypatch):
    client = _app(tmp_path, monkeypatch, None)
    (tmp_path / statscache.CACHE).write_text('{"dailyModelTokens": [1]}', encoding="utf-8")
    assert client.get("/api/analytics/token-roadmap?period=all").get_json()["coverage"] == {"since": _local(45)}


def test_the_route_never_reads_the_real_cache(tmp_path, monkeypatch):
    real = tmp_path / "real"
    real.mkdir()
    _cache(real, [(_local(21), {"claude-x": 9})])
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(real))
    client = _app(tmp_path, monkeypatch, None)
    assert client.get("/api/analytics/token-roadmap?period=all").get_json()["coverage"] == {"since": _local(45)}


# ── the note, drawn by the card ──

def test_the_note_names_the_days_as_runs():
    note = _note(_data(coverage={"missing": ["2026-03-05", "2026-03-06", "2026-03-09", "2026-03-12"]}))
    assert "4 days in this timeframe have no chats left to count, though Claude Code recorded activity on them" in note
    assert "5 to 6 Mar, 9 Mar and 12 Mar" in note


def test_one_day_reads_in_the_singular():
    note = _note(_data(coverage={"missing": ["2026-03-05"]}))
    assert "1 day in this timeframe has no chats left to count, though Claude Code recorded activity on it: 5 Mar." in note


def test_a_run_across_months_names_both():
    note = _note(_data(coverage={"missing": ["2026-02-27", "2026-02-28", "2026-03-01", "2026-03-02"]}))
    assert "27 Feb to 2 Mar" in note


def test_a_list_across_years_names_the_years():
    note = _note(_data(coverage={"missing": ["2025-12-30", "2026-01-02"]}))
    assert "30 Dec 2025 and 2 Jan 2026" in note


def test_a_long_list_names_the_first_runs_and_counts_the_rest():
    days = [f"2026-03-{d:02d}" for d in (2, 4, 6, 8, 10, 11, 12)]  # five runs, seven days
    note = _note(_data(coverage={"missing": days}))
    assert "7 days in this timeframe have no chats left" in note
    assert "2 Mar, 4 Mar, 6 Mar and 4 more days" in note
    assert "10 to 12 Mar" not in re.sub(r'title="[^"]*"', "", note)  # the full list is the tooltip only


def test_the_full_list_is_the_tooltip():
    days = [f"2026-03-{d:02d}" for d in (2, 4, 6, 8, 10, 11, 12)]
    note = _note(_data(coverage={"missing": days}))
    assert 'title="2 Mar 2026, 4 Mar 2026, 6 Mar 2026, 8 Mar 2026, 10 Mar 2026, 11 Mar 2026, 12 Mar 2026"' in note


def test_the_days_note_replaces_the_first_day_note():
    note = _note(_data(coverage={"since": "2026-03-01", "missing": ["2026-03-05"]}))
    assert "5 Mar" in note and "still keeps" not in note and "1 Mar" not in note


def test_no_missing_days_leaves_the_first_day_note():
    for more in ({"since": "2026-03-09"}, {"since": "2026-03-09", "missing": []}):
        assert "chats Claude Code still keeps, from 9 Mar 2026" in _note(_data(coverage=more))


def test_a_timeframe_inside_the_data_with_no_missing_days_has_no_note():
    note = _note(_data(coverage={}))
    assert "still keeps" not in note and "no chats left" not in note


def test_the_days_note_does_not_say_the_other_days_are_complete():
    note = _note(_data(coverage={"missing": ["2026-03-05"]}))
    assert not re.search(r"\b(everything|complete|all of|every other)\b", note, re.IGNORECASE)


def test_the_days_note_sits_with_the_lever_and_does_not_replace_it():
    lever = {"title": "Start fresh", "why": "Long chats.", "action": "Type /clear.", "saving": 5, "saving_of": "tokens"}
    note = _note(_data(lever=lever, coverage={"missing": ["2026-03-05"]}))
    assert "One thing to change: Start fresh" in note and "no chats left to count" in note


def test_an_empty_card_has_no_days_note():
    assert _note({"empty": True, "coverage": {"missing": ["2026-03-05"]}}) == ""


def test_the_days_are_set_as_text_not_markup():
    note = _note(_data(coverage={"missing": ["<img src=x onerror=alert(1)>", '"><script>x</script>']}))
    assert "<img" not in note and "<script" not in note


def test_the_days_note_follows_the_word_guide():
    note = _note(_data(coverage={"missing": ["2026-03-05", "2026-03-06", "2026-03-09"]}))
    text = re.sub(r"<[^>]+>", " ", note)
    assert not BANNED.search(text)
    assert "!" not in text


def test_the_card_still_runs_in_node():
    assert _card("console.log(JSON.stringify(typeof card.note))") == "function"
