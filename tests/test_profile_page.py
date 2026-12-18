"""The Profile page (step 5): what Headroom learned (the memory facade), what you tell Headroom (the
details file), and each kind kept, to view, export or delete (`web/kept.py`). Made-up data."""

import io
import json
import os
import re
import stat
import sys
import zipfile

import pytest
from test_memory_facade import full  # noqa: F401 (a fixture)
from test_profile import PROMPT_TEXT

from headroom import store
from headroom.rubric.engine import short_example
from headroom.web import kept, saved
from headroom.web.app import create_app

ORIGIN = {"Origin": "http://localhost"}


@pytest.fixture
def data(tmp_path):
    d = tmp_path / "data"
    d.mkdir()
    return d


def client_for(data):
    return create_app(data.parent / "projects", data).test_client()


def post(c, url, body, **headers):
    return c.post(url, data=json.dumps(body), content_type="application/json", headers={**ORIGIN, **headers})


# ---------- what Headroom has learned ----------


def test_the_page_shows_what_was_learned_with_an_example_of_each_missed_point(full):  # noqa: F811
    page = client_for(full).get("/profile").get_data(as_text=True)
    assert "From 12 tasks" in page
    # The one point missed shows one of the labelled GOOD examples, not a "Practise it" link.
    assert f"e.g. &ldquo;{short_example('where')}&rdquo;" in page
    assert "Practise it" not in page and 'href="/plan#step-where"' not in page
    assert "caveman-at-80" in page and "taken 3 (75%)" in page and "ignored 1" in page
    assert "12 tasks" in page and "1 time in everything kept" in page
    assert 'data-layer="profile" data-status="ok"' in page
    assert PROMPT_TEXT not in page


def test_the_average_prompt_score_leads_what_was_learned(full):  # noqa: F811
    c = client_for(full)
    average = c.get("/api/profile").get_json()["profile"]["data"]["average"]
    page = c.get("/profile").get_data(as_text=True)
    block = re.search(r"<p class=\"pf-average\" data-average>(.*?)</p>", page, re.S)
    assert block, "the average shows as its own block"
    text = re.sub(r"<[^>]+>", "", block.group(1))
    assert "Average prompt score" in text and f"{average:.1f}" in text and "/ 10" in text
    # It comes first in the card, before the task count and the points missed.
    assert page.index("data-average") < page.index("From 12 tasks") < page.index("The points you usually miss")
    # Said once: the note under it no longer repeats the number.
    assert ", average " not in page


def test_no_average_block_before_anything_is_scored(data):
    page = client_for(data).get("/profile").get_data(as_text=True)
    assert "data-average" not in page and "Average prompt score" not in page


def test_the_page_with_nothing_kept_says_no_data_yet_for_every_layer(data):
    page = client_for(data).get("/profile").get_data(as_text=True)
    for layer in ("profile", "snapshot", "episodes", "limit_hits"):
        assert f'data-layer="{layer}" data-status="no data"' in page
    assert "from 10 tasks" in page
    # Rows that would only say there is nothing are left out.
    assert 'data-layer="nudge_rates"' not in page and "Nudges you took" not in page
    assert "This chat" not in page


# ---------- project names, the top three points, no jump menu ----------


def _snapshot_with_projects(data, cwds_tasks):
    """A store whose chats ran in these folders, and a snapshot naming their projects by key."""
    conn = store.connect(data / store.DB_NAME)
    projects = []
    for n, (cwd, tasks) in enumerate(cwds_tasks):
        conn.execute("INSERT INTO sessions (session_id, cwd, project_name) VALUES (?,?,?)", (f"c{n}", cwd, None))
        projects.append({"key": store.project_key(cwd), "tasks": tasks, "enough_data": tasks >= 10, "weakest": ["plan"]})
    conn.commit()
    conn.close()
    (data / "snapshot.json").write_text(json.dumps({"snapshot_version": 1, "tasks": 30, "weakest": ["plan"], "projects": projects}))


def test_projects_show_their_folder_names_and_small_ones_fold(data):
    _snapshot_with_projects(data, [("/Users/sam/code/shop", 20), ("/Users/sam/code/blog", 3), ("/Users/sam/x/notes", 2)])
    page = client_for(data).get("/profile").get_data(as_text=True)
    assert ">shop<" in page and ">blog<" in page and ">notes<" in page
    assert "project " + store.project_key("/Users/sam/code/shop")[:8] not in page
    head, _, folded = page.partition("data-few-projects")
    assert ">shop<" in head and ">blog<" in folded and ">notes<" in folded
    assert "2 more with fewer than 10 tasks" in page
    assert "/Users/sam" not in page  # names only, never the path


def test_a_long_or_hostile_folder_name_is_escaped_and_wraps(data):
    long_name = "a-very-long-folder-name-without-any-spaces-in-it-at-all-" * 3 + "<img src=x onerror=alert(1)>"
    _snapshot_with_projects(data, [(f"/Users/sam/code/{long_name}", 20)])
    page = client_for(data).get("/profile").get_data(as_text=True)
    assert "&lt;img src=x onerror=alert(1)&gt;" in page and "<img src=x" not in page
    css = (kept.Path(kept.__file__).parent / "static" / "headroom.css").read_text()
    card = css[css.index(".pf-card {"):]
    assert "overflow-wrap: anywhere" in card[:card.index("}")]  # a long name breaks, never overflows


def test_only_the_top_three_points_show_until_asked(data):
    from test_profile import _add

    conn = store.connect(data / store.DB_NAME)
    for n in range(12):
        _add(conn, n, n % 5, ["goal"])  # six points missed every time
    conn.commit()
    conn.close()
    page = client_for(data).get("/profile").get_data(as_text=True)
    top, _, rest = page.partition("data-more-points")
    assert top.count("data-example") == 3
    assert rest.count("data-example") == 3 and "Show all 6" in page


def test_no_jump_menu_but_the_parts_keep_their_ids(data):
    # The site map's modest title has no row of jump links; Home still links to #kept-title.
    page = client_for(data).get("/profile").get_data(as_text=True)
    assert 'aria-label="On this page"' not in page
    for anchor in ("learned-title", "projects-title", "tell-title", "kept-title"):
        assert f'id="{anchor}"' in page


# ---------- the new look (site map and design system) ----------

OLD_CLASSES = ("button", "pill", "card", "tile", "tabs", "more", "page-menu", "empty-state", "rows",
               "row-end", "small-button", "outline", "danger", "muted", "lead", "label", "section", "stack",
               "page-head", "details-form", "field", "prompt-box", "small", "mono", "actions", "kept")
OLD_TOKENS = ("--accent", "--ground", "--muted", "--card2", "--cool", "--cool2", "--new", "--line",
              "--focus", "--font-sans", "--line-on-dark", "--track-on-dark")


def _classes(page):
    return {c for attr in re.findall(r'class="([^"]*)"', page) for c in attr.split()}


def test_profile_sections_are_cards_and_only_save_is_the_primary_button(full):  # noqa: F811
    c = client_for(full)
    page = c.get("/profile").get_data(as_text=True)
    main = page[page.index("<main"):page.index("</main>")]
    assert '<h1 class="pf-title">What Headroom knows</h1>' in main
    grid = main[main.index('class="pf-grid"'):main.index('class="pf-card pf-card-wide"')]
    assert grid.count('class="pf-card') >= 4  # learned, per project, nudges, what you tell
    assert main.count('class="pf-card pf-card-wide"') == 1  # what is kept, full width
    assert main.index('aria-labelledby="kept-title"') > main.index('class="pf-card pf-card-wide"')
    primaries = re.findall(r'<button class="pf-btn pf-btn-primary"[^>]*>([^<]*)<', main)
    assert primaries == ["Save details"] and main.count("pf-btn-primary") == 1
    post(c, "/api/profile/collecting", {"paused": True})
    paused = c.get("/profile").get_data(as_text=True)
    assert 'data-paused="yes"' in paused and paused.count("pf-btn-primary") == 1


def test_profile_uses_none_of_the_old_look(full):  # noqa: F811
    main = client_for(full).get("/profile").get_data(as_text=True)
    main = main[main.index("<main"):main.index("</main>")]
    assert not _classes(main) & set(OLD_CLASSES)
    assert not re.search(r"#[0-9a-fA-F]{3,8}\b", main.replace("#step-", "").replace("#kept", ""))


def test_profile_css_uses_only_the_new_tokens():
    css = (kept.Path(kept.__file__).parent / "static" / "headroom.css").read_text()
    root_end = css.index("}", css.index(":root"))
    rules = [r for r in re.split(r"(?<=})", css[root_end + 1:]) if ".pf-" in r]
    assert rules, "Profile's rules are its own (.pf-...)"
    body = "".join(rules)
    for name in OLD_TOKENS:
        assert not re.search(re.escape(f"var({name})"), body), name
    assert not re.search(r"#[0-9a-fA-F]{3,8}\b", body)
    grid = css[css.index(".pf-grid {"):]
    assert "align-items: start" in grid[:grid.index("}")]  # each card is as tall as its content
    for gone in (".row-end", ".small-button", ".button.danger", ".details-form", ".more ", ".page-menu", ".kept pre"):
        assert gone not in css, gone


def _project_rows_end(page):
    return re.findall(r'<span class="pf-row-end pf-text">(.*?)</span>', page, re.S)


def test_a_project_row_names_its_points_by_their_labels_never_their_ids(data):
    """A project row says "usually misses Finished product", not "done". The snapshot file
    and /api/profile keep the ids: the mod reads them."""
    from headroom.rubric import RULES

    points = list(RULES.points)
    _snapshot_with_projects(data, [(f"/Users/sam/code/p{n}", 20) for n in range(len(points))])
    snap = json.loads((data / "snapshot.json").read_text())
    for n, project in enumerate(snap["projects"]):
        project["weakest"] = points[n:] + points[:n]  # every point comes first once
    (data / "snapshot.json").write_text(json.dumps(snap))
    on_disk = (data / "snapshot.json").read_text()
    c = client_for(data)
    rows = _project_rows_end(c.get("/profile").get_data(as_text=True))
    assert len(rows) == len(points)
    for n, row in enumerate(rows):
        first = (points[n:] + points[:n])[:3]
        assert row == "usually misses " + ", ".join(RULES.labels[p] for p in first)  # the top three, in order
    for row in rows:
        names = row.removeprefix("usually misses ").split(", ")
        assert not set(names) & set(points), row
    assert "usually misses Finished product" in rows[points.index("done")]
    assert (data / "snapshot.json").read_text() == on_disk
    api = c.get("/api/profile").get_json()["snapshot"]["data"]["projects"]
    assert [p["weakest"] for p in api] == [p["weakest"] for p in snap["projects"]]


def test_a_project_row_fails_soft_on_an_unknown_point_or_a_damaged_snapshot(data):
    _snapshot_with_projects(data, [("/Users/sam/code/shop", 20)])
    snap = json.loads((data / "snapshot.json").read_text())
    snap["projects"][0]["weakest"] = ["done", "<b>new-point</b>"]
    (data / "snapshot.json").write_text(json.dumps(snap))
    page = client_for(data).get("/profile").get_data(as_text=True)
    assert _project_rows_end(page) == ["usually misses Finished product, &lt;b&gt;new-point&lt;/b&gt;"]
    snap["projects"][0]["weakest"] = "done"  # not a list: left as it was
    (data / "snapshot.json").write_text(json.dumps(snap))
    assert client_for(data).get("/profile").status_code == 200


def test_project_names_come_from_the_store_read_only(data):
    from headroom.memory.facade import Memory

    _snapshot_with_projects(data, [("/Users/sam/code/shop", 20)])
    assert Memory(data).project_names() == {store.project_key("/Users/sam/code/shop"): "shop"}
    assert Memory(data.parent / "nothing").project_names() == {}


def test_api_profile_is_the_facade_s_answers(full):  # noqa: F811
    body = client_for(full).get("/api/profile").get_json()
    assert {k: v["status"] for k, v in body.items()} == {
        "profile": "ok", "snapshot": "ok", "nudge_rates": "ok", "episodes": "ok", "limit_hits": "ok"
    }


# ---------- what you tell Headroom ----------


def test_details_are_saved_for_this_user_only_and_shown_again(data):
    c = client_for(data)
    assert c.get("/api/profile/details").get_json() == {"experience": "", "languages": "", "projects": ""}
    answer = post(c, "/api/profile/details", {"experience": "a few years", "languages": "Python,\n TypeScript"})
    assert answer.status_code == 200
    assert answer.get_json() == {"experience": "a few years", "languages": "Python, TypeScript", "projects": ""}
    path = data / kept.DETAILS_FILE
    if sys.platform != "win32":  # Windows has no POSIX modes
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert 'value="a few years"' in c.get("/profile").get_data(as_text=True)


def test_details_refuse_unknown_fields_long_text_and_other_origins(data):
    c = client_for(data)
    assert post(c, "/api/profile/details", {"password": "x"}).status_code == 400
    assert post(c, "/api/profile/details", {"languages": 3}).status_code == 400
    assert post(c, "/api/profile/details", {"projects": "x" * (kept.MAX_DETAIL_CHARS + 1)}).status_code == 400
    assert post(c, "/api/profile/details", ["experience"]).status_code == 400
    assert post(c, "/api/profile/details", {"experience": "x"}, Origin="http://evil.example").status_code == 403
    assert c.post("/api/profile/details", data="experience=x", headers=ORIGIN).status_code == 415
    assert not (data / kept.DETAILS_FILE).exists()


def test_clearing_every_detail_removes_the_file(data):
    c = client_for(data)
    post(c, "/api/profile/details", {"experience": "new"})
    post(c, "/api/profile/details", {"experience": "  "})
    assert not (data / kept.DETAILS_FILE).exists()


# ---------- what Headroom keeps ----------


def _keep_everything(data):
    conn = store.connect(data / store.DB_NAME)
    conn.execute("INSERT INTO limit_hits VALUES ('l1', 's1', '2026-12-04T09:00:00Z', 'five_hour', NULL)")
    conn.commit()
    conn.close()
    (data / "raw" / "p").mkdir(parents=True)
    (data / "raw" / "p" / "c.jsonl").write_text('{"made": "up"}\n')
    (data / "snapshot.json").write_text('{"snapshot_version": 1}')
    (data / "mod-log").mkdir()
    (data / "mod-log" / "chat.jsonl").write_text('{"event": "hold"}\n')
    (data / "nudges.json").write_text("[]")
    (data / "profile.json").write_text('{"level":2,"set":"2026-12-09"}')
    (data / "tour-seen").write_text("seen\n")
    (data / "advice.json").write_text('{"advice": []}')
    saved.save_prompt(data, "Add a login page to app.py")
    kept.save_details(data, {"experience": "new", "languages": "", "projects": ""})
    (data / "app.log").write_text("app started\n")


def test_every_kind_is_a_numbered_row(data):
    _keep_everything(data)
    rows = client_for(data).get("/api/profile/kept").get_json()
    assert [r["number"] for r in rows] == [f"{n:02d}" for n in range(1, len(kept.KINDS) + 1)]
    present = {r["id"]: r["present"] for r in rows}
    assert present == {k.id: k.id != "search-model" for k in kept.KINDS}
    page = client_for(data).get("/profile").get_data(as_text=True)
    for k in kept.KINDS:
        assert f'data-kind="{k.id}"' in page


def test_view_shows_a_file_s_content_and_the_store_s_counts(data):
    _keep_everything(data)
    c = client_for(data)
    assert c.get("/api/profile/kept/profile-details").get_json()["content"]["experience"] == "new"
    history = c.get("/api/profile/kept/history").get_json()
    parts = {p["name"]: p for p in history["parts"]}
    assert parts["headroom.db"]["rows"]["limit_hits"] == 1
    assert parts["raw"]["files"] == 1
    assert c.get("/api/profile/kept/nope").status_code == 404
    assert c.get("/api/profile/kept/..%2F..%2Fetc").status_code == 404


def test_export_one_kind_and_everything(data):
    _keep_everything(data)
    c = client_for(data)
    one = c.get("/api/profile/export?kind=plan-prompts")
    assert one.status_code == 200 and "attachment" in one.headers["Content-Disposition"]
    assert json.loads(one.data)[0]["text"] == "Add a login page to app.py"

    history = zipfile.ZipFile(io.BytesIO(c.get("/api/profile/export?kind=history").data))
    assert sorted(history.namelist()) == ["history/headroom.db", "history/raw/p/c.jsonl"]

    everything = zipfile.ZipFile(io.BytesIO(c.get("/api/profile/export").data))
    names = everything.namelist()
    assert "profile-details/profile-details.json" in names and "mod-log/mod-log/chat.jsonl" in names
    assert not any(n.endswith(("-wal", "-shm")) for n in names)


def test_export_of_nothing_or_an_unknown_kind_is_404(data):
    c = client_for(data)
    assert c.get("/api/profile/export?kind=plan-prompts").status_code == 404
    assert c.get("/api/profile/export?kind=history").status_code == 404
    assert c.get("/api/profile/export").status_code == 404
    assert c.get("/api/profile/export?kind=../app.json").status_code == 404


def test_delete_one_kind_needs_its_confirmation(data):
    _keep_everything(data)
    c = client_for(data)
    assert post(c, "/api/profile/delete", {"kind": "history"}).status_code == 400  # no confirmation
    assert post(c, "/api/profile/delete", {"kind": "history", "confirm": "snapshot"}).status_code == 400
    assert post(c, "/api/profile/delete", {"kind": "/etc", "confirm": "/etc"}).status_code == 400
    assert post(c, "/api/profile/delete", {"kind": "history", "confirm": "history"}, Origin="http://evil.example").status_code == 403
    assert (data / store.DB_NAME).exists()

    answer = post(c, "/api/profile/delete", {"kind": "history", "confirm": "history"})
    assert answer.status_code == 200 and answer.get_json()["deleted"] is True
    assert not (data / store.DB_NAME).exists() and not (data / "raw").exists()
    assert (data / "snapshot.json").exists() and (data / saved.PROMPTS_FILE).exists()  # one kind at a time
    assert post(c, "/api/profile/delete", {"kind": "history", "confirm": "history"}).get_json()["deleted"] is False


@pytest.mark.skipif(sys.platform == "win32", reason="making a link needs extra rights on Windows")
def test_delete_removes_a_link_and_never_what_it_points_to(data, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "keep-me.txt").write_text("not Headroom's")
    os.symlink(outside, data / "mod-log")
    assert kept.view(data, "mod-log")["present"] is False  # a link is not followed
    assert kept.delete(data, "mod-log") is True
    assert not (data / "mod-log").exists() and (outside / "keep-me.txt").exists()


def test_the_app_s_own_files_are_not_a_kind():
    # app.json says where the running app listens; claude-mod is the installed mod Claude Code loads.
    names = {n for k in kept.KINDS for n in k.paths}
    assert not names & {"app.json", "claude-mod"}


# ---------- privacy checklist gap 3: nothing kept is left out ----------


def test_the_app_s_log_is_a_kind_you_can_delete(data):
    (data / "app.log").write_text("app started\n")
    rows = {r["id"]: r for r in kept.listing(data)}
    assert rows["app-log"]["present"] is True
    assert kept.delete(data, "app-log") is True
    assert not (data / "app.log").exists()


def test_deleting_history_also_deletes_a_damaged_search_cache(data):
    (data / "vectors.db.damaged").write_text("moved aside by search")
    assert kept.delete(data, "history") is True
    assert not (data / "vectors.db.damaged").exists()


def test_every_file_headroom_writes_is_listed_or_is_the_app_s_own(data):
    # The names Headroom writes into its folder (ingest, search, the mod, the app).
    written = {"headroom.db", "headroom.db-wal", "headroom.db-shm", "raw", "vectors.db", "vectors.db.damaged",
               "snapshot.json", "mod-log", "nudges.json", "models", saved.PROMPTS_FILE, kept.DETAILS_FILE,
               "advice.json", "app.log", "app.json", "claude-mod", "paused.json",
               "profile.json", "tour-seen"}  # the last two: the mod's tour (mod/hooks/profile.ts, tour.ts)
    listed = {n for k in kept.KINDS for n in k.paths}
    # The app's address, the installed mod, and the Pause collecting setting.
    assert written - listed == {"app.json", "claude-mod", "paused.json"}


def test_delete_everything_needs_the_typed_words(data):
    _keep_everything(data)
    c = client_for(data)
    assert post(c, "/api/profile/delete", {"kind": "everything"}).status_code == 400
    assert post(c, "/api/profile/delete", {"kind": "everything", "confirm": "everything"}).status_code == 400
    assert post(c, "/api/profile/delete", {"kind": "everything", "confirm": kept.DELETE_ALL_WORDS},
                Origin="http://evil.example").status_code == 403
    assert (data / store.DB_NAME).exists()

    answer = post(c, "/api/profile/delete", {"kind": "everything", "confirm": kept.DELETE_ALL_WORDS})

    assert answer.status_code == 200 and answer.get_json()["deleted"] is True
    assert not any(r["present"] for r in answer.get_json()["kept"])


def test_delete_everything_keeps_the_installed_mod_and_the_app_s_address(data):
    _keep_everything(data)
    (data / "claude-mod" / "mod").mkdir(parents=True)
    (data / "claude-mod" / "mod" / "register.tsx").write_text("// the installed mod")
    (data / "app.json").write_text('{"port": 8765}')

    assert kept.delete_all(data) is True

    assert (data / "claude-mod" / "mod" / "register.tsx").is_file()
    assert (data / "app.json").is_file()
    assert sorted(p.name for p in data.iterdir()) == ["app.json", "claude-mod"]


def test_a_log_held_open_by_the_app_is_emptied_instead(data, monkeypatch):
    # On Windows the running app holds app.log open, so it cannot be removed; it is emptied.
    log = data / "app.log"
    log.write_text("old lines\n")
    real_unlink = type(log).unlink

    def refuse(self, *a, **k):
        if self.name == "app.log":
            raise PermissionError("in use")
        return real_unlink(self, *a, **k)

    monkeypatch.setattr(type(log), "unlink", refuse)
    assert kept.delete(data, "app-log") is True
    assert log.read_text() == ""


def test_the_page_offers_delete_everything():
    page_source = (kept.Path(kept.__file__).parent / "templates" / "profile.html").read_text()
    assert "Delete everything" in page_source and f'Type "{kept.DELETE_ALL_WORDS}"' in page_source
