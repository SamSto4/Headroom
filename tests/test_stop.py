"""`headroom stop`: stops the background app that `headroom` started; with none running
it says so and exits 0; `headroom` starts a fresh app after a stop."""

import json
import stat
import subprocess
import sys
import textwrap
import threading
import time

import pytest

from headroom import cli
from headroom.web import server
from headroom.web.app import create_app


def _serve_in_a_thread(data):
    thread = threading.Thread(target=server.serve, kwargs={"open_browser": False, "data": data}, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while server.running_url(data) is None and time.monotonic() < deadline:
        time.sleep(0.05)
    assert server.running_url(data), "the app did not start"
    return thread


def test_serve_writes_its_port_pid_and_a_stop_token_for_this_user_only(tmp_path):
    thread = _serve_in_a_thread(tmp_path)
    record = json.loads((tmp_path / server.APP_FILE).read_text())
    assert set(record) == {"port", "pid", "token"} and len(record["token"]) >= 32
    if sys.platform != "win32":  # Windows has no POSIX modes
        assert stat.S_IMODE((tmp_path / server.APP_FILE).stat().st_mode) == 0o600
    assert server.stop_platform(tmp_path) == "stopped"
    thread.join(timeout=10)
    assert not thread.is_alive()


def test_stop_with_the_app_running_stops_it_and_removes_its_record(tmp_path):
    thread = _serve_in_a_thread(tmp_path)
    assert server.stop_platform(tmp_path) == "stopped"
    thread.join(timeout=10)
    assert not thread.is_alive()
    assert server.running_url(tmp_path) is None
    assert not (tmp_path / server.APP_FILE).exists()


def test_stop_with_no_app_running_says_none(tmp_path):
    assert server.stop_platform(tmp_path) == "none"


def test_a_record_left_by_an_app_that_has_gone_is_removed(tmp_path):
    (tmp_path / server.APP_FILE).write_text(json.dumps({"port": 9, "pid": 999999, "token": "t"}))
    assert server.stop_platform(tmp_path) == "none"
    assert not (tmp_path / server.APP_FILE).exists()


def test_the_stop_route_needs_the_token(tmp_path):
    stopped = []
    c = create_app(tmp_path, tmp_path, stop_token="right-token", on_stop=lambda: stopped.append(1)).test_client()
    assert c.post("/api/stop").status_code == 403
    assert c.post("/api/stop", headers={"X-Headroom-Token": "wrong"}).status_code == 403
    assert c.post("/api/stop", headers={"X-Headroom-Token": "right-token", "Host": "evil.example"}).status_code == 403
    assert c.post("/api/stop", headers={"X-Headroom-Token": "right-token"}).get_json() == {"stopping": True}
    time.sleep(0.2)
    assert stopped == [1]
    # An app made without a token (tests, `create_app()` alone) has no stop route.
    assert create_app(tmp_path, tmp_path).test_client().post("/api/stop").status_code == 404


def test_an_app_that_does_not_stop_itself_is_ended_by_its_id(tmp_path, monkeypatch):
    """An app with no stop route (an older Headroom) is ended through `platform.stop_process`."""
    script = textwrap.dedent(
        f"""
        import json, os
        from pathlib import Path
        from werkzeug.serving import make_server
        from headroom.web.app import create_app
        s = make_server("127.0.0.1", 0, create_app(Path({str(tmp_path)!r}), Path({str(tmp_path)!r})))
        Path({str(tmp_path / server.APP_FILE)!r}).write_text(
            json.dumps({{"port": s.server_port, "pid": os.getpid(), "token": "t"}}))
        s.serve_forever()
        """
    )
    child = subprocess.Popen([sys.executable, "-c", script])
    try:
        deadline = time.monotonic() + 15
        while server.running_url(tmp_path) is None and time.monotonic() < deadline:
            time.sleep(0.1)
        assert server.running_url(tmp_path)
        monkeypatch.setattr(server, "STOP_WAIT_SECONDS", 1)
        assert server.stop_platform(tmp_path) == "stopped"
        assert child.wait(timeout=10) is not None
        assert not (tmp_path / server.APP_FILE).exists()
    finally:
        if child.poll() is None:
            child.kill()


def test_stop_says_failed_when_the_app_will_not_go(tmp_path, monkeypatch):
    (tmp_path / server.APP_FILE).write_text(json.dumps({"port": 9, "pid": 999999, "token": "t"}))
    monkeypatch.setattr(server, "running_url", lambda data=None: "http://127.0.0.1:9/")
    monkeypatch.setattr(server, "STOP_WAIT_SECONDS", 0.2)
    monkeypatch.setattr(server.platform, "stop_process", lambda pid: False)
    assert server.stop_platform(tmp_path) == "failed"


@pytest.mark.parametrize(
    ("result", "code", "said"),
    [
        ("stopped", 0, "Headroom's app has stopped."),
        ("none", 0, "Headroom's app is not running."),
        ("failed", 1, "Headroom's app did not stop."),
    ],
)
def test_the_stop_command_says_what_happened(monkeypatch, capsys, result, code, said):
    monkeypatch.setattr(server, "stop_platform", lambda data=None: result)
    assert cli.main(["stop"]) == code
    out = capsys.readouterr()
    assert said in (out.out + out.err)


def test_stop_with_nothing_running_exits_0_through_the_command(capsys):
    assert cli.main(["stop"]) == 0  # the test's own empty data folder (conftest)
    assert "not running" in capsys.readouterr().out


def test_headroom_starts_a_fresh_app_after_a_stop(tmp_path, monkeypatch):
    """The real thing: `headroom` starts the app in the background, `headroom stop` stops it, and
    `headroom` starts a new one."""
    data = tmp_path / "data"
    monkeypatch.setenv("HEADROOM_DATA", str(data))  # the background app inherits it
    pids = []
    try:
        first = server.open_platform(data, open_browser=False)
        assert first is not None
        pids.append(json.loads((data / server.APP_FILE).read_text())["pid"])
        assert server.stop_platform(data) == "stopped"
        assert server.running_url(data) is None

        second = server.open_platform(data, open_browser=False)
        assert second is not None
        pids.append(json.loads((data / server.APP_FILE).read_text())["pid"])
        assert pids[1] != pids[0]
        assert server.stop_platform(data) == "stopped"
    finally:
        if server.running_url(data):  # never leave an app behind after a failed test
            server.stop_platform(data)
