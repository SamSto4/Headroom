"""The Analytics page's filter (an interactive token graph after a Vercel/Plausible-style
reference): the chart, the metrics and the cards can be narrowed to one project or one model. Each card
says whether it applied the filter; the options are names only. Made-up data, counts only."""

import json
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from test_usage_cards import _turn as _usage_turn

from headroom import store
from headroom.analytics import components, period, roadmap, tokens, usage
from headroom.analytics.logs import Reply
from headroom.web.app import create_app

NOW = datetime(2026, 12, 7, 14, 0, tzinfo=UTC)


def _reply(n, project, model, tokens_, helper=False, hours_ago=2):
    return Reply(f"m{n}", f"chat-{project}", f"chat-{project}", project, helper,
                 NOW - timedelta(hours=hours_ago), tokens_, 0, 0, 0, 0, 1, model)


REPLIES = [_reply(1, "shop", "Opus 5.5", 700), _reply(2, "shop", "Haiku 4.5", 100, helper=True),
           _reply(3, "notes", "Opus 5.5", 200)]


# ---------- each reply knows its model ----------


def test_a_reply_s_model_is_its_spoken_name_and_defaults_to_none_given():
    assert Reply("m", "c", "c", "p", False, NOW, 1, 0, 0, 0, 0, 1).model == ""
    assert REPLIES[0].model == "Opus 5.5"


def test_the_store_s_replies_carry_their_model(tmp_path):
    conn = store.connect(tmp_path / store.DB_NAME)
    _usage_turn(conn, 1, "2026-12-07T10:00:00Z", "claude-opus-5-5", 700)
    _usage_turn(conn, 2, "2026-12-07T11:00:00Z", "claude-haiku-4-5-20251001", 100, table="agent_turns")
    _usage_turn(conn, 3, "2026-12-07T12:00:00Z", "<synthetic>", 5)
    assert sorted(r.model for r in tokens.read_replies(conn)) == ["", "Haiku 4.5", "Opus 5.5"]
    conn.close()


# ---------- narrowing ----------


def test_only_keeps_the_replies_of_one_project_or_one_model():
    assert [r.message_id for r in components.only(REPLIES, {"project": "shop"})] == ["m1", "m2"]
    assert [r.message_id for r in components.only(REPLIES, {"model": "Opus 5.5"})] == ["m1", "m3"]
    assert components.only(REPLIES, None) == REPLIES


def test_the_options_are_the_timeframe_s_projects_and_models_biggest_first():
    found = components.filter_options(REPLIES + [_reply(4, "old", "Sonnet 5", 9, hours_ago=24 * 40)], 7, NOW)
    assert found == {"project": ["shop", "notes"], "model": ["Opus 5.5", "Haiku 4.5"]}


def test_the_roadmap_parts_are_cached_new_and_sub_agents_per_day_with_their_change():
    replies = [Reply("a", "c", "c", "p", False, NOW - timedelta(hours=1), 100, 20, 5, 5, 0, 1),
               Reply("b", "c", "c/x", "p", True, NOW - timedelta(hours=2), 10, 0, 0, 0, 0, 0),
               Reply("z", "c", "c", "p", False, NOW - timedelta(days=8), 50, 0, 0, 0, 0, 1)]
    parts = roadmap.build(replies, now=NOW, days=7)["parts"]
    assert {k: parts[k]["points"][-1]["value"] for k in parts} == {"cached": 110, "new": 30, "sub_agents": 10}
    assert parts["cached"]["change_pct"] == 120.0 and parts["sub_agents"]["change_pct"] is None


def test_model_usage_narrows_by_project_or_model(tmp_path, monkeypatch):
    conn = store.connect(tmp_path / store.DB_NAME)
    conn.execute("INSERT INTO sessions (session_id, project_key, project_name, cwd) VALUES ('s1','k','shop','/w/shop')")
    conn.execute("INSERT INTO sessions (session_id, project_key, project_name, cwd) VALUES ('s2','k2','notes','/w/notes')")
    _usage_turn(conn, 1, "2026-12-07T10:00:00Z", "claude-opus-5-5", 700)
    _usage_turn(conn, 2, "2026-12-07T11:00:00Z", "claude-haiku-4-5", 100, chat="s2")
    by_project = usage.model_usage(conn, days=7, now=NOW, where={"project": "notes"})
    assert [m["model"] for m in by_project["models"]] == ["Haiku 4.5"] and by_project["total"] == 100
    by_model = usage.model_usage(conn, days=7, now=NOW, where={"model": "Opus 5.5"})
    assert by_model["total"] == 700
    conn.close()


# ---------- the routes ----------


@pytest.fixture
def client(tmp_path, monkeypatch):
    source, data = tmp_path / "projects", tmp_path / "data"
    source.mkdir()
    data.mkdir()
    monkeypatch.setenv("HEADROOM_DATA", str(data))
    monkeypatch.setattr(period, "now", lambda: NOW)
    monkeypatch.setattr(tokens, "load", lambda *_a, **_k: list(REPLIES))
    return create_app(source, data).test_client()


def test_a_card_that_can_narrow_says_it_did(client):
    body = client.get("/api/analytics/token-roadmap?period=7d&project=shop").get_json()
    assert body["filter"] == {"kind": "project", "value": "shop", "applied": True}
    assert body["total"]["total"] == 800
    assert client.get("/api/analytics/token-roadmap?period=7d&model=Opus%205.5").get_json()["total"]["total"] == 900


def test_a_card_that_cannot_narrow_says_so_and_shows_everything(client):
    body = client.get("/api/analytics/holds?period=7d&model=Opus%205.5").get_json()
    assert body["filter"] == {"kind": "model", "value": "Opus 5.5", "applied": False}


def _mod_log(data, chat, at):
    """A hold sent unchanged in `chat`, `at` (the mod's log: scores and point names only)."""
    folder = data / "mod-log"
    folder.mkdir(exist_ok=True)
    lines = [{"t": at, "event": "hold", "missing": []}, {"t": at.replace(":00.000Z", ":30.000Z"), "event": "sent_same"}]
    (folder / f"{chat}.jsonl").write_text("".join(json.dumps(e) + "\n" for e in lines), encoding="utf-8")


@pytest.fixture
def mod_client(tmp_path, client):
    """Two chats in the store, one per project, each with a held prompt sent unchanged."""
    data = tmp_path / "data"
    conn = store.connect(data / store.DB_NAME)
    conn.execute("INSERT INTO sessions (session_id, project_key, project_name, cwd) VALUES ('s1','k','shop','/w/shop')")
    conn.execute("INSERT INTO sessions (session_id, project_key, project_name, cwd) VALUES ('s2','k2','notes','/w/notes')")
    conn.commit()
    conn.close()
    _mod_log(data, "s1", "2026-12-07T10:00:00.000Z")
    _mod_log(data, "s2", "2026-12-07T11:00:00.000Z")
    return client


def test_holds_and_moments_narrow_by_project_through_each_chat_s_folder(mod_client):
    body = mod_client.get("/api/analytics/holds?period=7d&project=shop").get_json()
    assert body["filter"] == {"kind": "project", "value": "shop", "applied": True}
    assert body["holds"] == 1 and sum(p["value"] for p in body["series"]["points"]) == 1
    assert mod_client.get("/api/analytics/holds?period=7d").get_json()["holds"] == 2
    found = mod_client.get("/api/analytics/moments?period=7d&project=notes").get_json()
    assert found["filter"]["applied"] is True and found["held"]["count"] == 1
    assert [r["project"] for r in found["held"]["rows"]] == ["notes"]
    model = mod_client.get("/api/analytics/moments?period=7d&model=Opus%205.5").get_json()
    assert model["filter"]["applied"] is False and model["held"]["count"] == 2


def test_a_filter_over_200_characters_is_refused_and_never_echoed(client):
    long = "<b>" + "x" * 200
    refused = client.get(f"/api/analytics/token-roadmap?period=7d&project={long}")
    assert refused.status_code == 400 and "<b>" not in refused.get_data(as_text=True)
    kept = client.get("/api/analytics/token-roadmap?period=7d&project=" + "<b>" + "x" * 197)
    assert kept.status_code == 200 and kept.is_json and kept.get_json()["filter"]["value"] == "<b>" + "x" * 197


def test_no_filter_is_none_and_two_at_once_or_an_unknown_kind_are_refused(client):
    assert client.get("/api/analytics/token-roadmap?period=7d").get_json()["filter"] is None
    assert client.get("/api/analytics/token-roadmap?period=7d&project=").get_json()["filter"] is None
    assert client.get("/api/analytics/token-roadmap?period=7d&project=a&model=b").status_code == 400


def test_the_filters_route_lists_names_only(client):
    body = client.get("/api/analytics/filters?period=7d").get_json()
    assert body == {"project": ["shop", "notes"], "model": ["Opus 5.5", "Haiku 4.5"],
                    "timeframe": {"key": "7d", "days": 7, "label": "Last 7 days"}}
    assert client.get("/api/analytics/filters?period=90d").status_code == 404


def test_the_cards_that_narrow():
    assert {c.id: c.filters for c in components.COMPONENTS if c.filters} == {
        "token-roadmap": ("project", "model"), "model-usage": ("project", "model"),
        "session-length": ("project", "model"), "holds": ("project",), "moments": ("project",)}


# ---------- project names are names, never paths ----------

FIXTURES = Path(__file__).parent / "fixtures" / "claude_logs" / "projects"


def test_a_log_folder_s_name_gives_only_its_last_folder():
    # Claude Code names the log folder after the chat's path, with each "/" made "-".
    assert store.folder_name("-home-dev-demo-app") == "app"
    assert store.folder_name("-Users-dev-projects-shop") == "shop"
    assert store.folder_name("C--Users-dev-shop") == "shop"
    assert store.folder_name("-home-dev-demo-app/sub") == "sub"
    assert "/" not in store.project_name("/") and "\\" not in store.project_name("C:\\")


def test_a_chat_with_no_folder_logged_takes_its_log_folder_s_last_name_or_a_neighbour_s(tmp_path):
    conn = store.connect(tmp_path / store.DB_NAME)
    conn.executemany("INSERT INTO files (source_path, session_id, offset, size) VALUES (?,?,0,0)",
                     [("-home-dev-shop/a.jsonl", "a"), ("-home-dev-demo-app/b.jsonl", "b"),
                      ("-home-dev-demo-app/c.jsonl", "c")])
    conn.execute("INSERT INTO sessions (session_id, project_key, project_name, cwd) VALUES ('c','k','demo-app','/home/dev/demo-app')")
    assert tokens.projects(conn) == {"a": "shop", "b": "demo-app", "c": "demo-app"}
    conn.close()


def test_no_project_name_on_the_page_holds_a_path_or_the_home_folder(tmp_path, monkeypatch):
    """The made-up logs with every chat's folder (cwd) taken out: the names come from the log folders
    (`-home-dev-demo-app`), and must not carry the path they encode."""
    source, data = tmp_path / "projects", tmp_path / "data"
    shutil.copytree(FIXTURES, source)
    for path in source.rglob("*.jsonl"):
        records = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
        path.write_text("".join(json.dumps({k: v for k, v in r.items() if k != "cwd"}) + "\n" for r in records),
                        encoding="utf-8")
    data.mkdir()
    monkeypatch.setenv("HEADROOM_DATA", str(data))
    monkeypatch.setattr(period, "now", lambda: datetime(2026, 4, 3, 12, 0, tzinfo=UTC))
    client = create_app(source, data).test_client()
    names = client.get("/api/analytics/filters?period=all").get_json()["project"]
    roadmap_names = [p["name"] for p in client.get("/api/analytics/token-roadmap?period=all").get_json()["projects"]]
    assert names and sorted(names) == sorted(roadmap_names)
    for name in names:
        assert "/" not in name and "\\" not in name and "home" not in name and "dev" not in name, name
