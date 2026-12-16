"""The line on the Analytics page's big card (a single line of the picked tile's number over
time): every built card answers its headline number per day, or per hour on Day,
as `series` from one helper (`period.series`). Counts and times only. Made-up data."""

import os
import time
from datetime import UTC, datetime, timedelta

import pytest
from test_cost_cards import _chat, _task
from test_cost_cards import _turn as _cost_turn
from test_holds import write
from test_moments import _full_chat
from test_usage_cards import _turn as _usage_turn

from headroom import store
from headroom.analytics import (
    cost,
    holds,
    limits,
    moments,
    nudges,
    period,
    roadmap,
    usage,
)
from headroom.analytics.logs import Reply

NOW = datetime(2026, 5, 10, 12, 0, tzinfo=UTC)


@pytest.fixture
def utc_zone():
    """The computer's zone set to UTC, so local days are UTC days here; then put back."""
    if not hasattr(time, "tzset"):
        pytest.skip("time.tzset is POSIX only")
    before = os.environ.get("TZ")
    os.environ["TZ"] = "UTC0"
    time.tzset()
    yield
    if before is None:
        os.environ.pop("TZ", None)
    else:
        os.environ["TZ"] = before
    time.tzset()


in_utc = pytest.mark.usefixtures("utc_zone")  # the card tests; the helper's own pass tz=UTC and run anywhere


def _points(s):
    return [(p["t"], p["value"]) for p in s["points"]]


# ---------- the helper ----------


def test_a_week_starts_on_the_day_its_window_starts_so_the_line_holds_every_event_counted():
    # The window is the last 7 x 24 hours (from 3 May, noon): its first day is a part day.
    events = [
        ("2026-05-10T11:00:00Z", 2),
        ("2026-05-10T09:00:00.000Z", 1),
        (datetime(2026, 5, 4, 8, 0, tzinfo=UTC), 5),
        ("2026-05-03T13:00:00", 7),  # inside the 7 x 24 hours, on the window's first (part) day
        ("2026-05-03T11:00:00Z", 6),  # before the window
        ("2026-05-10T13:00:00Z", 9),  # after now
        ("2026-04-01T10:00:00Z", 9),  # long before
    ]
    s = period.series(events, 7, NOW, tz=UTC)
    assert s["unit"] == "day"
    assert _points(s) == [("2026-05-03", 7), ("2026-05-04", 5), ("2026-05-05", 0), ("2026-05-06", 0),
                          ("2026-05-07", 0), ("2026-05-08", 0), ("2026-05-09", 0), ("2026-05-10", 3)]
    assert len(period.series([], 30, NOW, tz=UTC)["points"]) == 31


def test_day_is_one_point_an_hour_from_local_midnight_to_now():
    s = period.series([("2026-05-10T00:30:00Z", 1), ("2026-05-10T11:59:00Z", 4), ("2026-05-09T23:00:00Z", 8)],
                      period.TODAY, NOW, tz=UTC)
    assert s["unit"] == "hour"
    assert [p["t"] for p in s["points"]] == [f"2026-05-10T{h:02d}:00" for h in range(13)]
    assert s["points"][0]["value"] == 1 and s["points"][11]["value"] == 4 and sum(p["value"] for p in s["points"]) == 5


def test_everything_starts_on_the_first_day_and_stops_at_a_year():
    s = period.series([("2026-05-08T10:00:00Z", 1)], None, NOW, tz=UTC)
    assert _points(s) == [("2026-05-08", 1), ("2026-05-09", 0), ("2026-05-10", 0)]
    assert len(period.series([("2020-01-01T10:00:00Z", 1)], None, NOW, tz=UTC)["points"]) == period.SERIES_CAP
    assert _points(period.series([], None, NOW, tz=UTC)) == [("2026-05-10", 0)]


def test_a_line_over_everything_says_when_it_left_days_off():
    assert period.series([("2026-05-08T10:00:00Z", 1)], None, NOW, tz=UTC)["capped"] is False
    capped = period.series([("2020-01-01T10:00:00Z", 1), ("2026-05-09T10:00:00Z", 1)], None, NOW, tz=UTC)
    assert capped["capped"] is True and capped["points"][0]["t"] == "2025-05-11"
    assert "capped" not in period.series([("2020-01-01T10:00:00Z", 1)], 7, NOW, tz=UTC)


def test_a_day_with_nothing_can_be_none_and_a_card_reduces_its_own_way():
    s = period.series([("2026-05-10T09:00:00Z", 4), ("2026-05-10T10:00:00Z", 8)], 2, NOW, tz=UTC,
                      reduce=lambda vs: max(vs) if vs else None)
    assert _points(s) == [("2026-05-08", None), ("2026-05-09", None), ("2026-05-10", 8)]


def test_the_change_is_on_the_same_stretch_one_period_earlier():
    events = [("2026-05-09T10:00:00Z", 3), ("2026-05-02T10:00:00Z", 2)]
    s = period.series(events, 7, NOW, tz=UTC, previous=True)
    assert s["previous"] == 2 and s["change_pct"] == 50.0
    today = period.series([("2026-05-10T10:00:00Z", 1), ("2026-05-09T11:00:00Z", 4), ("2026-05-09T13:00:00Z", 9)],
                          period.TODAY, NOW, tz=UTC, previous=True)
    assert today["previous"] == 4 and today["change_pct"] == -75.0  # yesterday by this time
    assert "previous" not in period.series(events, None, NOW, tz=UTC, previous=True)
    assert period.series([("2026-05-09T10:00:00Z", 3)], 7, NOW, tz=UTC, previous=True)["change_pct"] is None


# ---------- each card's line (the data functions use the computer's zone: set to UTC) ----------


def _reply(ts, tokens, helper=False):
    return Reply(f"m-{ts.isoformat()}-{helper}", "c", "c", "p", helper, ts, tokens, 0, 0, 0, 0, 1)


@in_utc
def test_the_roadmap_line_is_tokens_per_day_and_per_hour_today():
    replies = [_reply(NOW - timedelta(hours=1), 100), _reply(NOW - timedelta(days=1), 40, helper=True)]
    built = roadmap.build(replies, now=NOW, days=7)
    assert built["series"]["unit"] == "day" and built["series"]["points"][-2:] == [
        {"t": "2026-05-09", "value": 40}, {"t": "2026-05-10", "value": 100}]
    hourly = roadmap.build(replies, now=NOW, days=period.TODAY)["series"]
    assert hourly["unit"] == "hour" and hourly["points"][11] == {"t": "2026-05-10T11:00", "value": 100}


@in_utc
def test_the_holds_line_is_holds_per_day_with_the_change(tmp_path):
    entries = [{"t": "2026-05-10T09:00:00.000Z", "event": "hold"}, {"t": "2026-05-10T09:01:00.000Z", "event": "sent_same"},
               {"t": "2026-05-08T09:00:00.000Z", "event": "hold"}, {"t": "2026-05-01T09:00:00.000Z", "event": "hold"},
               {"t": "2026-05-01T10:00:00.000Z", "event": "hold"}, {"t": "2026-05-01T11:00:00.000Z", "event": "tip"}]
    write(tmp_path, "chat-a", entries)
    s = holds.summarize(holds.read(tmp_path), 7, NOW)["series"]
    assert _points(s)[-3:] == [("2026-05-08", 1), ("2026-05-09", 0), ("2026-05-10", 1)]
    assert s["previous"] == 2 and s["change_pct"] == 0.0


@in_utc
def test_the_limit_hits_line_is_hits_per_day(tmp_path):
    conn = store.connect(tmp_path / store.DB_NAME)
    for uuid, ts, limit in (("a", "2026-05-10T08:00:00Z", "five_hour"), ("b", "2026-05-10T08:05:00Z", "five_hour"),
                            ("c", "2026-05-09T08:00:00Z", "seven_day")):
        conn.execute("INSERT INTO limit_hits VALUES (?,?,?,?,?)", (uuid, "s", ts, limit, None))
    s = limits.summarize(conn, days=7, now=NOW)["series"]
    conn.close()
    assert _points(s)[-2:] == [("2026-05-09", 1), ("2026-05-10", 1)]  # two records, one hit


@in_utc
def test_the_nudges_line_is_nudges_shown_per_day():
    base = {"nudge_id": "made-up", "skill": "caveman", "session": "x"}
    entries = [{**base, "t": "2026-05-10T09:00:00.000Z", "event": "nudge", "shown": True},
               {**base, "t": "2026-05-10T09:10:00.000Z", "event": "nudge", "shown": False},
               {**base, "t": "2026-05-09T09:00:00.000Z", "event": "nudge", "shown": True},
               {**base, "t": "2026-05-09T09:01:00.000Z", "event": "nudge_accepted", "shown": True}]
    s = nudges.build(entries, 7, NOW)["series"]
    assert _points(s)[-2:] == [("2026-05-09", 1), ("2026-05-10", 1)]


@pytest.fixture
def conn(tmp_path):
    c = store.connect(tmp_path / store.DB_NAME)
    yield c
    c.close()


@in_utc
def test_the_moments_line_counts_both_kinds_per_day(conn):
    _full_chat(conn, "a", "shop", carried=50_000, replies=2, clock="09")  # on 9 May (test_cost_cards' DAY)
    log = [{"t": "2026-05-10T09:00:00.000Z", "event": "hold", "session": "x", "missing": []},
           {"t": "2026-05-10T09:01:00.000Z", "event": "sent_same", "session": "x"}]
    s = moments.find(conn, log, days=7, now=NOW)["series"]
    assert _points(s)[-2:] == [("2026-05-09", 1), ("2026-05-10", 1)]


@in_utc
def test_the_model_usage_line_is_the_top_model_s_share_per_day(conn):
    _usage_turn(conn, 1, "2026-05-09T10:00:00Z", "claude-opus-5-5", 300)
    _usage_turn(conn, 2, "2026-05-09T11:00:00Z", "claude-haiku-5-5", 100, table="agent_turns")
    _usage_turn(conn, 3, "2026-05-10T10:00:00Z", "claude-opus-5-5", 500)
    built = usage.model_usage(conn, days=7, now=NOW)
    assert built["models"][0]["model"] == "Opus 5.5"
    assert _points(built["series"])[-3:] == [("2026-05-08", None), ("2026-05-09", 75), ("2026-05-10", 100)]


@in_utc
def test_the_session_length_line_is_the_median_chat_per_day_by_the_day_it_started():
    def r(chat, ts):
        return Reply(f"{chat}-{ts.isoformat()}", chat, chat, "p", False, ts, 10, 0, 0, 0, 0, 1)

    day = datetime(2026, 5, 9, 9, 0, tzinfo=UTC)
    replies = [r("a", day), r("a", day + timedelta(minutes=20)),  # 20 min
               r("b", day + timedelta(hours=2)), r("b", day + timedelta(hours=2, minutes=10)),  # 10 min
               r("c", NOW - timedelta(minutes=5)), r("c", NOW)]  # 5 min, today
    s = usage.session_length(replies, days=7, now=NOW)["series"]
    assert _points(s)[-3:] == [("2026-05-08", None), ("2026-05-09", 15), ("2026-05-10", 5)]


@in_utc
def test_the_startup_weight_line_is_the_median_start_per_day(conn):
    _cost_turn(conn, "a", 1, "09:00", write=20_000)
    _cost_turn(conn, "b", 1, "10:00", write=30_000)
    _cost_turn(conn, "c", 1, "09:00", write=10_000, day="2026-05-10")
    s = cost.startup_weight(conn, days=7, now=NOW)["series"]
    assert _points(s)[-3:] == [("2026-05-08", None), ("2026-05-09", 25_000), ("2026-05-10", 10_000)]


@in_utc
def test_the_context_tax_line_is_the_share_re_read_per_day(conn):
    _chat(conn, "a", "shop")
    _task(conn, "a", 1, "09:00", met=6)
    _cost_turn(conn, "a", 1, "09:01", write=10_000)  # the startup
    _cost_turn(conn, "a", 2, "09:02", read=10_000, write=40_000)  # task 1 leaves 40k
    _task(conn, "a", 2, "09:30", met=6)
    _cost_turn(conn, "a", 3, "09:31", read=50_000, write=1_000, out=100)  # re-reads 40k of task 1
    _cost_turn(conn, "b", 1, "09:00", write=99_000, day="2026-05-10")  # another chat, nothing carried
    s = cost.context_tax(conn, days=7, now=NOW)["series"]
    # 9 May: 40k re-read of 111.1k read and written that day; 10 May: nothing carried.
    assert _points(s)[-2:] == [("2026-05-09", 36), ("2026-05-10", 0)]
    assert _points(s)[-3][1] is None  # no reply that day


@in_utc
def test_an_empty_store_still_answers_a_line(conn):
    for built in (cost.startup_weight(conn, days=7, now=NOW), cost.context_tax(conn, days=7, now=NOW),
                  usage.model_usage(conn, days=7, now=NOW), limits.summarize(conn, days=7, now=NOW),
                  moments.find(conn, [], days=7, now=NOW), usage.session_length([], days=7, now=NOW),
                  roadmap.build([], now=NOW, days=7), holds.summarize([], 7, NOW), nudges.build([], 7, NOW)):
        assert len(built["series"]["points"]) == 8, built  # 3 May (from noon) to 10 May


@in_utc
def test_everything_on_the_roadmap_starts_on_the_first_reply_s_own_day():
    # A first reply late on 8 May, seen at noon on 10 May: under 2 x 24 hours ago, but 3 days.
    from headroom.analytics import components

    built = components._roadmap([_reply(datetime(2026, 5, 8, 20, 0, tzinfo=UTC), 7)], days=None, now=NOW)
    assert _points(built["series"]) == [("2026-05-08", 7), ("2026-05-09", 0), ("2026-05-10", 0)]
    assert built["period"]["start"] == "2026-05-08"


# ---------- the line holds what the number counts ----------

# Inside each window: today (two), the Week's part first day (3 May after noon), the Month's (10 Apr
# after noon), and one for All time only. Plus one just before the Week's window starts.
WHEN = ["2026-05-10T11:00:00.000Z", "2026-05-10T01:00:00.000Z", "2026-05-03T18:00:00.000Z",
        "2026-05-03T11:00:00.000Z", "2026-04-10T18:00:00.000Z", "2026-01-15T10:00:00.000Z"]


def _total(series):
    return sum(p["value"] for p in series["points"])


def _timeframes():
    from headroom.web.app import PERIODS

    return [days for days, _label in PERIODS.values()]


@in_utc
@pytest.mark.parametrize("days", _timeframes())
def test_every_count_metric_s_line_adds_up_to_its_number(days, tmp_path, conn):
    """The additive metrics only: the four token ones, Holds, Limit hits, Nudges shown and Moments.
    The others (a median or a share per day) have no total to compare. Each number is read the way
    its card script reads it."""
    from headroom.analytics import components

    replies = [Reply(f"m{i}", "c", "c", "p", i % 2 == 1, period.parse(t), 100, 20, 5, 5, 0, 1) for i, t in enumerate(WHEN)]
    d = components._roadmap(replies, days, now=NOW)
    t, sub = d.get("total") or {"total": 0, "cached": 0, "new": 0}, d.get("helpers") or {"total": 0}
    assert _total(d["series"]) == t["total"]
    assert _total(d["parts"]["cached"]) == t["cached"] and _total(d["parts"]["new"]) == t["new"]
    assert _total(d["parts"]["sub_agents"]) == sub["total"]

    log = tmp_path / "mod-log"
    write(log, "chat-a", [{"t": w, "event": "hold", "missing": []} for w in WHEN])
    d = holds.summarize(holds.read(log), days, NOW)
    assert _total(d["series"]) == d["holds"]

    base = {"nudge_id": "made-up", "skill": "caveman", "session": "x", "event": "nudge", "shown": True}
    d = nudges.build([{**base, "t": w} for w in WHEN], days, NOW)
    assert _total(d["series"]) == sum(n["shown"] for n in d["nudges"])

    for i, w in enumerate(WHEN):
        conn.execute("INSERT INTO limit_hits VALUES (?,?,?,?,?)", (f"h{i}", "s", w, "five_hour", None))
    d = limits.summarize(conn, days=days, now=NOW)
    assert _total(d["series"]) == d["hits"]

    _full_chat(conn, "a", "shop", carried=50_000, replies=2, clock="09")  # on 9 May
    entries = [e for i, w in enumerate(WHEN) for e in (
        {"t": w, "event": "hold", "session": f"x{i}", "missing": []},
        {"t": w.replace(":00.000Z", ":30.000Z"), "event": "sent_same", "session": f"x{i}"})]
    d = moments.find(conn, entries, days=days, now=NOW)
    assert _total(d["series"]) == d["held"]["count"] + d["carried"]["count"]
