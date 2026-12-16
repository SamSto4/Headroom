"""Usage-limit hits: which log records count, what is kept, and how records group into hits.

Every record here is made up. The shapes follow what Claude Code writes (checked against real
logs and Claude Code 2.1.337, never copied): a made-up "assistant" record with
`error: rate_limit` and `quotaLimits` (its `status`, `rateLimitType` and `resetsAt`), and an
`isMeta` note to Claude when the limit is reached mid-turn.
"""

import shutil
import sqlite3
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

from headroom import store
from headroom.analytics import limits
from headroom.ingest import ingest
from headroom.ingest.parse import LimitHit, Prompt, parse_record

LOGS = Path(__file__).parent / "fixtures" / "claude_logs"
RESET = 1775149200  # 2026-04-02T17:00:00Z


def limit_record(text="You've hit your 5-hour limit", uuid="l1", quota=None, **extra):
    record = {
        "type": "assistant",
        "uuid": uuid,
        "sessionId": "s1",
        "timestamp": "2026-05-01T10:00:00.000Z",
        "isApiErrorMessage": True,
        "error": "rate_limit",
        "apiErrorStatus": 429,
        "quotaLimits": {"status": "rejected", "rateLimitType": "five_hour", "resetsAt": RESET}
        if quota is None
        else quota,
        "message": {"id": "x", "model": "<synthetic>", "content": [{"type": "text", "text": text}]},
    }
    record.update(extra)
    return record


def hits(record):
    return [i for i in parse_record(record, "s1") if isinstance(i, LimitHit)]


def test_a_plan_limit_message_in_the_chat_is_a_hit_with_its_limit_and_reset_time():
    (hit,) = hits(limit_record())
    assert (hit.uuid, hit.session_id, hit.ts) == ("l1", "s1", "2026-05-01T10:00:00.000Z")
    assert (hit.limit, hit.resets_at) == ("five_hour", RESET)
    # Claude Code's names are kept as they are: a new one needs no change here.
    (weekly,) = hits(limit_record(quota={"status": "rejected", "rateLimitType": "seven_day_opus", "resetsAt": RESET}))
    assert weekly.limit == "seven_day_opus"
    # The newer form says it with apiError as well; either one is enough.
    (newer,) = hits(limit_record(quota={"rateLimitType": "five_hour"}, apiError="usage_limit_reached"))
    assert (newer.limit, newer.resets_at) == ("five_hour", None)


def test_a_rate_limit_error_that_is_not_the_users_limit_is_not_a_hit():
    # A busy server, a model that is switched off, a request needing credits: Claude Code sets
    # error: rate_limit on these too, without a refused plan limit.
    for text in (
        "API Error: Server is temporarily limiting requests (not your usage limit)",
        "Opus is experiencing high load, please use /model to switch to Sonnet",
        "API Error: Usage credits required for 1M context",
        "You've hit your 5-hour limit",  # the words alone do not count when the fields say no
    ):
        assert hits(limit_record(text, quota={"status": "allowed_warning", "rateLimitType": "five_hour"})) == []
        assert hits(limit_record(text, quota={}, apiError="long_context_credits_required")) == []
    assert hits(limit_record(error="server_error")) == []
    reply = limit_record()
    del reply["error"]
    assert hits(reply) == []


def test_an_old_claude_code_without_the_fields_counts_by_its_opening_words():
    names = {
        "You've hit your session limit · resets 3pm": "five_hour",
        "You've hit your 5-hour limit · resets 3pm": "five_hour",
        "You've hit your weekly limit · resets Oct 2": "seven_day",
        "You're out of extra usage · resets 10am": "other",
    }
    for text, name in names.items():
        old = limit_record(text)
        del old["quotaLimits"]
        assert [(h.limit, h.resets_at) for h in hits(old)] == [(name, None)], text
    for text in ("API Error: Request rejected (429)", "", "Your limit is fine"):
        bare = limit_record(text)
        del bare["quotaLimits"]
        assert hits(bare) == []
    transient = limit_record("You've hit your 5-hour limit", apiErrorIsTransient=True)
    del transient["quotaLimits"]
    assert hits(transient) == []


def test_bad_fields_are_never_kept_as_they_came():
    odd = [
        {"status": "rejected", "rateLimitType": "Five Hours!", "resetsAt": "soon"},
        {"status": "rejected", "rateLimitType": 5, "resetsAt": True},
        {"status": "rejected", "rateLimitType": None, "resetsAt": -1},
        {"status": "rejected", "resetsAt": 2**63},  # would not fit in the store
        {"status": "rejected", "resetsAt": RESET * 1000},  # milliseconds, not seconds
    ]
    for quota in odd:
        (hit,) = hits(limit_record(quota=quota))
        assert (hit.limit, hit.resets_at) == ("other", None)


def test_a_sub_agents_copy_and_a_record_with_no_id_are_left_out():
    assert hits(limit_record(isSidechain=True)) == []
    for uuid in ("", None, 7):
        assert hits(limit_record(uuid=uuid)) == []


def test_the_note_to_claude_that_the_limit_was_reached_is_a_hit_and_never_a_prompt():
    note = {
        "type": "user",
        "uuid": "u1",
        "sessionId": "s1",
        "timestamp": "2026-05-01T10:00:00.000Z",
        "isMeta": True,
        "message": {"role": "user", "content": "[Usage limit reached; a short grace allowance remains.]"},
    }
    items = parse_record(note, "s1")
    assert [(i.limit, i.resets_at) for i in items if isinstance(i, LimitHit)] == [("unknown", None)]
    assert not [i for i in items if isinstance(i, Prompt)]
    as_blocks = {**note, "message": {"content": [{"type": "text", "text": "[Usage limit reached]"}]}}
    assert [h.limit for h in hits(as_blocks)] == ["unknown"]
    # Only an isMeta note counts. Text from the user's side that starts the same way is not a hit;
    # it is dropped as one of Claude Code's status lines, as it was before.
    typed = {**note, "isMeta": False, "promptSource": "typed"}
    assert parse_record(typed, "s1") == [i for i in parse_record(typed, "s1") if not isinstance(i, (LimitHit, Prompt))]
    # The note that the earlier limit no longer applies, and any other isMeta text, are nothing.
    for text in ("[Earlier usage-limit notes no longer apply.]", "a reminder about the usage limit reached"):
        assert hits({**note, "message": {"content": text}}) == []
    assert hits({**note, "isSidechain": True}) == []
    assert hits({**note, "uuid": ""}) == []
    # A damaged record is skipped as before, never an error.
    for message in (None, "text", 7, [], {"content": None}, {"content": 7}, {"content": [None, 7, {"text": 7}]}):
        assert hits({**note, "message": message}) == []
        bare = limit_record(message=message)
        del bare["quotaLimits"]
        assert hits(bare) == []


def test_ingest_keeps_the_limit_hits_of_the_made_up_chat(tmp_path):
    source = tmp_path / "projects"
    shutil.copytree(LOGS / "projects", source)
    ingest(source, tmp_path / "data")
    ingest(source, tmp_path / "data")  # reading twice never counts twice
    conn = sqlite3.connect(tmp_path / "data" / store.DB_NAME)
    rows = conn.execute("SELECT uuid, limit_name, resets_at FROM limit_hits ORDER BY ts").fetchall()
    assert rows == [("b-u11", "unknown", None), ("b-l1", "five_hour", RESET), ("b-l3", "five_hour", RESET)]
    # No prompt, reply, event or score was added for them.
    assert conn.execute("SELECT COUNT(*) FROM prompts WHERE uuid IN ('b-u11', 'b-u12')").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM turns WHERE message_id LIKE 'synthetic-%'").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM events WHERE session_id = 'sess-beta'").fetchone()[0] == 0
    # Three records, one hit: the retry has the same reset time, and the note is 1 second away.
    summary = limits.summarize(conn)
    assert (summary["hits"], summary["records"]) == (1, 3)
    assert summary["by_limit"] == {"five_hour": 1}
    assert summary["by_day"] == [{"day": "2026-04-02", "hits": 1}]
    assert summary["list"] == [
        {
            "first_ts": "2026-04-02T15:30:10Z",
            "last_ts": "2026-04-02T15:30:40Z",
            "limit": "five_hour",
            "resets_at": "2026-04-02T17:00:00Z",
            "records": 3,
            "chats": 1,
        }
    ]
    conn.close()


def test_an_older_store_is_rebuilt_and_the_tables_it_had_keep_their_shape(tmp_path):
    source = tmp_path / "projects"
    shutil.copytree(LOGS / "projects", source)
    data = tmp_path / "data"
    ingest(source, data)
    conn = sqlite3.connect(data / store.DB_NAME)
    conn.executescript("DROP TABLE limit_hits; PRAGMA user_version = 4;")
    conn.commit()
    conn.close()
    ingest(source, data)  # version 4 is rebuilt from the raw copies, limit hits included
    conn = sqlite3.connect(data / store.DB_NAME)
    assert conn.execute("PRAGMA user_version").fetchone()[0] == store.SCHEMA_VERSION >= 5
    assert conn.execute("SELECT COUNT(*) FROM limit_hits").fetchone()[0] == 3
    assert conn.execute("SELECT COUNT(*) FROM events WHERE kind = 'interrupt'").fetchone()[0] == 1
    # The events table keeps its four columns, so an insert written for version 4 still works.
    conn.execute("INSERT INTO events VALUES ('u-old', 'sess-alpha', NULL, 'interrupt')")
    conn.commit()
    conn.close()


def rec(ts, limit="five_hour", resets_at=RESET, chat="a", uuid=None):
    return {"uuid": uuid or ts, "ts": ts, "session_id": chat, "limit_name": limit, "resets_at": resets_at}


def test_retries_and_a_second_chat_in_the_same_limit_are_one_hit():
    found = limits.group(
        [rec("2026-04-02T10:05:00Z", chat="b"), rec("2026-04-02T10:00:00.000Z"), rec("2026-04-02T16:59:00Z")]
    )
    assert [(h["first_ts"], h["last_ts"], h["records"], h["chats"]) for h in found] == [
        ("2026-04-02T10:00:00Z", "2026-04-02T16:59:00Z", 3, 2)
    ]


def test_a_new_reset_time_or_another_limit_is_a_new_hit():
    found = limits.group(
        [
            rec("2026-04-02T10:00:00Z"),
            rec("2026-04-02T18:00:00Z", resets_at=RESET + 5 * 3600),  # reached again after the reset
            rec("2026-04-02T18:01:00Z", limit="seven_day", resets_at=RESET + 5 * 86400),
            rec("2026-04-05T09:00:00Z", limit="seven_day", resets_at=RESET + 5 * 86400),  # the same week
        ]
    )
    assert [(h["limit"], h["records"]) for h in found] == [("five_hour", 1), ("five_hour", 1), ("seven_day", 2)]


def test_a_record_without_a_reset_time_joins_a_hit_of_its_limit_still_in_force():
    found = limits.group(
        [
            rec("2026-04-02T10:00:00Z"),  # resets at 17:00
            rec("2026-04-02T16:30:00Z", resets_at=None),  # still in force: the same hit
            rec("2026-04-02T17:30:00Z", resets_at=None),  # after the reset: a new hit
        ]
    )
    assert [(h["limit"], h["resets_at"], h["records"]) for h in found] == [
        ("five_hour", "2026-04-02T17:00:00Z", 2),
        ("five_hour", None, 1),
    ]
    # A reset time that cannot be shown is left out, never an error.
    (odd,) = limits.group([rec("2026-04-02T10:00:00Z", resets_at=2**62)])
    assert odd["resets_at"] is None


def test_records_with_no_reset_time_join_a_hit_only_within_its_window_from_its_first_record():
    found = limits.group(
        [
            rec("2026-04-02T10:00:00Z", limit="other", resets_at=None),
            rec("2026-04-02T14:00:00Z", limit="other", resets_at=None),
            rec("2026-04-02T16:00:00Z", limit="other", resets_at=None),  # 6 hours after the first
            rec("2026-04-02T10:00:00Z", limit="seven_day", resets_at=None),
            rec("2026-04-08T10:00:00Z", limit="seven_day", resets_at=None),
            rec("2026-04-10T10:00:00Z", limit="seven_day", resets_at=None),  # 8 days after its first
        ]
    )
    assert [(h["limit"], h["records"]) for h in found] == [
        ("other", 2),
        ("seven_day", 2),
        ("other", 1),
        ("seven_day", 1),
    ]


def test_a_note_joins_a_hit_in_its_chat_or_stands_alone_whatever_the_order():
    records = [
        rec("2026-04-02T10:00:00Z"),
        rec("2026-04-02T09:58:00Z", limit="unknown", resets_at=None),  # same chat, 2 minutes before
        rec("2026-04-02T10:01:00Z", limit="unknown", resets_at=None, chat="b"),  # another chat
        rec("2026-04-02T10:09:00Z", limit="unknown", resets_at=None),  # 9 minutes after the hit
        rec("2026-04-02T10:18:00Z", limit="unknown", resets_at=None),  # 18 minutes: alone
    ]
    want = [
        ("2026-04-02T09:58:00Z", "five_hour", 3),
        ("2026-04-02T10:01:00Z", "unknown", 1),
        ("2026-04-02T10:18:00Z", "unknown", 1),
    ]
    assert [(h["first_ts"], h["limit"], h["records"]) for h in limits.group(records)] == want
    assert [(h["first_ts"], h["limit"], h["records"]) for h in limits.group(records[::-1])] == want


def test_notes_with_no_limit_record_near_chain_within_their_chat_and_never_join_an_expired_hit():
    found = limits.group(
        [
            rec("2026-04-02T12:00:00Z", limit="unknown", resets_at=None),
            rec("2026-04-02T12:07:00Z", limit="unknown", resets_at=None),
            rec("2026-04-02T12:14:00Z", limit="unknown", resets_at=None),  # 7 minutes after the last
            rec("2026-04-02T12:05:00Z", limit="unknown", resets_at=None, chat="b"),  # its own chat
            rec("2026-04-02T12:40:00Z", limit="unknown", resets_at=None),  # 26 minutes: a new hit
        ]
    )
    assert [(h["first_ts"], h["last_ts"], h["records"], h["chats"]) for h in found] == [
        ("2026-04-02T12:00:00Z", "2026-04-02T12:14:00Z", 3, 1),
        ("2026-04-02T12:05:00Z", "2026-04-02T12:05:00Z", 1, 1),
        ("2026-04-02T12:40:00Z", "2026-04-02T12:40:00Z", 1, 1),
    ]
    # A note 5 minutes after a hit that reset 2 minutes after its last record is a new episode.
    expired = limits.group(
        [
            rec("2026-04-02T16:58:00Z"),  # resets 17:00
            rec("2026-04-02T17:03:00Z", limit="unknown", resets_at=None),
        ]
    )
    assert [(h["limit"], h["records"]) for h in expired] == [("five_hour", 1), ("unknown", 1)]


def test_times_are_utc_and_records_without_a_time_are_left_out():
    plus_two = rec("2026-04-02T12:00:00+02:00")
    naive = rec("2026-04-02T10:30:00", uuid="n")
    (hit,) = limits.group([plus_two, naive])
    assert (hit["first_ts"], hit["last_ts"]) == ("2026-04-02T10:00:00Z", "2026-04-02T10:30:00Z")
    assert limits.group([rec(None), rec("not a time")]) == []


def empty_store():
    conn = sqlite3.connect(":memory:")
    conn.executescript(store.SCHEMA)
    return conn


def test_nothing_gives_zero():
    got = limits.summarize(empty_store())
    assert [p["value"] for p in got.pop("series")["points"]] == [0]  # everything kept: today only
    assert got == {
        "hits": 0,
        "records": 0,
        "by_limit": {},
        "by_day": [],
        "list": [],
        "rule": limits.RULE,
    }


def test_days_keeps_only_hits_that_began_in_the_window_in_utc():
    conn = empty_store()
    for i, ts in enumerate(["2026-05-01T10:00:00.000Z", "2026-05-09T10:00:00.000Z", "2026-05-10T09:00:00.000Z"]):
        store.save(conn, LimitHit(f"u{i}", "a", ts, "seven_day" if i else "five_hour", RESET + i * 86400 if i == 0 else 1778500000))
    now = datetime(2026, 5, 10, 12, 0, tzinfo=UTC)
    assert limits.summarize(conn, now=now)["by_limit"] == {"five_hour": 1, "seven_day": 1}
    week = limits.summarize(conn, days=7, now=now)
    assert (week["hits"], week["records"], week["by_limit"]) == (1, 2, {"seven_day": 1})
    assert limits.summarize(conn, days=1, now=now)["hits"] == 0  # it began 26 hours ago
    # The same moment written in another zone gives the same answer.
    elsewhere = now.astimezone(timezone(timedelta(hours=-6)))
    assert limits.summarize(conn, days=1, now=elsewhere)["hits"] == 0
    assert limits.summarize(conn, days=7, now=elsewhere)["hits"] == 1
