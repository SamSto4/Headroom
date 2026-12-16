"""Pause collecting (privacy checklist gap 1): a switch on Profile that stops ingest
until you turn it back on. A deleted history no longer comes back at the next ingest while
collecting is paused. Made-up logs only (tests/fixtures/claude_logs)."""

import json
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from headroom import ingest, store
from headroom.ingest import reader
from headroom.web import kept
from headroom.web.app import create_app

LOGS = Path(__file__).parent / "fixtures" / "claude_logs"
ORIGIN = {"Origin": "http://localhost"}


@pytest.fixture
def env(tmp_path):
    source = tmp_path / "projects"
    shutil.copytree(LOGS / "projects", source)
    data = tmp_path / "data"
    data.mkdir()
    return source, data


def _turns(data: Path) -> int:
    if not (data / store.DB_NAME).exists():
        return 0
    conn = store.connect(data / store.DB_NAME)
    try:
        return conn.execute("SELECT COUNT(*) FROM turns").fetchone()[0]
    finally:
        conn.close()


def _post(c, url, body, **headers):
    return c.post(url, data=json.dumps(body), content_type="application/json", headers={**ORIGIN, **headers})


def test_a_paused_ingest_reads_nothing_and_says_so(env):
    source, data = env
    ingest.set_paused(data, True)

    report = ingest.ingest(source, data)

    assert report.paused is True
    assert _turns(data) == 0
    assert not (data / "raw").exists()


def test_collecting_again_reads_what_was_missed(env):
    source, data = env
    ingest.set_paused(data, True)
    ingest.ingest(source, data)
    ingest.set_paused(data, False)

    report = ingest.ingest(source, data)

    assert report.paused is False
    assert _turns(data) > 0


def test_the_pause_lasts_until_it_is_turned_off(env):
    _, data = env
    assert ingest.is_paused(data) is False
    ingest.set_paused(data, True)
    assert ingest.is_paused(data) is True  # read back from the folder, as after a restart
    ingest.set_paused(data, False)
    assert ingest.is_paused(data) is False


def test_a_damaged_pause_file_counts_as_paused(env):
    # Fail towards collecting less: a file that says something unreadable still pauses.
    _, data = env
    (data / reader.PAUSE_FILE).write_text("not json")
    assert ingest.is_paused(data) is True


def test_a_deleted_history_stays_deleted_while_paused(env):
    source, data = env
    ingest.ingest(source, data)
    assert _turns(data) > 0
    c = create_app(source, data).test_client()

    assert _post(c, "/api/profile/collecting", {"paused": True}).status_code == 200
    assert _post(c, "/api/profile/delete", {"kind": "history", "confirm": "history"}).status_code == 200
    c.get("/").get_data()  # Home runs an ingest each time it opens (its page streams)
    c.get("/api/home")

    assert _turns(data) == 0


def test_the_switch_needs_this_page_and_a_yes_or_no(env):
    source, data = env
    c = create_app(source, data).test_client()
    assert _post(c, "/api/profile/collecting", {"paused": True}, Origin="http://evil.example").status_code == 403
    assert _post(c, "/api/profile/collecting", {"paused": "yes"}).status_code == 400
    assert _post(c, "/api/profile/collecting", {}).status_code == 400
    assert ingest.is_paused(data) is False

    answer = _post(c, "/api/profile/collecting", {"paused": True})
    assert answer.status_code == 200 and answer.get_json() == {"paused": True}
    assert _post(c, "/api/profile/collecting", {"paused": False}).get_json() == {"paused": False}


def test_profile_shows_the_switch_and_its_state(env):
    source, data = env
    c = create_app(source, data).test_client()
    page = c.get("/profile").get_data(as_text=True)
    assert 'id="collecting"' in page and "Pause collecting" in page
    ingest.set_paused(data, True)
    page = c.get("/profile").get_data(as_text=True)
    assert "Collecting is paused" in page and "Collect again" in page


def test_home_says_when_collecting_is_paused(env):
    source, data = env
    ingest.set_paused(data, True)
    assert create_app(source, data).test_client().get("/api/home").get_json().get("paused") is True


def test_the_pause_is_a_setting_not_something_kept(env):
    _, data = env
    ingest.set_paused(data, True)
    assert reader.PAUSE_FILE not in {n for k in kept.KINDS for n in k.paths}
    kept.delete_all(data)
    assert ingest.is_paused(data) is True  # Delete everything does not turn collecting back on


def test_delete_waits_for_a_running_ingest(env):
    source, data = env
    ingest.ingest(source, data)
    c = create_app(source, data).test_client()
    done = threading.Event()

    with reader.running():  # an ingest is mid-run
        worker = threading.Thread(target=lambda: (_post(c, "/api/profile/delete", {"kind": "history", "confirm": "history"}), done.set()))
        worker.start()
        time.sleep(0.3)
        assert not done.is_set()  # still waiting
    worker.join(5)
    assert done.is_set() and _turns(data) == 0


def test_the_cli_says_collecting_is_paused(env, monkeypatch):
    source, data = env
    ingest.set_paused(data, True)
    result = subprocess.run(
        [sys.executable, "-m", "headroom", "ingest"],
        env={**__import__("os").environ, "HEADROOM_SOURCE": str(source), "HEADROOM_DATA": str(data)},
        capture_output=True, text=True, timeout=60,
    )
    assert result.returncode == 0, result.stderr
    assert "paused" in result.stdout.lower()
    assert _turns(data) == 0
