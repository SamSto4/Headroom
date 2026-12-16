"""Two notes on the Analytics page, so its totals are read for what they are:

1. Coverage: Headroom counts the chats Claude Code still keeps, from the earliest reply it has.
   Claude Code clears old logs and Headroom cannot count what is gone, so cleared chats are not
   counted (the note does not say the days after the first are complete). The day comes from
   Headroom's own data only (no new source) and shows when the timeframe reaches back to it.
2. Counting: Claude's /stats adds up every log line and a reply takes one line per block, so its
   totals run higher. Headroom counts each reply once.

Made-up logs only. The cards' own JavaScript is run in node."""

import json
import re
import shutil
import subprocess
from datetime import timedelta
from importlib import resources
from pathlib import Path

import pytest
from test_roadmap import NOW, at, prompt, reply, write_chat

from headroom.analytics import components, logs, period, roadmap

CARD = resources.files("headroom.web").joinpath("components", "token-roadmap.js")
BANNED = re.compile(r"\b(about|your|often|sessions?)\b|on this computer", re.IGNORECASE)


def _replies(tmp_path, days_ago_list, folder="recipe-app"):
    records = []
    for d in days_ago_list:
        records += [prompt("Fix the login loop", at(d)), reply(at(d), read=800, write=100, out=20)]
    write_chat(tmp_path, folder, "chat1", records)
    return logs.read_replies(tmp_path)


# ── the coverage date, from Headroom's own data ──

def test_all_time_says_which_day_the_data_starts(tmp_path):
    rows = _replies(tmp_path, [200, 40, 2])
    assert roadmap.coverage(rows, now=NOW, days=None) == {"since": "2026-05-13"}


def test_a_timeframe_that_reaches_back_past_the_first_reply_says_so(tmp_path):
    rows = _replies(tmp_path, [10, 2])  # 30 days reaches back 20 days before the first reply
    assert roadmap.coverage(rows, now=NOW, days=30) == {"since": "2026-11-19"}


def test_a_timeframe_inside_the_data_has_no_note(tmp_path):
    rows = _replies(tmp_path, [200, 2])  # the last 7 days start long after the first reply
    assert roadmap.coverage(rows, now=NOW, days=7) is None
    assert roadmap.coverage(rows, now=NOW, days=period.TODAY) is None


def test_no_replies_means_no_note():
    assert roadmap.coverage([], now=NOW, days=None) is None


def test_the_day_is_the_local_day_of_the_first_reply(tmp_path):
    rows = _replies(tmp_path, [3])
    local = rows[0].ts.astimezone(NOW.tzinfo).date().isoformat()
    assert roadmap.coverage(rows, now=NOW, days=None)["since"] == local


def test_helpers_count_toward_where_the_data_starts(tmp_path):
    write_chat(tmp_path, "recipe-app", "chat1", [prompt("Fix it", at(2)), reply(at(2), read=10)])
    write_chat(tmp_path, "recipe-app", "chat1", [reply(at(90), read=10)], helper="agent-a1")
    rows = logs.read_replies(tmp_path)
    assert roadmap.coverage(rows, now=NOW, days=None) == {"since": "2026-08-31"}


def test_the_card_data_carries_it_whatever_the_filter(tmp_path):
    write_chat(tmp_path, "-home-dev-recipe-app", "c1", [prompt("Old one", at(120)), reply(at(120), read=10)])
    write_chat(tmp_path, "-home-dev-shop", "c2", [prompt("New one", at(3), cwd="/home/dev/shop"), reply(at(3), read=10)])
    rows = logs.read_replies(tmp_path)
    shop = components._roadmap(rows, days=None, now=NOW, where={"project": "shop"})
    assert shop["coverage"] == {"since": "2026-08-01"}  # the whole history, not the filter's first reply
    assert shop["period"]["start"] == "2026-11-26"  # the card itself still shows the filter's days


def test_the_card_data_has_no_coverage_inside_the_data(tmp_path):
    rows = _replies(tmp_path, [200, 2])
    assert components._roadmap(rows, days=7, now=NOW)["coverage"] is None


def test_the_route_answers_with_it(tmp_path, monkeypatch):
    from headroom.web.app import create_app

    source, data = tmp_path / "projects", tmp_path / "data"
    source.mkdir()
    data.mkdir()
    monkeypatch.setenv("HEADROOM_DATA", str(data))
    monkeypatch.setattr(period, "now", lambda: NOW)
    write_chat(source, "-home-dev-recipe-app", "c1", [prompt("Fix it", at(45)), reply(at(45), read=10)])
    body = create_app(source, data).test_client().get("/api/analytics/token-roadmap?period=all").get_json()
    # the route answers in the computer's own zone, so the expected day is the local one
    assert body["coverage"] == {"since": (NOW - timedelta(days=45)).astimezone().date().isoformat()}


# ── the two notes, drawn by the card ──

def _node():
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed; the source checks still ran")
    return node


def _card(call):
    """Runs the card's script with the page's helpers stubbed; `call` is JS using `card` and `H`."""
    code = r"""
const vm = require("vm");
const esc = (t) => String(t).replace(/[&<>"']/g, (c) => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const H = { components: {}, esc, fmt: (n) => String(n), pct: (a, b) => b ? Math.round(100 * a / b) + "%" : "0%",
  none: (t) => `<p class="an-none">${esc(t || "No data yet")}</p>`,
  list: (rows) => `<ul>${rows.map((r) => esc(r.name)).join("")}</ul>`,
  split: (parts) => `<div class="split">${parts.map((p) => esc(p.name)).join("")}</div>` };
vm.runInNewContext(require("fs").readFileSync(process.argv[1], "utf8"), { window: { Headroom: H } });
const card = H.components["token-roadmap"];
""" + call
    out = subprocess.run([_node(), "-e", code, str(Path(str(CARD)))], capture_output=True, text=True,
                         check=True, timeout=30).stdout
    return json.loads(out)


def _data(**more):
    total = {"cached": 900, "new": 100, "new_context": 80, "new_input": 5, "output": 15, "total": 1000}
    return {"empty": False, "total": total, "lever": None, "projects": [], "helpers": None,
            "series": {"points": []}, "parts": {}} | more


def _note(data):
    return _card(f"console.log(JSON.stringify(card.note({json.dumps(data)})))")


def test_the_coverage_note_names_the_day_and_the_cause():
    note = _note(_data(coverage={"since": "2026-03-09"}))
    assert "9 Mar 2026" in note
    assert "chats Claude Code still keeps" in note
    assert "Chats it has cleared aren't counted" in note


def test_no_coverage_means_no_coverage_note():
    assert "still keeps" not in _note(_data(coverage=None))
    assert "still keeps" not in _note(_data())


def test_the_coverage_note_does_not_say_the_days_after_it_are_complete():
    note = _note(_data(coverage={"since": "2026-03-09"}))
    assert not re.search(r"\b(everything|complete|all of)\b", note, re.IGNORECASE)
    assert "earlier" not in note  # a chat from the first day can outlive the ones around it


def test_the_coverage_note_sits_with_the_lever_and_does_not_replace_it():
    lever = {"title": "Start fresh", "why": "Long chats.", "action": "Type /clear.", "saving": 5, "saving_of": "tokens"}
    note = _note(_data(lever=lever, coverage={"since": "2026-03-09"}))
    assert "One thing to change: Start fresh" in note
    assert "9 Mar 2026" in note


def test_an_empty_card_has_no_note():
    assert _note({"empty": True, "coverage": {"since": "2026-03-09"}}) == ""


def test_the_note_text_is_set_as_text_not_markup():
    note = _note(_data(coverage={"since": "<img src=x onerror=alert(1)>"}))
    assert "<img" not in note


def _cached_against_new(data):
    return _card(
        "const c = card.cards.find((c) => c.heading === 'Cached against new').views[0];"
        f"const el = {{}}; c.render(el, {json.dumps(data)}); console.log(JSON.stringify(el.innerHTML))"
    )


def test_the_counting_note_says_each_reply_counts_once_and_what_stats_does():
    html = _cached_against_new(_data())
    assert "Headroom counts each reply once" in html
    assert "/stats adds up every log line" in html
    assert "one line per block" in html
    assert "totals are higher" in html


def test_the_counting_note_is_one_small_note_after_the_existing_one():
    html = _cached_against_new(_data())
    assert html.count('class="an-note"') == 2
    assert html.index("Cached: Claude re-reading") < html.index("Headroom counts each reply once")


def test_the_card_with_nothing_to_count_has_no_counting_note():
    assert "/stats" not in _cached_against_new({"empty": True, "total": None})


def test_both_notes_follow_the_word_guide():
    text = _note(_data(coverage={"since": "2026-03-09"})) + _cached_against_new(_data())
    sentences = re.sub(r"<[^>]+>", " ", text)
    assert not BANNED.search(sentences)
    assert "!" not in sentences
