"""Token roadmap: log reading and the weekly numbers. Synthetic logs only (the repo is public)."""

import json
from datetime import datetime, timedelta, timezone

from headroom import cli
from headroom.analytics import components, logs, roadmap
from headroom.web import server

NOW = datetime(2026, 11, 29, 20, 0, tzinfo=timezone.utc)
_ids = iter(range(10**6))


def at(days_ago=0, minutes=0):
    return (NOW - timedelta(days=days_ago, minutes=-minutes)).isoformat().replace("+00:00", "Z")


def prompt(text, ts, cwd="/home/dev/recipe-app"):
    return {"type": "user", "cwd": cwd, "timestamp": ts, "message": {"role": "user", "content": text}}


def tool_result(ts):
    return {"type": "user", "timestamp": ts, "message": {"content": [{"type": "tool_result", "content": "ok"}]}}


def reply(ts, read=0, write=0, out=10, inp=2, one_hour=True, msg_id=None, model="claude-test"):
    usage = {"input_tokens": inp, "output_tokens": out, "cache_read_input_tokens": read,
             "cache_creation_input_tokens": write,
             "cache_creation": {"ephemeral_1h_input_tokens": write if one_hour else 0,
                                "ephemeral_5m_input_tokens": 0 if one_hour else write}}
    return {"type": "assistant", "timestamp": ts,
            "message": {"id": msg_id or f"msg_{next(_ids)}", "model": model, "usage": usage}}


def write_chat(root, folder, chat_id, records, helper=None):
    path = root / folder / f"{chat_id}.jsonl"
    if helper:
        path = root / folder / chat_id / "subagents" / f"{helper}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in records), encoding="utf-8")


# ── reading the logs ──

def test_one_reply_written_several_times_counts_once(tmp_path):
    same = reply(at(1), read=1000, write=200, out=50, msg_id="msg_same")
    write_chat(tmp_path, "-home-dev-recipe-app", "chat1", [prompt("Fix the login loop", at(1)), same, same, same])
    rows = logs.read_replies(tmp_path)
    assert len(rows) == 1
    assert (rows[0].cached, rows[0].new) == (1000, 252)


def test_cached_is_cache_read_and_new_is_everything_else(tmp_path):
    write_chat(tmp_path, "p", "c", [prompt("hi there", at(1)), reply(at(1), read=700, write=300, out=40, inp=5)])
    r = logs.read_replies(tmp_path)[0]
    assert r.cached == 700
    assert r.new == 300 + 5 + 40


def test_helpers_count_toward_their_parent_chats_project(tmp_path):
    write_chat(tmp_path, "-home-dev-recipe-app", "chat1", [prompt("Map the login flow", at(1)), reply(at(1), write=100)])
    write_chat(tmp_path, "-home-dev-recipe-app", "chat1", [reply(at(1), write=900)], helper="agent-a1")
    rows = logs.read_replies(tmp_path)
    helper = [r for r in rows if r.helper]
    assert len(helper) == 1
    assert helper[0].project == "recipe-app"
    assert helper[0].chat_id == "chat1"
    assert helper[0].context_id == "chat1/agent-a1"


def test_only_typed_prompts_are_numbered(tmp_path):
    records = [
        prompt("Build the meal planner page", at(1)),
        reply(at(1)),
        tool_result(at(1)),
        reply(at(1)),
        {"type": "user", "isMeta": True, "timestamp": at(1), "message": {"content": "inserted"}},
        prompt("<command-name>/model</command-name>", at(1)),
        prompt("Now add a print button", at(1)),
        reply(at(1)),
    ]
    write_chat(tmp_path, "p", "c", records)
    assert [r.prompt_no for r in logs.read_replies(tmp_path)] == [1, 1, 2]


def test_broken_lines_and_synthetic_replies_are_skipped(tmp_path):
    path = tmp_path / "p" / "c.jsonl"
    path.parent.mkdir()
    good = json.dumps(reply(at(1), write=10))
    synthetic = json.dumps(reply(at(1), write=99, model="<synthetic>"))
    path.write_text("{not json\n" + good + "\n" + synthetic + "\n[1,2]\n", encoding="utf-8")
    assert len(logs.read_replies(tmp_path)) == 1


def test_missing_folder_means_no_replies(tmp_path):
    assert logs.read_replies(tmp_path / "nope") == []


def test_claude_config_dir_moves_the_folder(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path))
    assert logs.projects_dir() == tmp_path / "projects"


# ── the weekly numbers ──

def week_of(tmp_path, chats):
    for i, records in enumerate(chats):
        write_chat(tmp_path, f"folder{i}", f"chat{i}", records)
    return roadmap.build(logs.read_replies(tmp_path), now=NOW)


def test_empty_week(tmp_path):
    data = week_of(tmp_path, [[prompt("old", at(20)), reply(at(20), write=50)]])
    assert data["empty"] is True


def test_totals_days_and_change(tmp_path):
    data = week_of(tmp_path, [[
        prompt("first", at(9)), reply(at(9), read=500, write=500, out=0, inp=0),
        prompt("second", at(2)), reply(at(2), read=1500, write=400, out=100, inp=0),
    ]])
    t = data["total"]
    assert (t["cached"], t["new"], t["total"]) == (1500, 500, 2000)
    assert t["cached"] + t["new"] == t["total"]
    assert data["change_pct"] == 100.0  # 2000 this week against 1000 the week before
    assert len(data["days"]) == 7
    assert sum(d["cached"] + d["new"] for d in data["days"]) == 2000
    assert data["days"][-1]["date"] == "2026-11-29"


def test_projects_biggest_first_and_the_rest_grouped(tmp_path):
    chats = [[prompt("x", at(1), cwd=f"/home/dev/p{i}"), reply(at(1), write=1000 * (i + 1))] for i in range(6)]
    data = week_of(tmp_path, chats)
    names = [p["name"] for p in data["projects"]]
    assert names[:4] == ["p5", "p4", "p3", "p2"]
    assert names[4] == "2 other projects"


def _repo_and_two_worktrees():
    repo = "/home/dev/shop"
    return [
        [prompt("x", at(1), cwd=repo), reply(at(1), write=1000)],
        [prompt("x", at(1), cwd=repo + "/.claude/worktrees/fix-cart-1a2b3c"), reply(at(1), write=2000)],
        [prompt("x", at(1), cwd=repo + "/.claude/worktrees/new-header-4d5e6f"), reply(at(1), write=500)],
        [prompt("x", at(1), cwd="/home/dev/blog"), reply(at(1), write=3000)],
    ]


def test_worktree_chats_count_toward_their_repository(tmp_path):
    data = week_of(tmp_path, _repo_and_two_worktrees())
    projects = {p["name"]: p["total"] for p in data["projects"]}
    assert set(projects) == {"shop", "blog"}
    assert projects["shop"] == (1000 + 2000 + 500) + 3 * (2 + 10)  # new context, plus input and output


def test_worktree_chats_count_toward_their_repository_from_the_store(tmp_path):
    from headroom import ingest
    from headroom.analytics import tokens

    source, data = tmp_path / "projects", tmp_path / "data"
    for i, records in enumerate(_repo_and_two_worktrees()):
        write_chat(source, f"folder{i}", f"chat{i}", records)
    ingest.ingest(source, data)
    built = roadmap.build(tokens.load(source, data), now=NOW)
    assert [p["name"] for p in built["projects"]] == ["shop", "blog"]
    assert ingest.summary(data)["projects"] == 2


def test_lever_long_chats(tmp_path):
    records, context = [], 20_000
    for n in range(1, 31):
        records += [prompt(f"step {n}", at(1, n)), reply(at(1, n), read=context, write=2_000)]
        context += 2_000
    data = week_of(tmp_path, [records])
    assert data["lever"]["id"] == "long_chats"
    assert data["lever"]["estimate"] is True
    assert data["lever"]["saving"] > 0


def test_lever_cold_restart_after_the_cache_expired(tmp_path):
    records = [prompt("fix it", at(1)), reply(at(1), read=0, write=30_000),
               prompt("and the test", at(1, 2)), reply(at(1, 2), read=30_000, write=1_000),
               prompt("back after lunch", at(1, 90)), reply(at(1, 90), read=0, write=31_500)]
    lever = week_of(tmp_path, [records])["lever"]
    assert lever["id"] == "cold_restarts"
    assert lever["saving"] == 31_500
    assert "1 time " in lever["why"]


def test_no_lever_when_nothing_stands_out(tmp_path):
    records = [prompt("small fix", at(1)), reply(at(1), read=10_000, write=500),
               prompt("thanks", at(1, 1)), reply(at(1, 1), read=10_500, write=100)]
    assert week_of(tmp_path, [records])["lever"] is None


# ── the page and the command ──

def test_every_component_has_a_front_end():
    for c in components.COMPONENTS:
        assert server.component_script(c.id), c.id
    assert components.listing()[0]["id"] == "token-roadmap"


def test_app_serves_components_and_refuses_other_hosts(tmp_path, monkeypatch):
    from headroom.web.app import create_app

    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path))
    write_chat(tmp_path / "projects", "p", "c", [prompt("hello there", at(0)), reply(at(0), write=10)])
    c = create_app().test_client()
    assert b"Analytics" in c.get("/analytics").data
    assert [x["id"] for x in c.get("/api/analytics").get_json()][:2] == ["token-roadmap", "nudges-helped"]
    assert "empty" in c.get("/api/analytics/token-roadmap").get_json()
    assert b"token-roadmap" in c.get("/components/token-roadmap.js").data
    assert c.get("/api/analytics/nope").status_code == 404
    assert c.get("/components/..%2Fserver.js").status_code == 404
    assert c.get("/api/analytics", headers={"Host": "evil.example"}).status_code == 403


def test_cli_analytics_json(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path))
    assert cli.main(["analytics", "token-roadmap", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["empty"] is True
