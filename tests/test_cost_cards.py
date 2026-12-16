"""Startup weight, Context tax and Tokens per task by score: three
Analytics cards over what the store already keeps. Made-up data, counts only."""

from datetime import UTC, datetime

import pytest

from headroom import store
from headroom.analytics import components, cost
from headroom.rubric import RULES

NOW = datetime(2026, 5, 10, 12, 0, tzinfo=UTC)
DAY = "2026-05-09"


def _turn(conn, chat, n, clock, read=0, write=0, inp=0, out=0, day=DAY):
    """One reply at `clock` (HH:MM) on `day`; `read`, `write`, `inp` are what it read, `out` what it wrote."""
    conn.execute(
        """INSERT INTO turns (message_id, session_id, ts, model, input_tokens, output_tokens,
               cache_read_tokens, cache_creation_tokens) VALUES (?,?,?,?,?,?,?,?)""",
        (f"{chat}-m{n}", chat, f"{day}T{clock}:00Z", "claude-opus-5-5", inp, out, read, write),
    )


def _task(conn, chat, n, clock, met, day=DAY, role="task"):
    """A typed prompt the rubric scored; `met` of 7 points."""
    uuid = f"{chat}-u{n}"
    conn.execute(
        "INSERT INTO prompts (uuid, session_id, ts, kind, text, own_text) VALUES (?,?,?,?,?,?)",
        (uuid, chat, f"{day}T{clock}:00Z", "typed", "made up", "made up"),
    )
    verdict = "hold" if met < 3 else "nudge" if met < 5 else "silent"
    flags = [1 if i < met else 0 for i in range(7)]
    conn.execute(
        """INSERT INTO prompt_scores (uuid, session_id, rules_version, verdict, role, met, score10,
               goal, "where", context, done, example, constraints, plan)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (uuid, chat, RULES.version, verdict, role, met, round(met / 7 * 10, 1), *flags),
    )


def _chat(conn, chat, project):
    conn.execute(
        "INSERT INTO sessions (session_id, project_key, project_name, cwd) VALUES (?,?,?,?)",
        (chat, project, project, f"/work/{project}"),
    )


@pytest.fixture
def conn(tmp_path):
    c = store.connect(tmp_path / store.DB_NAME)
    yield c
    c.close()


# ---------- Startup weight ----------


def test_startup_weight_is_what_each_chats_first_reply_reads(conn):
    _chat(conn, "a", "shop")
    _chat(conn, "b", "shop")
    _chat(conn, "c", "notes")
    # a: starts at 20k read; three replies in all, so the 20k is carried by each.
    _turn(conn, "a", 1, "09:00", write=18_000, inp=2_000, out=500)
    _turn(conn, "a", 2, "09:05", read=21_000, inp=100, out=500)
    _turn(conn, "a", 3, "09:10", read=22_000, inp=100, out=500)
    # b: 30k at the start, one reply.
    _turn(conn, "b", 1, "10:00", write=30_000, out=200)
    # c: 10k at the start, two replies.
    _turn(conn, "c", 1, "11:00", write=10_000, out=100)
    _turn(conn, "c", 2, "11:05", read=10_500, out=100)
    # An old chat, outside the 7 days.
    _turn(conn, "old", 1, "09:00", write=99_000, day="2026-04-01")

    built = cost.startup_weight(conn, days=7, now=NOW)
    assert not built["empty"]
    assert built["chats"] == 3
    assert built["median"] == 20_000
    assert built["largest"] == 30_000
    # Each reply re-reads the startup: 20k x 3 + 30k x 1 + 10k x 2.
    assert built["carried"] == 110_000
    total = (20_500 + 21_600 + 22_600) + 30_200 + (10_100 + 10_600)
    assert built["total"] == total
    assert built["share"] == round(100 * 110_000 / total)
    assert built["projects"][0] == {"project": "shop", "chats": 2, "median": 25_000}
    assert built["projects"][1] == {"project": "notes", "chats": 1, "median": 10_000}
    assert cost.startup_weight(conn, days=None, now=NOW)["largest"] == 99_000


def test_a_chat_that_starts_past_the_context_window_continued_another_and_is_left_out(conn):
    # A forked or resumed chat's first reply already holds the old chat's history, so it is not a
    # startup. The store doesn't record that; a first read over 200k (the usual context window) does.
    _turn(conn, "fresh", 1, "09:00", write=40_000, out=100)
    _turn(conn, "fresh", 2, "09:05", read=41_000, out=100)
    _turn(conn, "fork", 1, "10:00", read=cost.STARTUP_CEILING + 1, out=100)
    _turn(conn, "fork", 2, "10:05", read=cost.STARTUP_CEILING + 2_000, out=100)
    built = cost.startup_weight(conn, days=7, now=NOW)
    assert built["chats"] == 1 and built["continued"] == 1
    assert built["median"] == built["largest"] == 40_000
    assert built["carried"] == 80_000 and built["total"] == 40_100 + 41_100


def test_only_continued_chats_is_empty_but_says_so(conn):
    _turn(conn, "fork", 1, "10:00", read=500_000, out=100)
    built = cost.startup_weight(conn, days=7, now=NOW)
    assert built["empty"] is True and built["continued"] == 1


def test_startup_weight_never_counts_more_than_a_reply_read(conn):
    # A 150k start, then a compaction: ten replies read 30k each, so each re-reads at most 30k of it.
    _turn(conn, "a", 0, "09:00", write=150_000, out=100)
    for n in range(1, 11):
        _turn(conn, "a", n, f"09:{10 + n}", read=30_000, out=10)
    built = cost.startup_weight(conn, days=7, now=NOW)
    assert built["carried"] == 150_000 + 10 * 30_000
    assert built["share"] <= 100


def test_startup_weight_with_no_chats_is_empty(conn):
    built = cost.startup_weight(conn, days=7, now=NOW)
    assert built["empty"] is True and built["chats"] == 0


# ---------- Context tax ----------


def test_context_tax_is_earlier_work_carried_into_a_new_task(conn):
    _chat(conn, "a", "shop")
    # Task 1 starts the chat: no tax (it carries only the startup).
    _task(conn, "a", 1, "09:00", met=6)
    _turn(conn, "a", 1, "09:01", write=10_000, out=1_000)
    _turn(conn, "a", 2, "09:02", read=40_000, out=1_000)
    # Task 2 in the same chat: when it begins, the chat holds 41k (task 1's last read plus what it
    # wrote), of which 10k is the startup, so it carries 31k of task 1, re-read by each of its 2
    # replies. Its own prompt (the rest of the 60k) is not carried.
    _task(conn, "a", 2, "09:30", met=2)
    _turn(conn, "a", 3, "09:31", read=60_000, out=1_000)
    _turn(conn, "a", 4, "09:32", read=62_000, out=1_000)
    # A fresh chat for task 3: nothing carried.
    _chat(conn, "b", "notes")
    _task(conn, "b", 1, "10:00", met=5)
    _turn(conn, "b", 1, "10:01", write=10_000, out=500)

    built = cost.context_tax(conn, days=7, now=NOW)
    assert not built["empty"]
    assert built["tasks"] == 1  # later tasks in a chat
    assert built["tax"] == 62_000
    total = 11_000 + 41_000 + 61_000 + 63_000 + 10_500
    assert built["total"] == total
    assert built["share"] == round(100 * 62_000 / total)
    assert built["median_carried"] == 31_000
    assert built["big"] == 0  # under the threshold
    assert built["projects"] == [{"project": "shop", "tax": 62_000}]


def test_a_compacted_or_smaller_context_is_never_negative_tax(conn):
    _chat(conn, "a", "shop")
    _task(conn, "a", 1, "09:00", met=6)
    _turn(conn, "a", 1, "09:01", write=20_000)
    _task(conn, "a", 2, "09:30", met=6)
    _turn(conn, "a", 2, "09:31", read=5_000)  # after a compaction: less than the startup
    built = cost.context_tax(conn, days=7, now=NOW)
    assert built["tax"] == 0 and built["tasks"] == 1


def test_a_compaction_inside_a_task_stops_the_carry_being_counted_in_full(conn):
    # Task 2 carries 50k, then the chat is compacted: its later replies read only 10k and 15k past the
    # startup, so that is all they re-read of the earlier work.
    _chat(conn, "a", "shop")
    _task(conn, "a", 1, "09:00", met=6)
    _turn(conn, "a", 1, "09:01", write=10_000)
    _turn(conn, "a", 5, "09:10", read=55_000, out=5_000)  # task 1 ends holding 60k: 50k past the startup
    _task(conn, "a", 2, "09:30", met=6)
    _turn(conn, "a", 2, "09:31", read=60_000)
    _turn(conn, "a", 3, "09:40", read=20_000)
    _turn(conn, "a", 4, "09:41", read=25_000)
    built = cost.context_tax(conn, days=7, now=NOW)
    assert built["tax"] == 50_000 + 10_000 + 15_000
    assert built["median_carried"] == 50_000


def test_a_big_paste_in_the_new_task_is_not_carried_from_the_old_one(conn):
    # Task 1 leaves 5k past the 20k startup. Task 2 pastes a 50k log: its replies read 75k, but
    # /clear would only have saved the 5k, so that is the carry.
    _chat(conn, "a", "shop")
    _task(conn, "a", 1, "09:00", met=6)
    _turn(conn, "a", 1, "09:01", write=20_000)
    _turn(conn, "a", 2, "09:02", read=24_000, out=1_000)
    _task(conn, "a", 2, "09:30", met=6)
    for n in range(3, 13):
        _turn(conn, "a", n, f"09:{30 + n}", read=75_000, out=100)
    built = cost.context_tax(conn, days=7, now=NOW)
    assert built["median_carried"] == 5_000
    assert built["tax"] == 10 * 5_000


def test_a_task_begun_before_the_timeframe_still_pays_for_its_replies_inside_it(conn):
    # Task 2 was sent yesterday evening; its replies land today. "Today" counts those replies in the
    # total, so their tax counts too.
    _chat(conn, "a", "shop")
    _task(conn, "a", 1, "09:00", met=6, day="2026-05-09")
    _turn(conn, "a", 1, "09:01", write=10_000, day="2026-05-09")
    _turn(conn, "a", 2, "09:02", read=29_000, out=1_000, day="2026-05-09")
    _task(conn, "a", 2, "11:00", met=6, day="2026-05-09")
    _turn(conn, "a", 3, "11:01", read=50_000, day="2026-05-09")  # outside the last 24 hours
    _turn(conn, "a", 4, "13:00", read=60_000, day="2026-05-09")  # inside
    _turn(conn, "a", 5, "09:00", read=70_000, day="2026-05-10")  # inside
    built = cost.context_tax(conn, days=1, now=NOW)
    assert built["tasks"] == 1
    assert built["tax"] == 2 * 20_000
    assert built["total"] == 60_000 + 70_000


def test_a_chat_whose_first_reply_read_nothing_is_left_out_like_startup_weight(conn):
    _chat(conn, "a", "shop")
    _task(conn, "a", 1, "09:00", met=6)
    _turn(conn, "a", 1, "09:01")
    _turn(conn, "a", 2, "09:02", read=20_000)
    _task(conn, "a", 2, "09:30", met=6)
    _turn(conn, "a", 3, "09:31", read=21_000)
    assert cost.context_tax(conn, days=7, now=NOW)["empty"] is True


def test_context_tax_with_no_later_tasks_is_empty(conn):
    _chat(conn, "a", "shop")
    _task(conn, "a", 1, "09:00", met=6)
    _turn(conn, "a", 1, "09:01", write=10_000)
    assert cost.context_tax(conn, days=7, now=NOW)["empty"] is True


# ---------- Tokens per task by score ----------


def _tasks_in_band(conn, chat, met, tokens_each, count, hour):
    _chat(conn, chat, "shop")
    for i in range(count):
        clock = f"{hour:02d}:{i * 5:02d}"
        _task(conn, chat, i, clock, met=met)
        _turn(conn, chat, i, f"{hour:02d}:{i * 5 + 1:02d}", read=tokens_each)


def test_tokens_by_score_compares_the_coachs_bands(conn):
    _tasks_in_band(conn, "weak", met=1, tokens_each=90_000, count=3, hour=9)
    _tasks_in_band(conn, "mid", met=4, tokens_each=50_000, count=2, hour=10)  # too few for a median
    _tasks_in_band(conn, "strong", met=6, tokens_each=30_000, count=4, hour=11)
    built = cost.tokens_by_score(conn, days=7, now=NOW)
    assert not built["empty"]
    bands = {b["label"]: b for b in built["bands"]}
    assert list(bands) == ["0-2 points", "3-4 points", "5-7 points"]
    assert bands["0-2 points"]["tasks"] == 3 and bands["0-2 points"]["median"] == 90_000
    assert bands["3-4 points"]["tasks"] == 2 and bands["3-4 points"]["median"] is None
    assert bands["5-7 points"]["tasks"] == 4 and bands["5-7 points"]["median"] == 30_000
    assert built["weak"] == 90_000 and built["strong"] == 30_000
    assert built["min_tasks"] == cost.MIN_TASKS == 3


def test_small_tasks_and_unscored_prompts_are_left_out(conn):
    _chat(conn, "a", "shop")
    _task(conn, "a", 1, "09:00", met=1, role="small")  # not a complex task
    _turn(conn, "a", 1, "09:01", read=10_000)
    built = cost.tokens_by_score(conn, days=7, now=NOW)
    assert built["empty"] is True and all(b["tasks"] == 0 for b in built["bands"])


# ---------- the cards on the page ----------


def test_the_three_cards_are_built_with_overview_tiles():
    for cid in ("startup-weight", "context-tax", "tokens-by-score"):
        c = components.get(cid)
        assert c is not None and c.built and c.headline is not None, cid


def test_the_tiles_read_at_a_glance():
    sw = components.get("startup-weight").headline
    assert sw({"empty": False, "median": 21_400, "share": 34}) == ("21.4k", "typical start of a chat · 34% of tokens re-read it")
    assert sw({"empty": True}) == ("–", "No chats")
    ct = components.get("context-tax").headline
    assert ct({"empty": False, "share": 41, "big": 3, "big_at": 100_000}) == ("41%", "of tokens re-read earlier tasks · 3 tasks carried over 100k")
    assert ct({"empty": True}) == ("–", "No later task in a chat")
    tb = components.get("tokens-by-score").headline
    assert tb({"empty": False, "weak": 90_000, "strong": 30_000}) == ("90.0k vs 30.0k", "median tokens per task, 0-2 vs 5-7 points")
    assert tb({"empty": False, "weak": None, "strong": 30_000}) == ("–", "Too few scored tasks in a band yet")
    assert tb({"empty": True}) == ("–", "No scored tasks")


def test_the_tax_tile_says_none_when_no_task_carried_the_limit():
    ct = components.get("context-tax").headline
    assert ct({"empty": False, "share": 41, "big": 0, "big_at": 100_000}) == ("41%", "of tokens re-read earlier tasks · none carried over 100k")
