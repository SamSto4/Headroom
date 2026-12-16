"""The Analytics page's "Today" is since midnight in the computer's local time zone, not the last
24 hours; 7d is still the last 7 x 24 hours. A fixed clock and a fixed zone, made-up
data only.

The local time is 09:00 on Mon 7 Dec 2026 at UTC-5 (14:00 UTC). A reply at 23:30 local the night
before (04:30 UTC, the same UTC day) is not today; one at 00:10 local (05:10 UTC) is."""

import os
import time
from datetime import UTC, datetime, timedelta, timezone

import pytest
from test_holds import write
from test_roadmap import prompt, reply, write_chat

from headroom.analytics import period
from headroom.web.app import create_app

NOW = datetime(2026, 12, 7, 14, 0, tzinfo=UTC)  # 09:00 at UTC-5
MIDNIGHT = datetime(2026, 12, 7, 5, 0, tzinfo=UTC)  # 00:00 at UTC-5
LATE_YESTERDAY = datetime(2026, 12, 7, 4, 30, tzinfo=UTC)  # 23:30 local on Sun 6 Dec
EARLY_TODAY = datetime(2026, 12, 7, 5, 10, tzinfo=UTC)  # 00:10 local
YESTERDAY_MORNING = datetime(2026, 12, 6, 13, 0, tzinfo=UTC)  # 08:00 local on Sun 6 Dec
WEEK_IN = NOW - timedelta(days=7) + timedelta(minutes=30)  # 6 days 23.5 hours ago
WEEK_OUT = NOW - timedelta(days=7) - timedelta(minutes=30)  # 7 days 0.5 hours ago
UTC_MINUS_5 = timezone(timedelta(hours=-5))

needs_tzset = pytest.mark.skipif(not hasattr(time, "tzset"), reason="time.tzset is POSIX only")


def iso(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%dT%H:%M:%S.000Z")


@pytest.fixture
def local_zone():
    """The computer's zone set to UTC-5 with no daylight saving (POSIX "EST5"), then put back."""
    before = os.environ.get("TZ")
    os.environ["TZ"] = "EST5"
    time.tzset()
    yield
    if before is None:
        os.environ.pop("TZ", None)
    else:
        os.environ["TZ"] = before
    time.tzset()


@pytest.fixture
def clock(monkeypatch):
    monkeypatch.setattr(period, "now", lambda: NOW)


@pytest.fixture
def folders(tmp_path, monkeypatch):
    source, data = tmp_path / "projects", tmp_path / "data"
    source.mkdir()
    data.mkdir()
    monkeypatch.setenv("HEADROOM_DATA", str(data))
    return source, data


@pytest.fixture
def client(folders, clock, local_zone):
    return create_app(*folders).test_client()


# ── the helper: runs everywhere, Windows too (the zone is passed in) ──

def test_today_starts_at_local_midnight_in_the_zone_given():
    assert period.start(period.TODAY, NOW, tz=UTC_MINUS_5) == MIDNIGHT
    assert period.since(period.TODAY, NOW, tz=UTC_MINUS_5) == "2026-12-07T05:00:00"
    assert LATE_YESTERDAY < period.start(period.TODAY, NOW, tz=UTC_MINUS_5) <= EARLY_TODAY
    # Just after local midnight, today is ten minutes long.
    assert period.start(period.TODAY, EARLY_TODAY, tz=UTC_MINUS_5) == MIDNIGHT


def test_a_number_of_days_is_still_that_many_24_hours():
    assert period.start(7, NOW) == NOW - timedelta(days=7)
    assert period.start(1, NOW) == NOW - timedelta(days=1)  # `headroom holds --days 1` is unchanged
    assert period.start(None, NOW) is None
    assert period.start(7, NOW.astimezone(UTC_MINUS_5)) == NOW - timedelta(days=7)  # the same moment


@needs_tzset
def test_today_uses_the_computer_s_own_zone(local_zone):
    assert period.start(period.TODAY, NOW) == MIDNIGHT


# ── through the page's routes ──

def _mod_log(data):
    events = (("a", LATE_YESTERDAY), ("b", EARLY_TODAY), ("c", WEEK_IN), ("d", WEEK_OUT))
    write(data / "mod-log", "chat-a", [
        {"t": iso(at), "session": "a", "event": "hold", "kind": "task", "score10": 1.4, "missing": ["where"]}
        for _, at in events
    ])


def _claude_logs(source):
    # Tokens tell the replies apart: 5 yesterday morning, 1 late yesterday, 10 early today, 100 and
    # 1000 a week back.
    records = []
    for n, (at, tokens) in enumerate(((WEEK_OUT, 1000), (WEEK_IN, 100), (YESTERDAY_MORNING, 5), (LATE_YESTERDAY, 1),
                                         (EARLY_TODAY, 10))):
        records += [prompt(f"task {n}", iso(at - timedelta(seconds=5))),
                    reply(iso(at), read=tokens, out=0, inp=0, model="claude-opus-5-5")]
    write_chat(source, "folder", "chat", records)


@needs_tzset
def test_holds_today_counts_from_local_midnight(client, folders):
    _mod_log(folders[1])
    holds = {p: client.get(f"/api/analytics/holds?period={p}").get_json()["holds"] for p in ("today", "7d")}
    assert holds == {"today": 1, "7d": 3}  # 7d: the last 7 x 24 hours, unchanged


@needs_tzset
def test_token_roadmap_today_is_one_day_from_local_midnight(client, folders):
    _claude_logs(folders[0])
    today = client.get("/api/analytics/token-roadmap?period=today").get_json()
    assert today["total"]["total"] == 10
    assert today["period"] == {"start": "2026-12-07", "end": "2026-12-07"}
    assert [(d["date"], d["cached"] + d["new"]) for d in today["days"]] == [("2026-12-07", 10)]
    # Compared with yesterday by this time (00:00 to 09:00): 5, not the 23:30 reply.
    assert (today["previous_total"], today["change_pct"]) == (5, 100.0)
    week = client.get("/api/analytics/token-roadmap?period=7d").get_json()
    assert week["total"]["total"] == 116 and len(week["days"]) == 7


@needs_tzset
def test_model_usage_today_counts_from_local_midnight(client, folders):
    _claude_logs(folders[0])
    totals = {p: client.get(f"/api/analytics/model-usage?period={p}").get_json()["total"] for p in ("today", "7d")}
    assert totals == {"today": 10, "7d": 116}


@needs_tzset
def test_the_overview_today_counts_from_local_midnight(client, folders):
    _mod_log(folders[1])
    tiles = client.get("/api/analytics/overview?period=today&tab=prompts").get_json()["tiles"]
    assert next(t for t in tiles if t["id"] == "holds")["value"] == "1"
