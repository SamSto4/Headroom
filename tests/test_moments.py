"""Moments where you could have done X: a held prompt sent unchanged, and a new task
started in a chat already full of earlier work. Made-up data; no prompt text ever leaves the store."""

import json
from datetime import UTC, datetime

import pytest
from test_cost_cards import _chat, _task, _turn
from test_holds import write

from headroom import store
from headroom.analytics import components, moments
from headroom.rubric import RULES
from headroom.web.app import create_app

NOW = datetime(2026, 5, 10, 12, 0, tzinfo=UTC)
SECRET = "zebra-quartz-made-up-prompt-words"


def _e(day, clock, event, **fields):
    return {"t": f"2026-05-{day:02d}T{clock}:00.000Z", "event": event, **fields}


@pytest.fixture
def conn(tmp_path):
    c = store.connect(tmp_path / store.DB_NAME)
    yield c
    c.close()


# ---------- Held, sent unchanged ----------


def test_a_held_prompt_sent_unchanged_is_a_moment_with_links_to_its_missing_steps(conn, tmp_path):
    _chat(conn, "a", "shop")
    log = [
        _e(9, "09:00", "hold", score10=1.4, met=1, missing=["where", "done", "not-a-point"], rules_version=RULES.version),
        _e(9, "09:01", "sent_same"),
        _e(9, "10:00", "hold", score10=2.9, met=2, missing=["goal"]),
        _e(9, "10:01", "sent_edited", score10=7.1, verdict="silent"),  # edited: not a miss
        _e(9, "11:00", "hold", score10=2.0, missing=["plan"]),
        _e(9, "11:02", "dismiss"),  # left it: not a miss
    ]
    write(tmp_path / "mod-log", "a", log)
    found = moments.find(conn, moments.read_log(tmp_path), days=7, now=NOW)
    held = found["held"]
    assert held["count"] == 1
    row = held["rows"][0]
    assert row["t"] == "2026-05-09T09:01:00.000Z" and row["project"] == "shop" and row["score10"] == 1.4
    # Only real rubric points become steps, each linked to the Plan and write page.
    assert row["missing"] == [
        {"point": "where", "title": "Where", "step": "/plan#step-where"},
        {"point": "done", "title": "Finished product", "step": "/plan#step-done"},
    ]


def test_held_moments_are_newest_first_inside_the_timeframe_and_capped(conn, tmp_path):
    log = []
    for minute in range(12):
        log += [_e(9, f"09:{minute:02d}", "hold", score10=1.4, missing=["goal"]),
                _e(9, f"09:{minute:02d}", "sent_same")]
    log += [_e(1, "09:00", "hold", score10=1.4, missing=["goal"]), _e(1, "09:01", "sent_same")]  # 9 days ago
    write(tmp_path / "mod-log", "b", log)
    found = moments.find(conn, moments.read_log(tmp_path), days=7, now=NOW)
    assert found["held"]["count"] == 12
    assert len(found["held"]["rows"]) == moments.MAX_ROWS
    assert found["held"]["rows"][0]["t"] > found["held"]["rows"][-1]["t"]
    assert found["held"]["left_off"] == 12 - moments.MAX_ROWS
    assert found["held"]["rows"][0]["project"] == ""  # a chat the store doesn't know


def test_a_sent_unchanged_with_no_hold_before_it_is_not_a_moment(conn, tmp_path):
    write(tmp_path / "mod-log", "c", [_e(9, "09:00", "sent_same")])
    assert moments.find(conn, moments.read_log(tmp_path), days=7, now=NOW)["held"]["count"] == 0


# ---------- New task in a full chat ----------


def _full_chat(conn, chat, project, carried, replies, clock):
    """Task 1 leaves `carried` tokens past a 10k startup; task 2 then gets `replies` replies."""
    _chat(conn, chat, project)
    _task(conn, chat, 1, f"{clock}:00", met=6)
    _turn(conn, chat, 1, f"{clock}:01", write=10_000)
    _turn(conn, chat, 2, f"{clock}:02", read=10_000 + carried - 1_000, out=1_000)
    _task(conn, chat, 2, f"{clock}:30", met=6)
    for n in range(replies):
        _turn(conn, chat, 3 + n, f"{clock}:{31 + n}", read=10_000 + carried + 5_000, out=100)


def test_new_tasks_in_a_full_chat_rank_by_what_clear_could_have_saved(conn, tmp_path):
    _full_chat(conn, "a", "shop", carried=50_000, replies=2, clock="09")  # 100k re-read
    _full_chat(conn, "b", "notes", carried=20_000, replies=10, clock="10")  # 200k re-read
    _full_chat(conn, "c", "shop", carried=0, replies=3, clock="11")  # carried nothing: no moment
    found = moments.find(conn, [], days=7, now=NOW)
    full = found["carried"]
    assert full["count"] == 2
    assert [r["project"] for r in full["rows"]] == ["notes", "shop"]
    assert full["rows"][0] == {"t": "2026-05-09T10:30:00Z", "project": "notes", "carried": 20_000,
                               "replies": 10, "saving": 200_000}
    assert full["saving"] == 300_000
    assert full["left_off"] == 0


def test_the_full_chat_list_is_capped_and_says_how_many_were_left_off(conn):
    for i in range(moments.MAX_ROWS + 3):
        _full_chat(conn, f"x{i}", "shop", carried=10_000 + i, replies=1, clock=f"{i:02d}")
    full = moments.find(conn, [], days=7, now=NOW)["carried"]
    assert full["count"] == moments.MAX_ROWS + 3
    assert len(full["rows"]) == moments.MAX_ROWS and full["left_off"] == 3
    assert full["rows"][0]["carried"] == 10_000 + moments.MAX_ROWS + 2


def test_nothing_missed_is_empty(conn):
    found = moments.find(conn, [], days=7, now=NOW)
    assert found["empty"] is True and found["held"]["count"] == 0 and found["carried"]["count"] == 0


def test_with_no_store_the_held_moments_still_show(tmp_path):
    write(tmp_path / "mod-log", "a", [_e(9, "09:00", "hold", score10=1.4, missing=["goal"]), _e(9, "09:01", "sent_same")])
    found = moments.find(None, moments.read_log(tmp_path), days=7, now=NOW)
    assert found["held"]["count"] == 1 and found["carried"]["count"] == 0 and not found["empty"]


# ---------- The card ----------


def test_moments_is_a_built_card_with_an_overview_tile():
    card = {c.id: c for c in components.COMPONENTS}["moments"]
    assert card.built
    tile = card.headline
    assert tile({"empty": True, "held": {"count": 0}, "carried": {"count": 0, "saving": 0}}) == ("–", "Nothing missed")
    big, small = tile({"empty": False, "held": {"count": 2}, "carried": {"count": 3, "saving": 1_250_000}})
    assert big == "5" and small == "2 held prompts sent unchanged · /clear could have saved about 1.2M"


def test_the_route_never_sends_prompt_text(tmp_path, monkeypatch):
    source, data = tmp_path / "projects", tmp_path / "data"
    source.mkdir()
    data.mkdir()
    monkeypatch.setenv("HEADROOM_DATA", str(data))
    conn = store.connect(data / store.DB_NAME)
    _full_chat(conn, "a", "shop", carried=50_000, replies=2, clock="09")
    today = datetime.now(UTC).strftime("%Y-%m-%d")
    conn.execute("UPDATE prompts SET text = ?, own_text = ?", (SECRET, SECRET))
    conn.execute("UPDATE prompts SET ts = ? || substr(ts, 11)", (today,))
    conn.execute("UPDATE turns SET ts = ? || substr(ts, 11)", (today,))
    conn.commit()
    conn.close()
    write(data / "mod-log", "a", [{"t": f"{today}T09:00:00.000Z", "event": "hold", "score10": 1.4, "missing": ["goal"]},
                                 {"t": f"{today}T09:01:00.000Z", "event": "sent_same"}])
    client = create_app(source, data).test_client()
    body = client.get("/api/analytics/moments?period=7d").get_json()
    assert body["held"]["count"] == 1 and body["carried"]["count"] == 1
    assert SECRET not in json.dumps(body)


def test_a_held_score_from_older_rules_is_not_shown_next_to_new_ones(conn, tmp_path):
    """Scoring v5: an entry logged before rules version 5 has no `rules_version`; its
    score is on the old scale, so the moment shows no score rather than mix the two."""
    log = [
        _e(9, "09:00", "hold", score10=1.4, met=1, missing=["where"]),
        _e(9, "09:01", "sent_same"),
        _e(9, "10:00", "hold", score10=1.2, met=1, missing=["where"], rules_version=RULES.version),
        _e(9, "10:01", "sent_same"),
    ]
    write(tmp_path / "mod-log", "a", log)
    rows = moments.find(conn, moments.read_log(tmp_path), days=7, now=NOW)["held"]["rows"]
    assert [r["score10"] for r in rows] == [1.2, None]
