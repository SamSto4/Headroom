"""The Analytics page (step 5): every registered component has a card and answers for each
timeframe; the picker sets every card's period; sockets say "not built"; Holds and Limit hits are
real cards over the mod's log and the store (made-up data; counts only)."""

import dataclasses
import json
import re
from datetime import UTC, datetime, timedelta
from importlib import resources

import pytest
from test_holds import write

from headroom import store
from headroom.analytics import components, period
from headroom.web import app as web_app
from headroom.web.app import DEFAULT_PERIOD, PERIODS, create_app

SOCKETS = ("tool-output-bloat", "retry-by-point", "model-fit")
BUILT = (
    "token-roadmap", "nudges-helped", "holds", "limit-hits", "model-usage", "session-length",
    "startup-weight", "context-tax", "tokens-by-score", "moments",
)
CARDS = resources.files("headroom.web").joinpath("components")


@pytest.fixture
def folders(tmp_path, monkeypatch):
    source, data = tmp_path / "projects", tmp_path / "data"
    source.mkdir()
    data.mkdir()
    monkeypatch.setenv("HEADROOM_DATA", str(data))  # the components read the user's data folder
    return source, data


# A fixed clock. "Today" starts at local midnight, so the "today" rows below sit at the clock's own
# moment: today in every time zone the tests may run in (test_today.py fixes the zone).
NOW = datetime(2026, 12, 7, 14, 0, tzinfo=UTC)


@pytest.fixture
def client(folders, monkeypatch):
    monkeypatch.setattr(period, "now", lambda: NOW)
    return create_app(*folders).test_client()


def _t(days_ago: float) -> str:
    return (NOW - timedelta(days=days_ago)).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def test_the_registry_is_the_built_cards_then_every_socket_of_table_3_3():
    assert tuple(c.id for c in components.COMPONENTS) == BUILT + SOCKETS
    assert len({c.id for c in components.COMPONENTS}) == len(components.COMPONENTS)


@pytest.mark.parametrize("component", components.COMPONENTS, ids=lambda c: c.id)
def test_every_registered_component_has_a_card_that_registers_itself(component):
    script = CARDS.joinpath(f"{component.id}.js").read_text(encoding="utf-8")
    assert f'window.Headroom.components["{component.id}"]' in script
    assert web_app.component_script(component.id) == script.encode()
    assert component.title and component.summary


@pytest.mark.parametrize("component", components.COMPONENTS, ids=lambda c: c.id)
@pytest.mark.parametrize("period", PERIODS)
def test_every_component_answers_for_every_timeframe(client, component, period):
    answer = client.get(f"/api/analytics/{component.id}?period={period}")
    assert answer.status_code == 200
    body = answer.get_json()
    days, label = PERIODS[period]
    assert body["timeframe"] == {"key": period, "days": days, "label": label}
    assert body.get("status") != "no data", body  # each one builds with nothing kept, never fails


@pytest.mark.parametrize("socket", SOCKETS)
def test_sockets_say_not_built_with_their_period(client, socket):
    body = client.get(f"/api/analytics/{socket}?period=30d").get_json()
    assert body["status"] == "not built" and body["headline"] is None and body["message"]
    assert body["id"] == socket and body["days"] == 30


def test_no_period_is_the_default_and_an_unknown_one_is_404(client):
    assert client.get("/api/analytics/holds").get_json()["timeframe"]["key"] == DEFAULT_PERIOD
    assert client.get("/api/analytics/holds?period=90d").status_code == 404
    assert client.get("/api/analytics/holds?period=../x").status_code == 404


def test_the_periods_route_lists_the_picker(client):
    body = client.get("/api/analytics/periods").get_json()
    assert body["default"] == DEFAULT_PERIOD
    assert [p["key"] for p in body["periods"]] == ["today", "7d", "30d", "all"]


def test_the_page_has_the_picker_and_the_cards_fetch_its_period(client):
    page = client.get("/analytics").data.decode()
    assert re.findall(r'<button type="button" data-period="([^"]+)"', page) == list(PERIODS)
    assert 'data-period="7d" aria-pressed="true"' in page
    assert page.count('aria-pressed="true"') == 1  # the tiles' own are drawn by the script
    assert "?period=${encodeURIComponent(period())}" in page
    assert "notBuilt(el, d)" in page


def test_the_picker_changes_the_roadmap_s_days(client):
    from datetime import date

    def span(period):
        p = client.get(f"/api/analytics/token-roadmap?period={period}").get_json()["period"]
        return (date.fromisoformat(p["end"]) - date.fromisoformat(p["start"])).days + 1

    assert {p: span(p) for p in PERIODS} == {"today": 1, "7d": 7, "30d": 30, "all": 1}  # nothing kept: all is today


def test_holds_count_only_the_timeframe(client, folders):
    _, data = folders
    write(
        data / "mod-log",
        "chat-a",
        [
            {"t": _t(0), "session": "a", "event": "hold", "kind": "task", "score10": 1.4, "missing": ["where"]},
            {"t": _t(0), "session": "a", "event": "sent_edited", "kind": "task", "score10": 5.7},
            {"t": _t(3), "session": "a", "event": "hold", "kind": "task", "score10": 2.9, "missing": ["done"]},
            {"t": _t(20), "session": "a", "event": "hold", "kind": "task", "score10": 2.9, "missing": ["done"]},
        ],
    )
    holds = {p: client.get(f"/api/analytics/holds?period={p}").get_json()["holds"] for p in PERIODS}
    assert holds == {"today": 1, "7d": 2, "30d": 3, "all": 3}


def test_limit_hits_count_only_the_timeframe(client, folders):
    _, data = folders
    conn = store.connect(data / store.DB_NAME)
    for uuid, days_ago, limit in (("a", 0, "five_hour"), ("b", 2, "seven_day"), ("c", 40, "five_hour")):
        conn.execute("INSERT INTO limit_hits VALUES (?,?,?,?,?)", (uuid, "s", _t(days_ago), limit, None))
    conn.commit()
    conn.close()
    hits = {p: client.get(f"/api/analytics/limit-hits?period={p}").get_json()["hits"] for p in PERIODS}
    assert hits == {"today": 1, "7d": 2, "30d": 2, "all": 3}


def test_limit_hits_with_no_store_is_zero_not_an_error(client):
    body = client.get("/api/analytics/limit-hits").get_json()
    assert body["hits"] == 0 and body["by_limit"] == {}


def test_no_card_answers_prompt_text(client, folders):
    source, _ = folders
    (source / "p").mkdir()
    (source / "p" / "c.jsonl").write_text(
        json.dumps({"type": "user", "uuid": "u1", "sessionId": "c", "timestamp": _t(0.1),
                    "message": {"role": "user", "content": "a secret made-up prompt"}}) + "\n"
    )
    for c in components.COMPONENTS:
        assert "secret made-up" not in client.get(f"/api/analytics/{c.id}?period=all").get_data(as_text=True)
    assert "secret made-up" not in client.get("/api/analytics/filters?period=all").get_data(as_text=True)


# ---------- tabs (new platform UI) ----------


def test_every_built_component_has_one_tab():
    built = [c for c in components.COMPONENTS if c.built]
    assert {c.tab for c in built} == {"tokens", "prompts", "habits"}
    assert all(c.tab == "" for c in components.COMPONENTS if not c.built)
    assert [key for key, _ in components.TABS] == ["overview", "tokens", "prompts", "habits"]


def test_each_tab_lists_its_components_in_the_spec_s_order():
    assert components.tab_ids("tokens") == ("token-roadmap", "model-usage", "startup-weight", "context-tax")
    assert components.tab_ids("prompts") == ("tokens-by-score", "holds", "moments")
    assert components.tab_ids("habits") == ("nudges-helped", "limit-hits", "session-length")
    assert components.tab_ids("overview") == components.OVERVIEW_IDS
    assert [c["tab"] for c in components.listing() if c["id"] == "holds"] == ["prompts"]


def test_overview_by_tab_lists_that_tab_in_order(client):
    ids = [t["id"] for t in client.get("/api/analytics/overview?period=7d&tab=habits").get_json()["tiles"]]
    assert ids == ["nudges-helped", "limit-hits", "session-length"]
    ids = [t["id"] for t in client.get("/api/analytics/overview?period=7d").get_json()["tiles"]]
    assert ids == list(components.OVERVIEW_IDS)


def test_an_unknown_tab_is_404(client):
    assert client.get("/api/analytics/overview?tab=nope").status_code == 404


def test_overview_by_tab_survives_a_failing_component(client, monkeypatch):
    def boom(*_args, **_kwargs):
        raise RuntimeError("made-up failure")

    swapped = tuple(dataclasses.replace(c, data=boom) if c.id == "model-usage" else c for c in components.COMPONENTS)
    monkeypatch.setattr(components, "COMPONENTS", swapped)
    tiles = {t["id"]: t for t in client.get("/api/analytics/overview?period=7d&tab=tokens").get_json()["tiles"]}
    assert list(tiles) == ["token-roadmap", "model-usage", "startup-weight", "context-tax"]
    assert (tiles["model-usage"]["value"], tiles["model-usage"]["note"]) == ("–", "Could not be read")
    assert all(t["value"] and t["note"] != "Could not be read" for i, t in tiles.items() if i != "model-usage")


# ---------- the page layout (new platform UI) ----------


def test_the_page_has_the_range_switch_tabs_tiles_big_and_small_areas(client):
    html = client.get("/analytics").get_data(as_text=True)
    for hook in ('id="range"', 'id="tabs"', 'id="tiles"', 'id="big"', 'id="small"'):
        assert hook in html
    for key, label in components.TABS:
        assert f'href="?tab={key}"' in html and f">{label}<" in html
    # Day, Week, Month and All time.
    assert re.findall(r'data-period="[^"]+"[^>]*>([^<]+)</button>', html) == ["Day", "Week", "Month", "All time"]


def test_the_range_is_a_pill_that_opens_the_ranges(client):
    html = client.get("/analytics").get_data(as_text=True)
    assert re.search(r'<button type="button" id="range-pill"[^>]*aria-expanded="false"[^>]*aria-controls="range"', html)
    assert re.search(r'<div id="range"[^>]*role="group"[^>]*hidden', html)
    assert '"Escape"' in html  # Escape closes the pill's list and the filter
    css = client.get("/static/headroom.css").get_data(as_text=True)
    for pop in (".range.an-pop", ".an-filter-pop"):  # a closed popover stays closed: no display that beats [hidden]
        assert "display" not in re.search(re.escape(pop) + r" {([^}]*)}", css).group(1), pop


def test_the_filter_is_a_button_with_a_popover_and_a_removable_chip(client):
    html = client.get("/analytics").get_data(as_text=True)
    assert re.search(r'<button type="button" id="filter-button"[^>]*aria-expanded="false"[^>]*aria-controls="filter-pop"', html)
    assert re.search(r'<div id="filter-pop"[^>]*hidden', html)
    assert 'id="filter-search"' in html and 'type="search"' in html and 'id="filter-list"' in html
    assert re.search(r'data-kind="project"[^>]*>Project<', html) and re.search(r'data-kind="model"[^>]*>Model<', html)
    assert 'id="filter-chips"' in html and "Remove the filter" in html
    assert "/api/analytics/filters?period=" in html
    assert "&${encodeURIComponent(f.kind)}=${encodeURIComponent(f.value)}" in html  # the cards' data param
    assert "not filtered" in html  # a card that could not narrow says so


def test_tiles_and_tabs_are_real_controls(client):
    html = client.get("/analytics").get_data(as_text=True)  # tiles are drawn by the inline script
    assert '<button type="button" class="tile"' in html and '<a class="tile' not in html
    assert html.count('<button type="button" data-period=') == 4


def test_analytics_tabs_render_with_no_store(client):
    for key, _ in components.TABS:
        assert client.get(f"/analytics?tab={key}").status_code == 200


def test_the_current_tab_is_marked(client):
    def current(path):
        nav = client.get(path).get_data(as_text=True).split('id="tabs"', 1)[1].split("</nav>", 1)[0]
        return re.findall(r'href="\?tab=(\w+)"[^>]*aria-current="page"', nav)

    assert current("/analytics") == ["overview"]
    assert current("/analytics?tab=habits") == ["habits"]
    assert current("/analytics?tab=nope") == ["overview"]


def test_the_page_knows_each_tab_s_components_and_hides_the_unbuilt(client):
    html = client.get("/analytics").get_data(as_text=True)
    found = json.loads(re.search(r'<script type="application/json" id="analytics-tabs"[^>]*>(.*?)</script>', html, re.S).group(1))
    assert found["tabs"] == {key: list(components.tab_ids(key)) for key, _ in components.TABS}
    assert set(found["components"]) == set(components.BUILT_ORDER)
    assert found["components"]["limit-hits"]["tab"] == "habits"
    for socket in SOCKETS:
        assert socket not in html
    assert "Coming soon" not in html and "soon" not in html


def test_the_page_has_no_explainer_paragraph_or_hero(client):
    html = client.get("/analytics").get_data(as_text=True)
    main = html.split("<main", 1)[1].split("</main>", 1)[0]
    assert 'class="lead"' not in main and 'class="page-head"' not in main
    assert '<h1 id="title">Analytics</h1>' in main


# ---------- card scripts: metrics and cards ----------

COMPONENT_DIR = CARDS
# The metrics each card adds to the chart's toggle row: a count over time. Tokens are exactly these four.
# Cards without one only add cards below the chart (their number is no count over time).
METRICS = {
    "token-roadmap": ["Tokens", "Cached", "New", "Sub-agents"],
    "holds": ["Holds"],
    "moments": ["Moments"],
    "nudges-helped": ["Nudges shown"],
    "limit-hits": ["Limit hits"],
    "session-length": ["Typical chat"],
}
CARD_ONLY = {"model-usage", "startup-weight", "context-tax", "tokens-by-score"}
# The cards under the chart: a heading, and its small text tabs ("views") on the right.
CARDS_BELOW = {
    "token-roadmap": {"By project": ["Tokens", "Cached", "New"],
                      "Regular agents and sub-agents": ["Tokens", "Cached", "New"],
                      "Cached against new": ["Tokens"]},
    "model-usage": {"By model": ["Tokens", "Replies", "Sub-agent share"]},
    "startup-weight": {"Startup weight": ["By project", "Started or continued", "Share of tokens"]},
    "context-tax": {"Context tax": ["By project", "Carried", "Share of tokens"]},
    "tokens-by-score": {"Tokens per task by score": ["Median tokens", "Tasks", "Redo share", "Follow-ups"]},
    "holds": {"Holds": ["What you did next", "Points missing", "After editing"]},
    "moments": {"Moments": ["Held prompts", "Full chats", "Saving"]},
    "nudges-helped": {"Nudges": ["Take-up", "Verdict", "Tokens"]},
    "limit-hits": {"Limit hits": ["By limit", "Latest"]},
    "session-length": {"Chat length": ["Tokens", "Chats", "Long chats"]},
}
OLD_NAMES = re.compile(
    r"var\(--(?:accent|ground|muted|focus|card2|cool2|cool|new|line|line-on-dark|track-on-dark|font-sans)(?![\w-])"
)


def _js(cid):
    return COMPONENT_DIR.joinpath(f"{cid}.js").read_text(encoding="utf-8")


def test_every_built_component_has_its_cards_and_a_metric_or_is_card_only():
    assert set(CARDS_BELOW) == set(components.BUILT_ORDER)
    assert set(METRICS) | CARD_ONLY == set(components.BUILT_ORDER) and not set(METRICS) & CARD_ONLY


@pytest.mark.parametrize("cid", sorted(CARDS_BELOW))
def test_each_card_offers_its_cards_and_metrics(cid):
    js = _js(cid)
    below = js.split("cards: [", 1)[1]
    headings = re.findall(r'heading:\s*"([^"]+)"', below)
    assert headings == list(CARDS_BELOW[cid])
    for part, heading in zip(re.split(r'heading:\s*"[^"]+"', below)[1:], headings, strict=True):
        assert re.findall(r'view:\s*"([^"]+)"', part) == CARDS_BELOW[cid][heading], heading
    if cid in CARD_ONLY:
        assert "metrics(" not in js
    else:
        metrics = js.split("metrics(", 1)[1].split("cards: [", 1)[0]
        assert re.findall(r'label:\s*"([^"]+)"', metrics) == METRICS[cid]
        assert "series" in metrics and "change" in metrics


def test_the_list_cards_draw_a_soft_bar_behind_each_label():
    for cid, heading in (("token-roadmap", "By project"), ("token-roadmap", "Regular agents and sub-agents"),
                         ("model-usage", "By model")):
        part = _js(cid).split(f'heading: "{heading}"', 1)[1].split("heading:", 1)[0]
        assert "H.list(" in part, (cid, heading)


# ---------- the chart (Vercel/Plausible-style) ----------


def _chart(page):
    return page.split("  chart(el, metrics, enter = \"none\") {", 1)[1].split("\n  },\n", 1)[0]


def test_the_page_has_one_shared_smooth_chart(client):
    page = client.get("/analytics").get_data(as_text=True)
    chart = _chart(page)
    for hook in ('role="group"', 'tabindex="0"', "aria-label", "ArrowLeft", "ArrowRight", "Home", "End",
                 "pointermove", "focus", "blur", "H.watchers.push", "an-line-tip", 'role="status"',
                 "monotone", "linearGradient", "an-dates", "an-end"):
        assert hook in chart, hook
    assert "an-grid" not in chart and "text-anchor" not in chart  # no gridlines, no axis labels
    assert 'role="img"' not in chart  # it can be explored, so it is a group, not a picture
    # The pointer leaving always puts the guide back, even after a click focused the chart.
    assert 'svg.addEventListener("pointerleave", rest)' in chart and "activeElement" not in chart


def test_dates_and_numbers_are_british(client):
    page = client.get("/analytics").get_data(as_text=True)
    scripts = [page] + [client.get(f"/components/{c.id}.js").get_data(as_text=True) for c in components.COMPONENTS]
    calls = [m for text in scripts for m in re.findall(r"toLocale\w*\(([^)]*)\)", text)]
    assert calls and all(c.startswith('"en-GB"') for c in calls), calls


def test_a_deep_link_is_used_once_and_a_line_over_a_year_says_so(client):
    page = client.get("/analytics").get_data(as_text=True)
    # Later range or filter changes don't turn the linked metric back on or scroll to its card.
    assert "if (location.hash && asked)" not in page and "linked" in page
    assert "Last 365 days" in page and ".capped" in page


def test_popovers_close_when_focus_leaves_them_and_the_search_is_44px(client):
    page = client.get("/analytics").get_data(as_text=True)
    assert '"focusout"' in page and "relatedTarget" in page
    css = client.get("/static/headroom.css").get_data(as_text=True)
    assert re.search(r"#filter-search {[^}]*height: 44px", css)
    assert "line(el, series" not in page and "columns(el" not in page  # the earlier charts are gone


def test_the_toggles_keep_one_series_on_and_show_a_tinted_change(client):
    page = client.get("/analytics").get_data(as_text=True)
    assert '<button type="button" class="tile"' in page
    assert "if (on.size === 1 && on.has(key)) return;" in page  # at least one stays on
    assert "an-badge" in page and '"up"' in page and '"down"' in page


def test_the_chart_is_drawn_in_the_design_system_s_tokens(client):
    css = client.get("/static/headroom.css").get_data(as_text=True)
    analytics = css.split("/* ---------- Analytics", 1)[1].split("/* ---------- Profile", 1)[0]

    def rule(sel):
        return re.search(re.escape(sel) + r" {([^}]*)}", analytics).group(1)

    assert "stroke: var(--blue)" in rule(".an-chart .an-s0")
    assert "stop-color: var(--blue)" in rule(".an-chart .an-fade-top")
    assert "stroke: var(--graphite)" in rule(".an-chart .an-s1")
    assert "stroke-dasharray" in rule(".an-chart .an-s2") and "stroke: var(--stone)" in rule(".an-chart .an-s3")
    assert "background: var(--sunken)" in rule(".an-end")
    for want in ("background: var(--raised)", "box-shadow: var(--shadow-overlay)", "border-radius: var(--radius-control)"):
        assert want in rule(".an-line-tip"), want
    assert "background: var(--green-wash)" in rule(".an-badge.up") and "color: var(--green)" in rule(".an-badge.up")
    assert "background: var(--clip-wash)" in rule(".an-badge.down") and "color: var(--clip)" in rule(".an-badge.down")
    assert "background: var(--sunken)" in rule(".an-list-bar")
    assert "border" not in rule(".an-chart-area")  # the chart sits on the page, no card border
    assert re.search(r"prefers-reduced-motion: no-preference\) {[^@]*\.an-line-tip", analytics)
    assert "an-grid" not in analytics
    assert not re.findall(r"#[0-9a-fA-F]{3,8}\b", analytics)



# ---------- chart motion (mockup A, "Spotlight") ----------

EASE = "cubic-bezier(0.23, 1, 0.32, 1)"
ALLOWED = {"opacity", "transform", "clip-path", "stroke-dashoffset", "visibility"}


def _analytics_css(client):
    css = client.get("/static/headroom.css").get_data(as_text=True)
    return css.split("/* ---------- Analytics", 1)[1].split("/* ---------- Profile", 1)[0]


def _media_blocks(css, query):
    """The bodies of every `@media (<query>) { ... }` block, braces balanced."""
    out = []
    for m in re.finditer(r"@media \(" + re.escape(query) + r"\) {", css):
        depth, i = 1, m.end()
        while depth:
            depth += {"{": 1, "}": -1}.get(css[i], 0)
            i += 1
        out.append(css[m.end():i - 1])
    return out


def _rules(css):
    """(selector, body) for every plain rule, outside or inside @media blocks."""
    return [(s.strip(), b) for s, b in re.findall(r"([^{}@]+){([^{}]*)}", css)]


def _rule_with(css, selector_part):
    found = [b for s, b in _rules(css) if selector_part in s]
    assert found, selector_part
    return " ".join(found)


def test_the_line_draws_in_once_per_open_or_change(client):
    page = client.get("/analytics").get_data(as_text=True)
    chart = _chart(page)
    # drawChart hands the chart how it entered; the tile toggle and a range or filter change are a change.
    assert "function drawChart(enter = \"change\")" in page
    assert "H.chart($(\"view\"), visible, enter)" in page
    # show() says "open" for a tab other than the last one shown, else "change".
    shown = page.split("async function show()", 1)[1].split("\n}\n", 1)[0]
    assert re.search(r'current\.tab === lastTab \? "change" : "open"', shown)
    assert shown.index("if (mine !== shown) return;") < shown.index("lastTab = current.tab")
    # lastTab is set only where a chart is drawn; a tab that drew none makes the next one an open.
    assert re.search(r"lastTab = current\.tab;\s*drawChart\(enter\);", shown)
    assert shown.count("lastTab = current.tab") == 1
    # The first draw that renders sets an-enter-open or an-enter-change on the svg and uses it up;
    # the size watcher's redraws (same size: nothing; new size: at once) never animate.
    assert "`an-enter-${entering}`" in chart and 'entering = ""' in chart
    # A redraw that isn't the entering one takes the class (and its listeners) off at once.
    assert "if (!entering) H.still(svg);" in chart
    assert "W === drawnW && Hh === drawnH" in chart
    assert "getTotalLength()" in chart and '"--len"' in chart
    # The class comes off once the last animation in the svg ends, so a resize never replays it.
    settle = page.split("  settle(el, cls) {", 1)[1].split("\n  },\n", 1)[0]
    assert "getAnimations({ subtree: true })" in settle
    for event in ('"animationend"', '"animationcancel"'):
        assert f"el.addEventListener({event}, done)" in settle and f"el.removeEventListener({event}, done)" in settle
    assert "el.classList.remove(cls)" in settle
    still = page.split("  still(el) {", 1)[1].split("\n  },\n", 1)[0]
    assert 'el.classList.remove("an-enter-open", "an-enter-change")' in still and "settling" in still
    assert "new ResizeObserver(() => draw())" in chart  # the watcher never passes an enter


def test_draw_in_timing_and_easing(client):
    css = _analytics_css(client)
    motion = " ".join(_media_blocks(css, "prefers-reduced-motion: no-preference"))
    assert re.search(r"@keyframes an-draw {\s*to {\s*stroke-dashoffset: 0;\s*}\s*}", css)
    assert re.search(r"@keyframes an-fade {\s*from {\s*opacity: 0;\s*}\s*}", css)  # to the line's own opacity
    blue = _rule_with(motion, ".an-enter-open .an-curve.an-s0")
    assert "stroke-dasharray: var(--len)" in blue and "stroke-dashoffset: var(--len)" in blue
    assert f"an-draw 700ms {EASE}" in blue
    assert f"an-draw 300ms {EASE}" in _rule_with(motion, ".an-enter-change .an-curve.an-s0")
    # A solid line (Cached, .an-s1) draws in like Blue.
    assert f"an-draw 700ms {EASE}" in _rule_with(motion, ".an-enter-open .an-curve.an-s1")
    assert f"an-draw 300ms {EASE}" in _rule_with(motion, ".an-enter-change .an-curve.an-s1")
    # The dashed lines keep their dash and fade in; lone points fade in with them.
    others = _rule_with(motion, ".an-enter-open .an-curve:not(.an-s0):not(.an-s1)")
    assert "stroke-dasharray" not in others and f"an-fade 700ms {EASE}" in others
    assert ".an-enter-open .an-pt" in motion
    # The guide and its dots don't wait at the end before the line arrives: they fade in with the fill.
    for enter, timing in (("open", "300ms {e} 450ms"), ("change", "130ms {e} 190ms")):
        rule = _rule_with(motion, f".an-enter-{enter} .an-guide")
        assert f".an-enter-{enter} .an-hot" in motion and "an-fade " + timing.format(e=EASE) + " both" in rule
    # The fill fades in after the line: 300ms from 450ms, scaled with a 300ms draw.
    assert f"an-fade 300ms {EASE} 450ms both" in _rule_with(motion, ".an-enter-open .an-area")
    assert f"an-fade 130ms {EASE} 190ms both" in _rule_with(motion, ".an-enter-change .an-area")
    # None of it outside the no-preference block.
    outside = css
    for block in _media_blocks(css, "prefers-reduced-motion: no-preference"):
        outside = outside.replace(block, "")
    assert "an-enter-" not in outside and "animation:" not in outside


def test_the_spotlight_brightens_a_window_on_every_line(client):
    page = client.get("/analytics").get_data(as_text=True)
    chart = _chart(page)
    # One clipPath per chart, its window a rect; every curve and every lone point has a lit twin
    # clipped by it, for every metric (the loop draws them all), so gaps and several lines are lit.
    assert "const clip = `an-clip-${H.charts}`" in chart
    assert '<clipPath id="${clip}"><rect class="an-window"' in chart
    assert 'class="an-curve an-s${i} an-lit" clip-path="url(#${clip})"' in chart
    assert 'class="an-pt an-s${i} an-lit" clip-path="url(#${clip})"' in chart
    assert "for (let i = metrics.length - 1; i >= 0; i--)" in chart
    # mark(j, true) centres the window on the point, a tenth of the chart wide (40px at least).
    mark = chart.split("function mark(j, open) {", 1)[1].split("\n    }\n", 1)[0]
    assert "Math.max(40, drawnW / 10)" in mark
    assert 'win.setAttribute("x", gx - w / 2)' in mark and 'win.setAttribute("width", w)' in mark
    assert 'svg.classList.add("an-spot")' in mark
    # mark(j, false) (rest, blur, pointer leaving) takes it off before anything else.
    off = mark.split("if (!open) {", 1)[1].split("}", 1)[0]
    assert 'svg.classList.remove("an-spot")' in off
    css = _analytics_css(client)
    dim = ".an-spot .an-curve:not(.an-lit), .an-spot .an-area, .an-spot .an-pt:not(.an-lit)"
    assert re.search(re.escape(dim) + r" {\s*opacity: 0\.28;\s*}", css)
    # The twins show only in the spotlight, so a line at rest looks as before.
    assert re.search(r"\.an-chart \.an-lit {\s*visibility: hidden;\s*}", css)
    assert re.search(r"\.an-spot \.an-lit {\s*visibility: visible;\s*}", css)
    motion = " ".join(_media_blocks(css, "prefers-reduced-motion: no-preference"))
    assert "transition: opacity 120ms" in _rule_with(motion, ".an-chart .an-area")


def test_the_spotlight_survives_reduced_motion(client):
    css = _analytics_css(client)
    for block in _media_blocks(css, "prefers-reduced-motion: no-preference"):
        assert ".an-spot" not in block
        css = css.replace(block, "")
    assert ".an-spot .an-curve:not(.an-lit)" in css and ".an-spot .an-lit" in css


def test_list_bars_reveal_from_the_left(client):
    page = client.get("/analytics").get_data(as_text=True)
    lst = page.split("  list(rows) {", 1)[1].split("\n  },\n", 1)[0]
    assert "rows.map((r, i) =>" in lst and '<li style="--i:${Math.min(i, 10)}">' in lst  # 400ms at most
    css = _analytics_css(client)
    assert re.search(r"@keyframes an-reveal {\s*from {\s*clip-path: inset\(0 100% 0 0\);\s*}\s*}", css)
    motion = " ".join(_media_blocks(css, "prefers-reduced-motion: no-preference"))
    # Only on a tab opened: the cards' area carries an-enter-open until its last bar is in.
    assert f"an-reveal 400ms {EASE} calc(var(--i) * 40ms) both" in _rule_with(motion, ".an-enter-open .an-list-bar")
    assert not [s for s, _ in _rules(motion) if ".an-list-bar" in s and ".an-enter-open .an-list-bar" not in s]
    shown = page.split("async function show()", 1)[1].split("\n}\n", 1)[0]
    assert 'if (enter === "open") H.settle($("small"), "an-enter-open");' in shown
    assert shown.index("drawCards(ids);") < shown.index('H.settle($("small"), "an-enter-open")')
    outside = css
    for block in _media_blocks(css, "prefers-reduced-motion: no-preference"):
        outside = outside.replace(block, "")
    assert "an-reveal 400ms" not in outside


def test_a_render_that_is_not_an_open_clears_the_bars(client):
    page = client.get("/analytics").get_data(as_text=True)
    shown = page.split("async function show()", 1)[1].split("\n}\n", 1)[0]
    # #small outlives each render: a range or filter change takes the class off before the cards draw,
    assert 'if (enter !== "open") H.still($("small"));' in shown
    assert shown.index('if (enter !== "open") H.still($("small"));') < shown.index("drawCards(ids);")
    # and so does switching a card's view.
    cards = page.split("function drawCards(ids) {", 1)[1].split("\n}\n", 1)[0]
    assert 'if (v) { H.still($("small")); pick(Number(v.dataset.view)); }' in cards


def test_the_chart_draws_after_the_cards_so_a_scrollbar_cannot_end_the_draw_in(client):
    # The cards make the page tall; a scrollbar appearing then narrows the plot, and the size watcher
    # would redraw it still before the first paint. So the notes and cards go first.
    page = client.get("/analytics").get_data(as_text=True)
    shown = page.split("async function show()", 1)[1].split("\n}\n", 1)[0]
    chart_at = shown.index("drawChart(enter);")
    assert shown.index('$("notes").innerHTML = ids.map(') < chart_at
    assert shown.index("drawCards(ids);") < chart_at


def test_motion_animates_only_allowed_properties(client):
    # The whole stylesheet. Only Home's loader (older than this rule) is let off, by name: its
    # speed lines move with `left`.
    css = client.get("/static/headroom.css").get_data(as_text=True)
    named = []
    for body in re.findall(r"transition: ([^;]*);", css):
        named += [part.split()[0] for part in re.sub(r"\([^)]*\)", "", body).split(",")]
    frames = re.findall(r"@keyframes ([\w-]+) {((?:[^{}]*{[^{}]*})*)\s*}", css)
    assert {"an-draw", "an-fade", "an-reveal"} <= {name for name, _ in frames}
    for name, body in frames:
        if not name.startswith("page-loader-"):
            named += re.findall(r"([\w-]+):", body)
    assert named and set(named) <= ALLOWED, set(named) - ALLOWED


# ---------- sub-agents, not helpers ----------

WORDS = re.compile(r"\bhelpers?\b|\bmain chat\b", re.IGNORECASE)


def _visible_strings(js: str) -> list[str]:
    """The text a card can show: its string literals, with ${...} parts and comments left out."""
    js = re.sub(r"^\s*//.*$", "", js, flags=re.MULTILINE)
    strings = re.findall(r'"(?:[^"\\\n]|\\.)*"|`(?:[^`\\]|\\.)*`', js)
    return [re.sub(r"\$\{[^{}]*(?:\{[^{}]*\}[^{}]*)*\}", "", t) for t in strings]


@pytest.mark.parametrize("cid", sorted(CARDS_BELOW))
def test_no_card_says_helper_or_main_chat(cid):
    js = COMPONENT_DIR.joinpath(f"{cid}.js").read_text(encoding="utf-8")
    assert not [t for t in _visible_strings(js) if WORDS.search(t)]


def test_the_page_and_the_registry_say_sub_agents(client):
    html = client.get("/analytics").get_data(as_text=True)
    script = html.split("{% raw %}", 1)[-1]
    assert not [t for t in _visible_strings(script) if WORDS.search(t)]
    text = re.sub(r"<script.*?</script>", "", html, flags=re.DOTALL)
    assert not WORDS.search(re.sub(r"<[^>]+>", " ", text))
    for c in components.COMPONENTS:
        assert not WORDS.search(c.title + " " + c.summary)
    js = COMPONENT_DIR.joinpath("token-roadmap.js").read_text(encoding="utf-8")
    assert '"Regular agents"' in js and '"Sub-agents"' in js and "% by sub-agents" in js


@pytest.mark.parametrize("cid", sorted(CARDS_BELOW))
def test_each_card_draws_in_the_design_system_s_colours(cid):
    js = COMPONENT_DIR.joinpath(f"{cid}.js").read_text(encoding="utf-8")
    assert not OLD_NAMES.findall(js), OLD_NAMES.findall(js)
    assert not re.findall(r"#[0-9a-fA-F]{3,8}\b", js)
    assert 'class="card' not in js and "stripes" not in js  # the page owns the card; no old dark look
    assert "var(--data-" in js or cid == "moments"  # colour is for data (Moments draws lists, no chart)


def test_cached_is_sky_and_new_is_blue():
    js = COMPONENT_DIR.joinpath("token-roadmap.js").read_text(encoding="utf-8")
    assert re.search(r"CACHED\s*=\s*\"var\(--data-4\)\"", js) and re.search(r"NEW\s*=\s*\"var\(--data-1\)\"", js)


def test_the_page_and_its_css_use_no_old_names(client):
    html = client.get("/analytics").get_data(as_text=True)
    assert not OLD_NAMES.findall(html), OLD_NAMES.findall(html)
    css = client.get("/static/headroom.css").get_data(as_text=True)
    analytics = css.split("/* ---------- Analytics", 1)[1].split("/* ---------- Profile", 1)[0]
    assert not OLD_NAMES.findall(analytics), OLD_NAMES.findall(analytics)


def test_the_analytics_cards_are_light(client):
    css = client.get("/static/headroom.css").get_data(as_text=True)
    card = re.search(r"\n\.an-card {([^}]*)}", css).group(1)
    for rule in ("background: var(--raised)", "border: var(--border)", "border-radius: var(--radius-card)", "color: var(--ink)"):
        assert rule in card, rule
    tip = re.search(r"\n#tip {([^}]*)}", css).group(1)
    for rule in ("background: var(--ink)", "color: var(--paper)", "box-shadow: var(--shadow-overlay)"):
        assert rule in tip, rule
    # The dark card and its alias rebinds are gone; the one .card left is the Advisor's light Card.
    bodies = re.findall(r"\n\.card[ {,:][^{]*{([^}]*)}", css)
    assert bodies and any("background: var(--raised)" in b for b in bodies)
    for body in bodies:
        assert "--panel" not in body and "--ink:" not in body and "--muted" not in body, body
    assert not re.search(r"\.key, #tip", css)


def test_a_card_whose_data_failed_says_so_and_draws_nothing(client, monkeypatch):
    # A failing data function answers the "no data" shape; the page must not hand it to a card.
    def boom(*_args, **_kwargs):
        raise RuntimeError("made-up failure")

    swapped = tuple(dataclasses.replace(c, data=boom) if c.id == "holds" else c for c in components.COMPONENTS)
    monkeypatch.setattr(components, "COMPONENTS", swapped)
    assert client.get("/api/analytics/holds").get_json()["status"] == "no data"
    page = client.get("/analytics").get_data(as_text=True)
    assert 'if (data.status === "no data")' in page


def test_nudges_read_the_data_folder_headroom_data_names(client, folders):
    # Like every other card, Nudges that helped reads HEADROOM_DATA, never the default folder.
    _, data = folders
    nudge = {"t": _t(0.5), "nudge_id": "made-up-nudge", "skill": "caveman", "shown": True}
    write(data / "mod-log", "chat-n", [{**nudge, "event": "nudge"}, {**nudge, "event": "nudge_accepted"}])
    body = client.get("/api/analytics/nudges-helped?period=7d").get_json()
    assert [n["id"] for n in body["nudges"]] == ["made-up-nudge"]


def test_overview_lists_only_built_components(client, monkeypatch):
    # A component on Overview that turns back into a socket leaves the tab, the page data and the tiles.
    socket = components.not_built("token-roadmap", "Made-up: not built.")
    swapped = tuple(dataclasses.replace(c, data=socket) if c.id == "token-roadmap" else c for c in components.COMPONENTS)
    monkeypatch.setattr(components, "COMPONENTS", swapped)
    assert components.tab_ids("overview") == ("tokens-by-score", "nudges-helped", "limit-hits")
    ids = [t["id"] for t in client.get("/api/analytics/overview?period=7d").get_json()["tiles"]]
    assert ids == ["tokens-by-score", "nudges-helped", "limit-hits"]


def test_an_empty_tab_says_so_and_the_live_region_is_the_caption(client):
    page = client.get("/analytics").get_data(as_text=True)
    assert "Nothing to show yet" in page
    assert '<p id="big-when" class="an-note" aria-live="polite">' in page
    assert page.count("aria-live") == 1  # not the charts in #view
    assert ".disconnect()" in page  # the chart's ResizeObserver goes with the chart
