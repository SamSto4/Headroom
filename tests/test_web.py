"""The platform app (`web/app.py`): four pages and a nav, the Host check, Home's score, "no data
yet" everywhere instead of an error, one stylesheet for every colour, nothing from the internet,
and `headroom` opening it (made-up store; counts only)."""

import json
import re
import threading
from datetime import UTC, datetime, timedelta
from importlib import resources

import pytest
from werkzeug.serving import make_server

from headroom import cli, store
from headroom.analytics import components, scores
from headroom.rubric import RULES
from headroom.web import app as web_app
from headroom.web import home, server, socials
from headroom.web.app import PAGES, create_app
from headroom.web.steps import BY_POINT

NOW = datetime(2026, 5, 10, 12, 0, tzinfo=UTC)
PROMPT_TEXT = "a made-up prompt that must never be shown"
PAGE_PATHS = [address for _, address, _ in PAGES]
# The stored score of a task meeting n of 7 points, as ingest stores it (rounded to 0.1).
S = {n: round(n / 7 * 10, 1) for n in range(8)}


def _add(conn, n, ts, role, met_points=()):
    """One typed prompt and its score; `met_points` are the points it met."""
    uuid = f"u{n}"
    conn.execute(
        "INSERT INTO prompts (uuid, session_id, ts, kind, text, own_text) VALUES (?,?,?,?,?,?)",
        (uuid, "s1", ts, "typed", PROMPT_TEXT, PROMPT_TEXT),
    )
    is_task = role == "task"
    met = len(met_points)
    verdict = ("hold" if met < 3 else "silent") if is_task else "bypass"
    conn.execute(
        """INSERT INTO prompt_scores (uuid, session_id, rules_version, verdict, role, met, score10,
               goal, "where", context, done, example, constraints, plan)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            uuid, "s1", RULES.version, verdict, role,
            met if is_task else None,
            round(met / 7 * 10, 1) if is_task else None,
            *[(int(p in met_points) if is_task else None) for p in RULES.points],
        ),
    )


def _store(data):
    """A store with four tasks (two in the last 7 days, one the 7 days before, one older) and a reply."""
    data.mkdir(parents=True, exist_ok=True)
    conn = store.connect(data / store.DB_NAME)
    _add(conn, 1, "2026-04-01T10:00:00Z", "task", ["goal"])
    _add(conn, 2, "2026-05-01T10:00:00Z", "task", ["goal", "where"])
    _add(conn, 3, "2026-05-09T09:00:00Z", "task", ["goal", "where", "done", "context"])
    _add(conn, 4, "2026-05-09T10:00:00Z", "task", ["goal", "where", "done", "context", "plan", "example"])
    _add(conn, 5, "2026-05-09T10:01:00Z", "reply")
    conn.commit()
    return conn


@pytest.fixture
def folders(tmp_path):
    source, data = tmp_path / "projects", tmp_path / "data"
    source.mkdir()
    return source, data


@pytest.fixture
def client(folders):
    return create_app(*folders).test_client()


# ---------- pages, nav, Host check ----------


@pytest.mark.parametrize("path", PAGE_PATHS)
def test_every_page_renders_with_the_nav_and_marks_itself(client, path):
    page = client.get(path)
    assert page.status_code == 200
    html = page.get_data(as_text=True)
    for _, address, label in PAGES:
        assert f'href="{address}"' in html and label in html
    current = re.findall(r'<a href="([^"]+)" aria-current="page">', html)
    assert current == [path]
    assert "/static/headroom.css" in html


def test_no_page_says_plan_and_build(client):
    for path in PAGE_PATHS:
        assert "Plan and build" not in client.get(path).get_data(as_text=True), path


def test_the_nav_names_plan_and_write(client):
    nav = client.get("/").get_data(as_text=True).split('<nav class="site-nav"', 1)[1].split("</nav>", 1)[0]
    assert [re.sub(r"<[^>]+>", "", a).strip() for a in re.findall(r"<a .*?</a>", nav, re.S)] == \
        ["Home", "Plan and write", "Analytics", "Advisor", "Profile"]  # Advisor: the fifth item


@pytest.mark.parametrize("path", [*PAGE_PATHS, "/api/home", "/api/analytics", "/api/analytics/token-roadmap",
                                  "/components/token-roadmap.js", "/static/headroom.css", "/api/health"])
def test_other_hosts_are_refused_everywhere(client, path):
    assert client.get(path, headers={"Host": "evil.example"}).status_code == 403
    assert client.get(path, headers={"Host": "127.0.0.1.evil.example:8000"}).status_code == 403
    assert client.get(path, headers={"Host": "127.0.0.1:8123"}).status_code == 200
    assert client.get(path, headers={"Host": "localhost:8123"}).status_code == 200


def test_unknown_addresses_are_plain_404s(client):
    for path in ("/nope", "/api/analytics/nope", "/components/nope.js", "/components/..%2Fapp.js",
                 "/static/../app.py"):
        answer = client.get(path)
        assert answer.status_code == 404, path
        assert b"Traceback" not in answer.data


def test_pages_say_they_are_local_and_keep_no_cache(client):
    answer = client.get("/")
    assert answer.headers["Cache-Control"] == "no-store"
    assert "default-src 'self'" in answer.headers["Content-Security-Policy"]


def test_the_footer_is_the_makers_under_a_divider_and_nothing_else(client):
    # The GitHub and LinkedIn links sit under the line; the local-files line is gone.
    foot = client.get("/").get_data(as_text=True).split('<footer class="wrap site-foot">', 1)[1].split("</footer>", 1)[0]
    assert '<ul class="makers"' in foot
    assert "foot-note" not in foot and "Nothing leaves it" not in foot
    css = client.get("/static/headroom.css").get_data(as_text=True)
    makers = re.search(r"\n\.makers \{([^}]*)\}", css).group(1)
    assert "border-top: var(--border)" in makers
    assert ".foot-note" not in css


# ---------- the makers' footer: name, GitHub, LinkedIn ----------
# Both makers on every page, each with a LinkedIn link; a maker without a safe link shows none.


@pytest.mark.parametrize("path", PAGE_PATHS)
def test_every_footer_names_both_makers_with_github(client, path):
    foot = client.get(path).get_data(as_text=True).split("<footer", 1)[1]
    for name, user in (("Sam", "SamSto4"), ("Yoshi", "YoshiBrownies")):
        assert name in foot and user in foot
        assert f'href="https://github.com/{user}"' in foot


def test_footer_links_open_apart_and_send_nothing(client):
    foot = client.get("/plan").get_data(as_text=True).split("<footer", 1)[1]
    for tag in re.findall(r"<a [^>]*>", foot):
        assert 'target="_blank"' in tag and 'rel="noopener noreferrer"' in tag
        assert re.search(r'href="https://[^"?#]+"', tag), tag


def test_yoshis_footer_shows_his_linkedin(client):
    foot = client.get("/").get_data(as_text=True).split("<footer", 1)[1]
    assert 'href="https://www.linkedin.com/in/yehoshua-briones-97052a348/"' in foot


def test_sams_footer_shows_his_linkedin(client):
    # Both makers show a LinkedIn link.
    foot = client.get("/").get_data(as_text=True).split("<footer", 1)[1]
    assert 'href="https://www.linkedin.com/in/sam-stokar-598428406/"' in foot
    assert all(m["linkedin_url"] for m in socials.makers())


def test_a_missing_or_unsafe_linkedin_shows_no_link(monkeypatch):
    monkeypatch.setattr(socials, "MAKERS", (socials.Maker("Sam", "SamSto4", ""),
                                            socials.Maker("Yoshi", "YoshiBrownies", "http://x.example")))
    assert [m["linkedin_url"] for m in socials.makers()] == [None, None]


@pytest.mark.parametrize("url", [
    "https://www.linkedin.com/in/someone/",
    "https://linkedin.com/in/someone",
])
def test_a_linkedin_profile_link_is_kept(monkeypatch, url):
    monkeypatch.setattr(socials, "MAKERS", (socials.Maker("Sam", "SamSto4", url),))
    assert socials.makers()[0]["linkedin_url"] == url


@pytest.mark.parametrize("url", [
    "http://www.linkedin.com/in/someone/",       # not https
    "https://example.com/in/someone/",           # another host
    "https://linkedin.com.evil.example/in/x",    # looks like LinkedIn, is not
    "https://evil.example/https://www.linkedin.com/",
    "https://wwwlinkedin.com/in/x",
    "https://www.linkedin.com@evil.example/in/x",
    "https://[::1/in/x",                         # does not parse
    "javascript:alert(1)",
])
def test_a_link_that_is_not_linkedin_over_https_is_dropped(monkeypatch, url):
    monkeypatch.setattr(socials, "MAKERS", (socials.Maker("Sam", "SamSto4", url),))
    assert socials.makers()[0]["linkedin_url"] is None


# ---------- the analytics routes, moved from the standard-library server unchanged ----------


def test_analytics_routes_are_unchanged(client):
    assert client.get("/api/analytics").get_json() == components.listing()
    data = client.get("/api/analytics/token-roadmap").get_json()
    assert data["empty"] is True
    script = client.get("/components/token-roadmap.js")
    assert script.mimetype == "text/javascript" and b"token-roadmap" in script.data
    assert b"Analytics" in client.get("/analytics").data


def test_every_component_has_a_card():
    for c in components.COMPONENTS:
        assert web_app.component_script(c.id), c.id


def test_a_failing_component_answers_no_data_yet(client, monkeypatch):
    def broken(_replies, days=7):
        raise RuntimeError("boom")

    broken_one = components.Component("token-roadmap", "Token roadmap", "x", broken)
    monkeypatch.setattr(components, "get", lambda cid: broken_one if cid == "token-roadmap" else None)
    answer = client.get("/api/analytics/token-roadmap")
    assert answer.status_code == 200
    assert answer.get_json() == {
        "status": "no data", "headline": None, "message": "No data yet.", "filter": None,
        "timeframe": {"key": "7d", "days": 7, "label": "Last 7 days"},
    }


# ---------- Home ----------


def test_window_average_counts_tasks_in_the_window_only(tmp_path):
    conn = _store(tmp_path / "data")
    week_ago = datetime(2026, 5, 3, 12, 0, tzinfo=UTC)
    assert scores.window_average(conn, week_ago, NOW) == (round((S[4] + S[6]) / 2, 1), 2)
    assert scores.window_average(conn, datetime(2026, 1, 1, tzinfo=UTC), datetime(2026, 2, 1, tzinfo=UTC)) == (None, 0)


def test_home_numbers_match_the_scores_summary(tmp_path):
    conn = _store(tmp_path / "data")
    built = home.build(conn)
    assert built["status"] == "ok" and built["tasks"] == 4
    # Constraints is missed by all four tasks: the point missed most, the only one Home shows.
    assert built["most_missed"] == [
        {"point": "constraints", "label": RULES.labels["constraints"], "missed": 4, "share": 100,
         "meaning": BY_POINT["constraints"].check}
    ]
    # Only the newest task: Home shows its score, not a list.
    assert [t["score"] for t in built["latest"]] == [S[6]]
    # Dropped from Home: the average and its 7-day trend.
    assert "average" not in built and "trend" not in built
    assert PROMPT_TEXT not in json.dumps(built)


def _mod_log(data, chat, entries):
    folder = data / "mod-log"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{chat}.jsonl").write_text("\n".join(json.dumps(e) for e in entries) + "\n")


def _reply(conn, n, ts, cached=600, new=400, session="s1"):
    """One Claude Code reply: `cached` tokens re-read, `new` tokens written (counts only)."""
    conn.execute(
        """INSERT INTO turns (message_id, session_id, ts, model, input_tokens, output_tokens,
               cache_read_tokens, cache_creation_tokens, cache_write_1h_tokens) VALUES (?,?,?,?,?,?,?,?,?)""",
        (f"m{n}", session, ts, "claude-made-up", 0, new, cached, 0, 0),
    )


def _limit_hit(conn, n, ts, resets_at):
    conn.execute(
        "INSERT INTO limit_hits (uuid, session_id, ts, limit_name, resets_at) VALUES (?,?,?,?,?)",
        (f"l{n}", "s1", ts, "five_hour", resets_at),
    )


def _connect(data):
    data.mkdir(parents=True, exist_ok=True)
    return store.connect(data / store.DB_NAME)


def test_latest_names_the_first_missed_point_in_rubric_order(tmp_path):
    conn = _connect(tmp_path / "data")
    _add(conn, 1, "2026-05-09T10:00:00Z", "task", ["goal", "where"])
    (task,) = home.latest(conn)
    assert task["missed"] == {"point": "context", "title": BY_POINT["context"].title}
    assert task["verdict"] == "Held" and task["score"] == S[2]


def test_latest_says_nothing_missed_when_all_seven_are_met(tmp_path):
    conn = _connect(tmp_path / "data")
    _add(conn, 1, "2026-05-09T10:00:00Z", "task", list(RULES.points))
    assert home.latest(conn)[0]["missed"] is None


def test_latest_names_no_missed_point_for_a_small_task(tmp_path):
    conn = _connect(tmp_path / "data")
    _add(conn, 1, "2026-05-09T10:00:00Z", "task", ["goal"])
    conn.execute("UPDATE prompt_scores SET verdict = 'pass'")
    (task,) = home.latest(conn)
    assert task["verdict"] == "Small task" and task["missed"] is None


def test_week_has_limit_hits_and_the_7_day_series(folders):
    _, data = folders
    conn = _store(data)
    _limit_hit(conn, 1, "2026-05-08T10:00:00Z", 1778248800)
    _limit_hit(conn, 2, "2026-05-09T10:00:00Z", 1778335200)
    _limit_hit(conn, 3, "2026-04-01T10:00:00Z", 1775052000)  # older than the week
    _reply(conn, 1, "2026-05-09T10:02:00Z")
    conn.commit()
    week = home.week(conn, data, NOW)
    assert week["limits"] == {"hits": 2}
    days = week["tokens"]["days"]
    assert len(days) == 8  # a part day, then seven whole days, as on the Analytics chart
    assert all(set(d) == {"date", "label", "cached", "new", "since"} for d in days)
    assert sum(d["cached"] for d in days) == 600 and sum(d["new"] for d in days) == 400


def test_the_week_bars_add_up_to_the_total_with_a_part_day_first(folders):
    # The total is the last 7 x 24 hours, so the hours before the first whole day
    # get a bar of their own; before, a reply in them counted in the total and in no bar.
    _, data = folders
    conn = _store(data)
    _reply(conn, 1, (NOW - timedelta(days=7, hours=-1)).strftime("%Y-%m-%dT%H:%M:%SZ"), cached=0, new=500)
    _reply(conn, 2, (NOW - timedelta(days=7, hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ"), cached=0, new=9)  # before the week
    _reply(conn, 3, "2026-05-09T10:02:00Z", cached=600, new=400)
    conn.commit()
    tokens = home.week(conn, data, NOW)["tokens"]
    days = tokens["days"]
    assert tokens["total"] == 1500
    assert sum(d["cached"] + d["new"] for d in days) == tokens["total"]
    local = NOW.astimezone()
    start = local - timedelta(days=7)
    assert days[0]["date"] == start.date().isoformat() and days[0]["new"] == 500
    assert days[0]["since"] == f"{start:%H:%M}" and days[0]["label"] == f"{start:%a}"
    assert days[-1]["date"] == local.date().isoformat()
    assert all(d["since"] is None for d in days[1:])


def test_week_shows_without_any_scored_task(folders):
    source, data = folders
    conn = _connect(data)
    _reply(conn, 1, "2026-05-09T10:02:00Z")
    _limit_hit(conn, 1, "2026-05-09T10:00:00Z", 1778335200)
    conn.commit()
    conn.close()
    loaded = home.load(source, data, NOW)
    assert loaded["status"] == "no data"
    assert loaded["week"]["limits"]["hits"] == 1
    assert loaded["week"]["tokens"]["total"] == 1000


def test_a_broken_week_part_fails_alone(folders, monkeypatch):
    _, data = folders
    conn = _store(data)
    _reply(conn, 1, "2026-05-09T10:02:00Z")
    conn.commit()

    def broken(*_args, **_kwargs):
        raise RuntimeError("the limits table is locked")

    monkeypatch.setattr(home.limits, "summarize", broken)
    week = home.week(conn, data, NOW)
    assert week["limits"] is None and week["tokens"] is not None


def test_home_sums_up_this_weeks_holds_and_nudges(folders):
    source, data = folders
    _store(data).close()
    _mod_log(data, "s1", [
        {"t": "2026-05-09T09:00:00Z", "event": "hold", "missing": ["done"]},
        {"t": "2026-05-09T09:01:00Z", "event": "sent_edited", "verdict": "silent"},
        {"t": "2026-05-09T09:02:00Z", "event": "hold", "missing": ["done"]},
        {"t": "2026-05-09T09:03:00Z", "event": "sent_same"},
        {"t": "2026-04-01T09:00:00Z", "event": "hold", "missing": ["done"]},
        {"t": "2026-05-09T09:04:00Z", "event": "nudge", "nudge_id": "caveman-at-80", "skill": "caveman", "shown": True},
        {"t": "2026-05-09T09:05:00Z", "event": "nudge_accepted", "nudge_id": "caveman-at-80", "skill": "caveman", "shown": True},
        {"t": "2026-04-01T09:04:00Z", "event": "nudge", "nudge_id": "caveman-at-80", "skill": "caveman", "shown": True},
    ])
    week = home.load(source, data, NOW)["week"]
    # Only the last 7 days: the April hold and nudge are left out.
    assert week["holds"] == {"holds": 2, "edited": 1, "sent_unchanged": 1, "dismissed": 0}
    assert week["nudges"] == {"shown": 1, "accepted": 1}
    # No Claude Code replies in this made-up store: no token number, never an error.
    assert week["tokens"] is None


# ---------- Home's five cards (site map) ----------


def _ago(hours):
    """A time this week, as Claude Code writes it: the page reads the week up to the real now."""
    return (datetime.now(UTC) - timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")


def _home(source, data):
    return create_app(source, data).test_client().get("/").get_data(as_text=True)


def _card(html, name):
    """The markup of one Home card, from its opening tag to the next card (or the grid's end)."""
    start = html.index(f'data-card="{name}"')
    rest = html[start + 1 :]
    ends = [i for i in (rest.find("data-card="), rest.find("</div><!-- home-grid -->")) if i >= 0]
    return html[start : start + 1 + min(ends)]


def test_home_has_the_five_cards_and_where_they_lead(folders):
    source, data = folders
    conn = _store(data)
    _limit_hit(conn, 1, _ago(3), 1778335200)
    _reply(conn, 1, _ago(2))
    conn.commit()
    conn.close()
    _mod_log(data, "s1", [
        {"t": _ago(5), "event": "nudge", "nudge_id": "caveman-at-80", "skill": "caveman", "shown": True},
        {"t": _ago(4.9), "event": "nudge_accepted", "nudge_id": "caveman-at-80", "skill": "caveman", "shown": True},
    ])
    html = _home(source, data)
    for card, href in (("score", "/profile"), ("tokens", "/analytics?tab=tokens"),
                       ("point", "/plan#step-"), ("limits", "/analytics?tab=habits")):
        assert f'data-card="{card}" href="{href}' in html, card
    assert ">Plan and write a prompt<" in html
    assert 'href="/plan#step-constraints"' in html
    assert "No data yet" not in html


def test_home_cards_are_in_the_site_maps_order(folders):
    # Desktop reading order: the point | the score, usage limits | tokens, then Plan and write.
    source, data = folders
    _store(data).close()
    html = _home(source, data)
    places = [html.index(f'data-card="{c}"') for c in ("point", "score", "limits", "tokens", "plan")]
    assert places == sorted(places)


def test_home_cards_say_no_data_yet_on_a_fresh_install(client):
    html = client.get("/").get_data(as_text=True)
    assert html.count("No data yet") >= 4 and ">Plan and write a prompt<" in html
    for card in ("point", "score", "limits", "tokens"):
        assert "No data yet" in _card(html, card), card


def test_home_no_longer_lists_the_average_or_latest_tasks(folders):
    source, data = folders
    _store(data).close()
    html = _home(source, data)
    assert "Your latest tasks" not in html and "Average of" not in html
    assert "How much Claude has to guess" not in html


def test_the_score_card_shows_the_newest_task_and_the_point_it_missed(folders):
    source, data = folders
    _store(data).close()
    card = _card(_home(source, data), "score")
    assert re.search(rf"data-score>\s*{re.escape(str(S[6]))}\s*<", card)
    assert f"Clear, missed: {BY_POINT['constraints'].title}" in card


def test_the_point_card_says_how_often_it_was_missed(folders):
    source, data = folders
    _store(data).close()
    card = _card(_home(source, data), "point")
    assert RULES.labels["constraints"] in card and "Missed in 4 of 4 tasks" in card


def test_the_limits_card_counts_this_weeks_hits_and_nudges(folders):
    source, data = folders
    conn = _store(data)
    _limit_hit(conn, 1, _ago(27), 1778248800)
    _limit_hit(conn, 2, _ago(3), 1778335200)
    _reply(conn, 1, _ago(2))
    conn.commit()
    conn.close()
    _mod_log(data, "s1", [
        {"t": _ago(5), "event": "nudge", "nudge_id": "a", "skill": "caveman", "shown": True},
        {"t": _ago(4.9), "event": "nudge_accepted", "nudge_id": "a", "skill": "caveman", "shown": True},
        {"t": _ago(4.8), "event": "nudge", "nudge_id": "a", "skill": "caveman", "shown": True},
    ])
    card = _card(create_app(source, data).test_client().get("/").get_data(as_text=True), "limits")
    assert re.search(r">\s*2\s*<", card) and "limit hits" in card
    assert "Nudges helped 1 of 2 times" in card


def test_the_tokens_card_draws_the_week_without_hex_colours(folders):
    source, data = folders
    conn = _store(data)
    _reply(conn, 1, _ago(2), cached=750, new=250)
    _reply(conn, 2, _ago(26), cached=0, new=1000)
    conn.commit()
    conn.close()
    card = _card(_home(source, data), "tokens")
    assert ">2.0k<" in card
    assert card.count('class="spark-day"') == 8  # the part day, then seven whole days
    assert "38% cached" in card  # 750 of 2000
    assert "Last 7 days, each reply counted once" in card
    assert not _HEX.findall(card)


def test_the_tokens_card_names_when_its_part_day_starts(folders):
    source, data = folders
    conn = _store(data)
    # Halfway through the part day (window start to the next local midnight), so the test
    # holds at any time of day; "an hour after the start" crossed midnight after 23:00.
    start = datetime.now(UTC) - timedelta(hours=24 * 7)
    local = start.astimezone()
    midnight = (local + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    when = start + (midnight - local) / 2
    _reply(conn, 1, when.strftime("%Y-%m-%dT%H:%M:%SZ"), cached=0, new=300)
    conn.commit()
    conn.close()
    card = _card(_home(source, data), "tokens")
    first = re.search(r'class="spark-day" title="([^"]*)"', card).group(1)
    assert re.fullmatch(r"\w{3} from \d\d:\d\d: 0 cached, 300 new", first), first
    assert re.search(r"the last 7 days: \w{3} from \d\d:\d\d 300,", card)
    assert card.count(" from ") == 2  # the first bar's title and the read-out, no other bar


def test_home_long_numbers_and_names_stay_on_the_card(folders):
    # Edge case: an 80-character project name and a 12-digit token count.
    source, data = folders
    conn = _store(data)
    long_name = "a-very-long-made-up-project-folder-name-" + "x" * 40
    assert len(long_name) == 80
    conn.execute("INSERT INTO sessions (session_id, project_name) VALUES (?, ?)", ("s9", long_name))
    _reply(conn, 9, _ago(2), cached=123_456_789_000, new=12, session="s9")
    conn.commit()
    conn.close()
    html = _home(source, data)
    assert ">123B<" in _card(html, "tokens")
    assert long_name not in html  # Home names no project
    css = create_app(source, data).test_client().get("/static/headroom.css").get_data(as_text=True)
    home_css = css[css.index("/* ---------- Home"):]
    for selector in (".stat-value", ".stat-word"):
        rule = re.search(rf"\n{re.escape(selector)} \{{([^}}]*)\}}", home_css).group(1)
        assert "overflow-wrap: anywhere" in rule and "clamp(" in rule, selector


def _home_css():
    css = resources.files("headroom.web").joinpath("static/headroom.css").read_text()
    return css[css.index("/* ---------- Home"):css.index("/* ---------- Home's loading page")]


def test_on_a_phone_the_cards_stack_in_the_order_they_are_written(folders):
    # Tab order must match the screen: no named areas and no `order` move a card anywhere.
    home_css = _home_css()
    assert "grid-template-areas" not in home_css and not re.search(r"(?<![-\w])order\s*:", home_css)
    phone = home_css[home_css.index("@media (max-width: 639px)"):]
    assert ".home-grid { grid-template-columns: minmax(0, 1fr); }" in phone


def test_stat_numbers_use_the_spec_stat_tile_font():
    # Design system 04, Stat tile: Host Grotesk 500 40/44, -0.02em.
    rule = re.search(r"\n\.stat-value \{([^}]*)\}", _home_css()).group(1)
    assert "var(--font-display)" in rule and "40px)/44px" in rule and "var(--track-h2)" in rule
    assert "--font-mono" not in rule


def test_a_small_task_shows_no_score_number(folders):
    source, data = folders
    conn = _connect(data)
    _add(conn, 1, "2026-05-09T10:00:00Z", "task", ["goal"])
    conn.execute("UPDATE prompt_scores SET verdict = 'pass'")
    conn.commit()
    conn.close()
    card = _card(_home(source, data), "score")
    assert "data-score" not in card and "/ 10" not in card
    assert "Small task, too small to score on the seven points" in card


def test_a_change_that_rounds_to_nothing_is_not_marked_good(folders):
    # 1,001 tokens last week and 1,000 this week: -0.1% reads "same as last week", not Green.
    source, data = folders
    conn = _store(data)
    _reply(conn, 1, _ago(2), cached=600, new=400)
    _reply(conn, 2, _ago(24 * 8), cached=601, new=400)
    conn.commit()
    conn.close()
    card = _card(_home(source, data), "tokens")
    assert "Same as last week" in card
    assert "stat-note good" not in card


def test_home_uses_only_the_new_design(folders):
    # Nothing like the old design: no old classes, no old names.
    source, data = folders
    _store(data).close()
    html = _home(source, data)
    main = html[html.index("<main"):html.index("</main>")]
    for old in ('class="card', 'class="button', "meter", 'class="small-card', "tile", 'class="pill', 'class="lead'):
        assert old not in main, old
    home_css = _home_css()
    for alias in ("--accent", "--ground", "--muted)", "--card2", "--cool", "--new", "--line)", "--font-sans"):
        assert alias not in home_css, alias
    assert not _HEX.findall(home_css)


def test_short_numbers_read_at_a_glance():
    assert home.short(950) == "950"
    assert home.short(12_400) == "12.4k"
    assert home.short(20_282_217) == "20.3M"
    assert home.short(895_518_769) == "896M"
    assert home.short(1_200_000_000) == "1.2B"


def test_the_footer_lines_up_with_the_page(client):
    css = client.get("/static/headroom.css").get_data(as_text=True)
    rule = re.search(r"\.site-foot \{([^}]*)\}", css).group(1)
    # The footer is a .wrap: its side gutter comes from .wrap, so the rule sets no side padding.
    assert not re.search(r"padding:\s*\S+\s+0", rule)


def test_the_page_gutter_follows_the_grid(client):
    # Design system 03, Grid: 64 on desktop, 32 under 1024 (tablet), 16 on a phone (under 640).
    css = client.get("/static/headroom.css").get_data(as_text=True)
    assert re.search(r"\n\.wrap \{[^}]*padding-inline: var\(--space-8\)", css)
    assert re.search(r"@media \(max-width: 1023px\) \{\s*\.wrap \{ padding-inline: var\(--space-6\); \}", css)
    assert re.search(r"@media \(max-width: 639px\) \{\s*\.wrap \{ padding-inline: var\(--space-4\); \}", css)


def test_nav_links_show_a_hover_and_keep_the_current_underline(client):
    css = client.get("/static/headroom.css").get_data(as_text=True)
    hover = re.search(r'\n\.site-nav a:hover:not\(\[aria-current="page"\]\) \{([^}]*)\}', css)
    assert hover, "no nav hover rule"
    assert "color: var(--ink)" in hover.group(1) and "border-bottom-color: var(--stone)" in hover.group(1)
    current = re.search(r'\n\.site-nav a\[aria-current="page"\] \{([^}]*)\}', css).group(1)
    assert "border-bottom-color: var(--ink)" in current


def test_home_with_no_data_says_so(client):
    html = client.get("/").get_data(as_text=True)
    assert "No data yet" in html and "data-empty" in html
    assert "data-score" not in html
    assert client.get("/api/home").get_json()["status"] == "no data"


def test_home_fails_soft_when_its_data_breaks(client, monkeypatch):
    def broken(*_args, **_kwargs):
        raise RuntimeError("the store is locked")

    monkeypatch.setattr(home, "load", broken)
    page = client.get("/")
    assert page.status_code == 200
    assert b"No data yet" in page.data and b"Traceback" not in page.data
    assert client.get("/api/home").get_json()["status"] == "no data"


def test_profile_with_nothing_kept_says_no_data_yet(client):
    page = client.get("/profile")
    assert page.status_code == 200
    assert b"No data yet" in page.data and b"Traceback" not in page.data


# ---------- one stylesheet, nothing from the internet ----------

_TEMPLATES = resources.files("headroom.web").joinpath("templates")
_HEX = re.compile(r"#[0-9a-fA-F]{3,8}\b")
_FOREIGN = [
    re.compile(r"<(?:link|script|img)\b[^>]*(?:https?:)?//", re.IGNORECASE),
    re.compile(r"url\(\s*['\"]?(?:https?:)?//", re.IGNORECASE),
    re.compile(r"@import", re.IGNORECASE),
]


def _templates():
    found = [(t.name, t.read_text()) for t in _TEMPLATES.iterdir() if t.name.endswith(".html")]
    assert {"base.html", "home.html", "plan.html", "analytics.html", "profile.html"} <= {n for n, _ in found}
    return found


def test_no_hex_colour_in_the_page_templates():
    for name, text in _templates():
        assert not _HEX.findall(text), name


def test_no_hex_colour_in_the_rendered_pages(folders):
    source, data = folders
    _store(data).close()
    c = create_app(source, data).test_client()
    for path in PAGE_PATHS:
        assert not _HEX.findall(c.get(path).get_data(as_text=True)), path


def test_nothing_is_loaded_from_another_host(client):
    sources = _templates()
    sources.append(("headroom.css", client.get("/static/headroom.css").get_data(as_text=True)))
    sources += [(p, client.get(p).get_data(as_text=True)) for p in PAGE_PATHS]
    for name, text in sources:
        for pattern in _FOREIGN:
            assert not pattern.search(text), (name, pattern.pattern)


DESIGN_TOKENS = ("--ink: #161616", "--paper: #F3F4F1", "--stone: #D8D8D2", "--graphite: #6B6B66",
                 "--blue: #2B4C8C", "--green: #1F6B5C", "--raised: #FBFBF9", "--sunken: #E9EAE5",
                 "--blue-deep: #213B6E", "--blue-wash: #E3E8F1", "--green-wash: #DFEAE6",
                 "--panel: #222221", "--line-dark: #333331", "--muted-on-dark: #A8A8A2",
                 "--room: #1F6B5C", "--tight: #8A5A00", "--tight-fill: #C98A1B", "--tight-wash: #F3E8D0",
                 "--clip: #A63D2B", "--clip-wash: #F3E0DA", "--data-1: #2B4C8C", "--data-2: #C98A1B",
                 "--data-3: #1F6B5C", "--data-4: #6E9AD0", "--data-5: #A63D2B", "--data-6: #A891C9")


def test_the_stylesheet_holds_the_design_system(client):
    css = client.get("/static/headroom.css").get_data(as_text=True)
    for token in DESIGN_TOKENS:
        assert token in css, token
    for name in ("--text-display: 500 72px/76px", "--text-label: 600 12px/16px", "--space-9: 96px",
                 "--radius-card: 12px", "--shadow-overlay: 0 12px 32px rgba(22, 22, 22, 0.12)"):
        assert name in css, name


def test_fonts_are_served_from_this_app(client):
    css = client.get("/static/headroom.css").get_data(as_text=True)
    sources = re.findall(r"@font-face\s*{[^}]*src:\s*url\(([^)]+)\)", css)
    assert len(sources) == 8, sources  # Host Grotesk 400/500, Inter 400-700, Geist Mono 400/500
    for src in sources:
        path = src.strip("'\"")
        assert path.startswith("/static/fonts/") or path.startswith("fonts/"), path
        assert client.get("/static/fonts/" + path.rsplit("/", 1)[-1]).status_code == 200


COMPONENT_DIR = resources.files("headroom.web").joinpath("components")
OLD_NAMES = ("--ground", "--accent", "--muted", "--focus", "--line-on-dark", "--track-on-dark",
             "--font-sans", "--cool", "--cool2", "--new", "--line", "--card2")


def test_no_old_token_name_is_left(client):
    # The shell's aliases are gone; every rule and card script uses the new names.
    sources = [client.get("/static/headroom.css").get_data(as_text=True)]
    sources += [p.read_text() for p in COMPONENT_DIR.iterdir() if p.name.endswith(".js")]
    sources += [t for _, t in _templates()]
    for text in sources:
        for name in OLD_NAMES:
            assert not re.search(rf"{re.escape(name)}\b(?!-)", text), name


# The old design's own classes. A rule for one stays only while a template or card script still
# gives that class (the Advisor page uses a few shared ones, such as .lead and .card).
OLD_CLASSES = ("tile", "tiles", "small-card", "tabs", "pill", "meter", "card", "button", "outline",
               "prompt-box", "actions", "hero", "lead", "big-number", "box", "rows", "grid-2", "mono")


def _markup_classes():
    texts = [t for _, t in _templates()] + [p.read_text() for p in COMPONENT_DIR.iterdir() if p.name.endswith(".js")]
    given = r"""class(?:Name)?\s*=\s*["'`]([^"'`]*)["'`]|\bel\(\s*"\w+"\s*,\s*"([^"]*)\""""
    return {c for text in texts for groups in re.findall(given, text) for g in groups for c in g.split()}


def test_the_old_designs_unused_classes_are_gone(client):
    css = re.sub(r"/\*.*?\*/", "", client.get("/static/headroom.css").get_data(as_text=True), flags=re.S)
    used = _markup_classes()
    assert {"tile", "card", "lead"} <= used  # Analytics' tiles, the Advisor's cards and lead
    for name in OLD_CLASSES:
        if name not in used:
            assert not re.search(rf"(?<![\w-])\.{re.escape(name)}(?![\w-])", css), name
    assert "a.tile" not in css and ".tile .big" not in css  # the tiles are buttons in #tiles now


def test_the_github_link_reads_as_one_blue_link(client):
    foot = client.get("/plan").get_data(as_text=True).split("<footer", 1)[1]
    for user in ("SamSto4", "YoshiBrownies"):
        link = re.search(rf'<a [^>]*aria-label="([^"]*)"[^>]*>([^<]*{user})</a>', foot)
        assert link, user  # plain text, no inner span in another colour
        assert link.group(1).startswith(link.group(2))  # the label starts with the visible words
    css = client.get("/static/headroom.css").get_data(as_text=True)
    rule = re.search(r"\n\.maker-link \{([^}]*)\}", css).group(1)
    assert "flex" not in rule and "gap" not in rule
    assert "min-height: 44px" in rule and "color: var(--blue)" in rule
    assert ".maker-site" not in css


def test_no_rule_puts_ink_text_on_the_blue_fill(client):
    # Ink on Blue is about 2.2:1, so text on a Blue fill is Paper.
    css = re.sub(r"/\*.*?\*/", "", client.get("/static/headroom.css").get_data(as_text=True), flags=re.S)
    rules = {}
    for selectors, body in re.findall(r"([^{}]+){([^{}]*)}", css):
        for selector in selectors.split(","):
            rules[selector.strip()] = rules.get(selector.strip(), "") + ";" + body
    for selector, body in rules.items():
        if re.search(r"background(?:-color)?:\s*var\(--blue\)", body):
            assert not re.search(r"(?<![-\w])color:\s*var\(--ink\)", body), selector


# ---------- `headroom` opens it ----------


def test_headroom_alone_opens_the_platform(monkeypatch, capsys):
    monkeypatch.setattr(server, "open_platform", lambda: "http://127.0.0.1:5555/")
    assert cli.main([]) == 0
    assert "http://127.0.0.1:5555/" in capsys.readouterr().out


def test_headroom_alone_says_so_when_the_app_cannot_start(monkeypatch, capsys):
    monkeypatch.setattr(server, "open_platform", lambda: None)
    assert cli.main([]) == 1
    assert "headroom serve" in capsys.readouterr().err


def test_open_platform_reuses_the_running_app(tmp_path, monkeypatch):
    opened, started = [], []
    monkeypatch.setattr(server, "running_url", lambda data=None: "http://127.0.0.1:5555/")
    monkeypatch.setattr(server.platform, "open_url", opened.append)
    monkeypatch.setattr(server.platform, "start_background", lambda argv, log: started.append(argv))
    assert server.open_platform(tmp_path) == "http://127.0.0.1:5555/"
    assert opened == ["http://127.0.0.1:5555/"] and started == []


def test_open_platform_starts_the_app_in_the_background_and_waits_for_it(tmp_path, monkeypatch):
    answers = iter([None, None, "http://127.0.0.1:5556/"])
    opened, started = [], []
    monkeypatch.setattr(server, "running_url", lambda data=None: next(answers))
    monkeypatch.setattr(server.platform, "open_url", opened.append)
    monkeypatch.setattr(server.platform, "start_background", lambda argv, log: started.append((argv, log)) or True)
    assert server.open_platform(tmp_path) == "http://127.0.0.1:5556/"
    (argv, log), = started
    assert argv[1:] == ["-m", "headroom", "serve", "--no-browser", "--idle-minutes", str(server.IDLE_MINUTES)]
    assert log == tmp_path / "app.log"
    assert opened == ["http://127.0.0.1:5556/"]


def test_open_platform_gives_up_when_the_app_does_not_start(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "running_url", lambda data=None: None)
    monkeypatch.setattr(server.platform, "start_background", lambda argv, log: False)
    assert server.open_platform(tmp_path, open_browser=False) is None


def test_running_url_finds_only_a_live_headroom_app(folders):
    source, data = folders
    data.mkdir()
    assert server.running_url(data) is None  # no app.json
    httpd = make_server("127.0.0.1", 0, create_app(source, data))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        (data / server.APP_FILE).write_text(json.dumps({"port": httpd.server_port}))
        assert server.running_url(data) == f"http://127.0.0.1:{httpd.server_port}/"
    finally:
        httpd.shutdown()
        httpd.server_close()
    assert server.running_url(data) is None  # the app is gone
    (data / server.APP_FILE).write_text("not json")
    assert server.running_url(data) is None


def test_the_apps_server_starts_without_asking_dns(tmp_path, monkeypatch):
    """`HTTPServer` would look up a name for 127.0.0.1 (`socket.getfqdn`); where reverse DNS is
    slow that holds the app for seconds. The app's server never asks, and still answers."""
    import socket
    import threading

    def no_dns(*args):
        raise AssertionError("the app's server asked DNS for a name")

    monkeypatch.setattr(socket, "getfqdn", no_dns)
    source, data = tmp_path / "source", tmp_path / "data"
    source.mkdir()
    data.mkdir()
    httpd = server.make_local_server(0, create_app(source, data))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{httpd.server_port}/api/health"
        with server._LOCAL.open(url, timeout=5) as answer:  # noqa: S310 (local)
            assert json.loads(answer.read())["app"] == "headroom"
        assert httpd.multithread  # one thread per request, as werkzeug's threaded server
    finally:
        httpd.shutdown()
        httpd.server_close()


class _FakeServer:
    """Stands for werkzeug's server: serving returns at once, after the test looks at app.json."""

    def __init__(self, data, seen):
        self.server_port, self._data, self._seen = 4321, data, seen

    def serve_forever(self):
        record = self._data / server.APP_FILE
        self._seen.append(json.loads(record.read_text()) if record.exists() else None)

    def server_close(self):
        pass

    def shutdown(self):
        pass


def test_headroom_analytics_opens_the_app_at_the_component(tmp_path, monkeypatch, capsys):
    data, seen, opened = tmp_path / "data", [], []
    monkeypatch.setattr(server, "make_local_server", lambda port, app: _FakeServer(data, seen))
    monkeypatch.setattr(server.platform, "open_url", opened.append)
    monkeypatch.setattr(server, "running_url", lambda data=None: None)
    server.serve(start="token-roadmap", data=data)
    assert opened == ["http://127.0.0.1:4321/analytics#token-roadmap"]
    assert seen[0]["port"] == 4321  # app.json named the app while it ran
    assert not (data / server.APP_FILE).exists()  # and is gone once it stopped
    assert "http://127.0.0.1:4321/analytics#token-roadmap" in capsys.readouterr().out


def test_a_second_app_leaves_the_running_apps_record_alone(tmp_path, monkeypatch):
    data, seen = tmp_path / "data", []
    data.mkdir()
    (data / server.APP_FILE).write_text(json.dumps({"port": 5555, "pid": 1}))
    monkeypatch.setattr(server, "make_local_server", lambda port, app: _FakeServer(data, seen))
    monkeypatch.setattr(server, "running_url", lambda data=None: "http://127.0.0.1:5555/")
    server.serve(open_browser=False, data=data)
    assert json.loads((data / server.APP_FILE).read_text())["port"] == 5555


def test_cli_analytics_serves_at_the_component(monkeypatch):
    calls = []
    monkeypatch.setattr(server, "serve", lambda **kw: calls.append(kw))
    assert cli.main(["analytics", "nudges-helped"]) == 0
    assert calls == [{"start": "nudges-helped"}]


# ---------- Home's loading page ----------
# Home reads new chats before it can draw its numbers. The page streams: the loader (Uiverse's
# speeding figure by anand_4957) reaches the browser first, then the numbers, then a rule that
# hides the loader. A load that fails still hides it.

_LOADER = 'class="page-loader"'
_LOADER_HIDDEN = "<style>.page-loader{display:none}</style>"


def test_home_sends_the_loader_before_it_reads_new_chats(client, monkeypatch):
    loaded = []
    real = home.load

    def watched(*args, **kwargs):
        loaded.append(True)
        return real(*args, **kwargs)

    monkeypatch.setattr(home, "load", watched)
    sent = ""
    answer = client.get("/", buffered=False)
    chunks = answer.iter_encoded()
    for chunk in chunks:
        sent += chunk.decode()
        if _LOADER in sent:
            break
    assert _LOADER in sent and not loaded  # the loader is on screen while the chats are read
    sent += "".join(chunk.decode() for chunk in chunks)
    answer.close()
    assert loaded == [True]
    assert sent.index(_LOADER) < sent.index(_LOADER_HIDDEN)


def test_home_hides_the_loader_once_its_numbers_are_in(folders):
    source, data = folders
    _store(data).close()
    html = create_app(source, data).test_client().get("/").get_data(as_text=True)
    assert html.index(_LOADER) < html.index(_LOADER_HIDDEN) < html.index('data-card="score"')


def test_a_failed_load_still_hides_the_loader(client, monkeypatch):
    def broken(*_args, **_kwargs):
        raise RuntimeError("the store is locked")

    monkeypatch.setattr(home, "load", broken)
    html = client.get("/").get_data(as_text=True)
    assert _LOADER_HIDDEN in html and "No data yet" in html


def test_the_loader_says_what_it_waits_for(client):
    html = client.get("/").get_data(as_text=True)
    loader = html[html.index(_LOADER) - 40 : html.index(_LOADER_HIDDEN)]
    assert 'role="status"' in loader and "Reading new chats" in loader
    assert 'class="longfazers"' in loader and 'class="face"' in loader  # the pasted figure


@pytest.mark.parametrize("path", [p for p in PAGE_PATHS if p != "/"])
def test_only_home_has_the_loader(client, path):
    assert _LOADER not in client.get(path).get_data(as_text=True)


def test_the_loader_waits_before_showing_and_stays_still_for_reduced_motion(client):
    css = client.get("/static/headroom.css").get_data(as_text=True)
    rules = css[css.index(".page-loader") :]
    assert "animation-delay" in rules or "page-loader-in" in rules  # a fast Home never flashes it
    assert "prefers-reduced-motion" in rules


# ---------- the Headroom logo: the lockup in the nav, the app icon in the tab ----------

def test_the_nav_shows_the_headroom_logo_drawn_in_the_design_tokens(client):
    head = client.get("/").get_data(as_text=True).split('<header', 1)[1].split("</header>", 1)[0]
    brand = head.split('class="brand"', 1)[1].split("</a>", 1)[0]
    assert '<svg class="logo"' in brand and "<title id=\"logo-title\">Headroom</title>" in brand
    assert 'class="logo-bar"' in brand and 'class="logo-ink"' in brand
    assert "metadata" not in brand and "c2pa" not in brand
    css = client.get("/static/headroom.css").get_data(as_text=True)
    assert re.search(r"\.logo-bar \{[^}]*fill: var\(--blue\)", css)
    assert re.search(r"\.logo-ink \{[^}]*fill: currentColor", css)
    assert ".mark {" not in css


def test_every_page_has_the_app_icon_in_the_tab(client):
    for path in PAGE_PATHS:
        assert '<link rel="icon" type="image/svg+xml" href="/static/favicon.svg">' in client.get(path).get_data(as_text=True), path
    icon = client.get("/static/favicon.svg")
    assert icon.status_code == 200 and icon.mimetype == "image/svg+xml"
    body = icon.get_data(as_text=True)
    assert body.startswith("<svg") and "<script" not in body and "http://www.w3.org/2000/svg" in body
