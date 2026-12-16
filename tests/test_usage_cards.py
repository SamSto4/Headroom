"""Model usage and Session length: two Analytics cards over data the
store already keeps, the overview of every built card, and the page's buttons (made-up data)."""

from datetime import UTC, datetime, timedelta

import pytest

from headroom import store
from headroom.analytics import components, usage
from headroom.analytics.logs import Reply
from headroom.web.app import PERIODS, create_app

NOW = datetime(2026, 5, 10, 12, 0, tzinfo=UTC)


def _turn(conn, n, ts, model, tokens, table="turns", chat="s1"):
    cols = "message_id, session_id, ts, model, input_tokens, output_tokens, cache_read_tokens, cache_creation_tokens"
    if table == "agent_turns":
        conn.execute(f"INSERT INTO agent_turns (agent_id, {cols}) VALUES (?,?,?,?,?,?,?,?,?)",
                     ("a1", f"m{n}", chat, ts, model, 0, 0, tokens, 0))
    else:
        conn.execute(f"INSERT INTO turns ({cols}) VALUES (?,?,?,?,?,?,?,?)", (f"m{n}", chat, ts, model, 0, 0, tokens, 0))


def test_model_names_read_like_people_say_them():
    assert usage.model_name("claude-opus-5-5") == "Opus 5.5"
    assert usage.model_name("claude-haiku-4-5-20251001") == "Haiku 4.5"
    assert usage.model_name("claude-opus-5") == "Opus 5"
    assert usage.model_name("claude-fable-5-2") == "Fable 5.2"
    assert usage.model_name("gpt-x") == "gpt-x"


def test_model_usage_shares_the_tokens_by_model_in_the_timeframe(tmp_path):
    conn = store.connect(tmp_path / store.DB_NAME)
    _turn(conn, 1, "2026-05-09T10:00:00Z", "claude-opus-5-5", 700)
    _turn(conn, 2, "2026-05-09T11:00:00Z", "claude-opus-5-5", 100)
    _turn(conn, 3, "2026-05-09T11:00:00Z", "claude-haiku-5-5", 200, table="agent_turns")
    _turn(conn, 4, "2026-04-01T10:00:00Z", "claude-sonnet-5-5", 5000)  # older than 7 days
    _turn(conn, 5, "2026-05-09T10:00:00Z", "<synthetic>", 999)  # not a model
    built = usage.model_usage(conn, days=7, now=NOW)
    assert built["total"] == 1000 and not built["empty"]
    assert [(m["model"], m["tokens"], m["share"]) for m in built["models"]] == [("Opus 5.5", 800, 80), ("Haiku 5.5", 200, 20)]
    assert built["models"][1]["helper_share"] == 100
    assert [m["model"] for m in usage.model_usage(conn, days=None, now=NOW)["models"]][0] == "Sonnet 5.5"
    assert usage.model_usage(store.connect(tmp_path / "empty.db"), days=7, now=NOW)["empty"] is True


def _reply(chat, minutes, tokens=100):
    return Reply(f"{chat}-{minutes}", chat, chat, "p", False, NOW - timedelta(days=1) + timedelta(minutes=minutes),
                 tokens, 0, 0, 0, 0, 1)


def test_session_length_counts_active_time_and_where_the_tokens_went():
    replies = [
        # a: 10 minutes of work
        _reply("a", 0), _reply("a", 10),
        # b: 4 hours of steady work (a reply every 20 minutes), with the most tokens
        *[_reply("b", m, 1000) for m in range(0, 241, 20)],
        # c: two short bursts a day apart: the idle night is not counted
        _reply("c", 0), _reply("c", 5), _reply("c", 60 * 24), _reply("c", 60 * 24 + 5),
    ]
    built = usage.session_length(replies, days=None, now=NOW)
    assert built["chats"] == 3 and not built["empty"]
    by = {b["label"]: b for b in built["buckets"]}
    assert by["Under 15 min"]["chats"] == 2  # a (10 min) and c (10 min active)
    assert by["Over 3 hours"]["chats"] == 1
    assert built["long_chats"] == 1
    assert built["long_share"] == round(100 * 13000 / (13000 + 200 + 400))
    assert built["median_minutes"] == 10


def test_session_length_with_nothing_is_empty_not_an_error():
    assert usage.session_length([], days=7, now=NOW)["empty"] is True


def test_the_registry_has_no_separate_projects_card_and_says_which_cards_are_built():
    ids = [c.id for c in components.COMPONENTS]
    assert "projects" not in ids
    listing = {c["id"]: c for c in components.listing()}
    assert listing["model-usage"]["built"] and listing["session-length"]["built"]
    assert not listing["tool-output-bloat"]["built"]
    assert [c["id"] for c in components.listing() if c["built"]] == list(components.BUILT_ORDER)


@pytest.fixture
def client(tmp_path, monkeypatch):
    source, data = tmp_path / "projects", tmp_path / "data"
    source.mkdir()
    data.mkdir()
    monkeypatch.setenv("HEADROOM_DATA", str(data))
    return create_app(source, data).test_client()


@pytest.mark.parametrize("period", PERIODS)
def test_the_tabs_have_a_tile_for_every_built_card(client, period):
    seen = []
    for tab, _ in components.TABS:
        body = client.get(f"/api/analytics/overview?period={period}&tab={tab}").get_json()
        assert [t["id"] for t in body["tiles"]] == list(components.tab_ids(tab))
        for tile in body["tiles"]:
            assert set(tile) == {"id", "title", "value", "note"}
            assert isinstance(tile["value"], str) and tile["value"]
        assert body["timeframe"]["key"] == period
        seen += [] if tab == "overview" else [t["id"] for t in body["tiles"]]
    assert sorted(seen) == sorted(components.BUILT_ORDER)  # every built card on exactly one tab
    assert client.get("/api/analytics/overview?period=90d").status_code == 404


def test_the_page_keeps_one_title_and_opens_on_the_overview(client):
    page = client.get("/analytics").get_data(as_text=True)
    assert '<h1 id="title">Analytics</h1>' in page
    assert '$("title").textContent' not in page  # the header no longer changes with the card
    assert "/api/analytics/${encodeURIComponent(id)}?period=" in page  # the toggles' numbers come with each card's data
    assert "Coming soon" not in page  # unbuilt components are not shown (new platform UI)
    # The cached/new key belongs to the token card, not the page header.
    head = page[page.index('<h1 id="title">'):page.index('id="tabs"')]
    assert "Cached" not in head
