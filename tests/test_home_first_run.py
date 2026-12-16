"""Home on first run: a store with nothing in it says so on the first card, a small
newest task keeps the last scored one in view, and the point missed most says what it means.
Made-up store from test_web; counts, scores and dates only."""

import html as html_lib
import json
import re

import pytest
from test_web import PROMPT_TEXT, S, _add, _card, _connect, _home, _store

from headroom import mod
from headroom.demo import build as demo_build
from headroom.web import home
from headroom.web.app import create_app
from headroom.web.steps import BY_POINT

NOTHING_READ = "No data yet: 0 prompts read so far."


@pytest.fixture
def folders(tmp_path):
    source, data = tmp_path / "projects", tmp_path / "data"
    source.mkdir()
    return source, data


@pytest.fixture(autouse=True)
def _no_claude_command(monkeypatch):
    """Home never asks the `claude` command whether the coach is installed (slow, and it can't tell
    a failed call from "not installed"): any call fails the test."""

    def called(*_args, **_kwargs):
        raise AssertionError("Home ran the claude command")

    monkeypatch.setattr(mod, "is_installed", called)
    monkeypatch.setattr(mod, "_run", called)


def _small(conn):
    """Mark the newest task as a small task (the coach let it pass, not scored on the seven)."""
    conn.execute(
        """UPDATE prompt_scores SET verdict = 'pass' WHERE uuid = (SELECT p.uuid FROM prompts p
           JOIN prompt_scores s ON s.uuid = p.uuid WHERE s.role = 'task' ORDER BY p.ts DESC LIMIT 1)"""
    )
    conn.commit()


# ---------- nothing stored yet ----------


def test_setup_says_whether_any_prompt_is_stored(tmp_path):
    conn = _connect(tmp_path / "empty")
    assert home.setup(conn) == {"any_prompt": False}
    conn = _store(tmp_path / "full")
    assert home.setup(conn) == {"any_prompt": True}


def test_setup_fails_soft():
    class Broken:
        def execute(self, *_args):
            raise RuntimeError("store unreadable")

    assert home.setup(Broken()) is None


def test_load_adds_setup_in_both_shapes(folders):
    source, data = folders
    assert home.load(source, data)["setup"] == {"any_prompt": False}
    assert home.load(source, data)["status"] == "no data"
    _store(data).close()
    loaded = home.load(source, data)
    assert loaded["status"] == "ok" and loaded["setup"] == {"any_prompt": True}


def test_an_empty_store_says_nothing_is_read_yet_once(folders):
    source, data = folders
    html = _home(source, data)
    point = _card(html, "point")
    assert NOTHING_READ in point and "Type a task in Claude Code, then open Home again." in point
    assert html.count(NOTHING_READ) == 1, "said once, on the first card"
    for card in ("point", "score", "limits", "tokens"):
        assert "No data yet" in _card(html, card), card


def test_stored_prompts_without_a_scored_task_keep_todays_text(folders):
    source, data = folders
    conn = _connect(data)
    _add(conn, 1, "2026-05-09T10:00:00Z", "reply")
    conn.commit()
    conn.close()
    point = _card(_home(source, data), "point")
    assert "data-empty" in point and "No data yet" in point and NOTHING_READ not in point


def test_a_broken_setup_check_keeps_todays_text(folders, monkeypatch):
    source, data = folders
    monkeypatch.setattr(home, "setup", lambda conn: None)
    point = _card(_home(source, data), "point")
    assert "data-empty" in point and "No data yet" in point and NOTHING_READ not in point


def test_the_demo_never_says_nothing_is_read(tmp_path):
    made = demo_build.build(tmp_path / "demo")
    with demo_build.environment(made):
        html = create_app(made.source, made.data, demo=True).test_client().get("/").get_data(as_text=True)
    assert NOTHING_READ not in html and "0 prompts" not in html


def test_an_empty_demo_never_says_nothing_is_read(folders):
    """The guard itself: a demo with nothing stored still keeps the usual text."""
    source, data = folders
    html = create_app(source, data, demo=True).test_client().get("/").get_data(as_text=True)
    assert "No data yet" in _card(html, "point") and NOTHING_READ not in html


# ---------- a small newest task keeps the last scored one in view ----------


def test_last_scored_is_the_newest_task_that_is_not_small(tmp_path):
    conn = _store(tmp_path / "data")  # newest task u4 (6 met), then u3 (4 met)
    _small(conn)
    got = home.last_scored(conn)
    assert got == {"score": S[4], "day": home._when("2026-05-09T09:00:00Z").rsplit(", ", 1)[0]}
    # latest() is unchanged: still the newest task, of any verdict.
    assert home.latest(conn)[0]["verdict"] == "Small task"


def test_last_scored_is_none_with_only_small_tasks(tmp_path):
    conn = _connect(tmp_path / "data")
    _add(conn, 1, "2026-05-09T10:00:00Z", "task", ["goal"])
    conn.execute("UPDATE prompt_scores SET verdict = 'pass'")
    assert home.last_scored(conn) is None
    assert home.build(conn)["last_scored"] is None


def test_build_has_last_scored_and_no_prompt_text(tmp_path):
    conn = _store(tmp_path / "data")
    built = home.build(conn)
    assert built["last_scored"]["score"] == S[6]
    assert PROMPT_TEXT not in json.dumps(built)
    # The no-data shape stays as it was.
    assert home.build(_connect(tmp_path / "empty")) == home.NO_DATA


def test_a_small_newest_task_shows_the_last_scored_one(folders):
    source, data = folders
    conn = _store(data)
    _small(conn)
    conn.close()
    card = _card(_home(source, data), "score")
    assert "Small task, too small to score on the seven points" in card
    day = home._when("2026-05-09T09:00:00Z").rsplit(", ", 1)[0]
    assert f"Last scored: {S[4]} / 10, {day}" in card
    assert "data-score" not in card, "the small task itself still has no number"


def test_a_scored_newest_task_has_no_last_scored_line(folders):
    source, data = folders
    _store(data).close()
    card = _card(_home(source, data), "score")
    assert re.search(rf"data-score>\s*{re.escape(str(S[6]))}\s*<", card)
    assert "Last scored" not in card


def test_a_small_task_with_none_scored_before_has_no_last_scored_line(folders):
    source, data = folders
    conn = _connect(data)
    _add(conn, 1, "2026-05-09T10:00:00Z", "task", ["goal"])
    conn.execute("UPDATE prompt_scores SET verdict = 'pass'")
    conn.commit()
    conn.close()
    card = _card(_home(source, data), "score")
    assert "Small task, too small to score" in card and "Last scored" not in card


# ---------- the point missed most says what it means ----------


def test_the_point_card_says_what_the_point_means(folders):
    source, data = folders
    conn = _store(data)
    meaning = BY_POINT["constraints"].check
    assert home.build(conn)["most_missed"][0]["meaning"] == meaning
    conn.close()
    card = _card(_home(source, data), "point")
    assert html_lib.unescape(card).count(meaning) == 1


def test_all_seven_met_shows_none_and_no_meaning(folders):
    source, data = folders
    conn = _connect(data)
    _add(conn, 1, "2026-05-09T10:00:00Z", "task", list(BY_POINT))
    conn.commit()
    conn.close()
    html = _home(source, data)
    point, score = _card(html, "point"), _card(html, "score")
    assert "Every task met all seven points." in point
    assert not any(s.check in point for s in BY_POINT.values())
    assert "all seven points met" in score and "Last scored" not in score
