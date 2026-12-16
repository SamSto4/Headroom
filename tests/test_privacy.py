"""The privacy pass (docs/privacy-checklist.md): calls to the
local app never go through a proxy, no other site can make the app do or send anything, request
bodies are bounded, the page scripts run only with the page's own nonce, names from the logs are
escaped, a link is never followed on export or view, and the export says what it holds.
Made-up data only."""

import io
import json
import re
import socket
import threading
import zipfile

import pytest
from werkzeug.serving import make_server

from headroom import store
from headroom.rubric import RULES
from headroom.web import kept, server
from headroom.web.app import PAGES, create_app

PAGE_PATHS = [address for _, address, _ in PAGES]
HOSTILE = '<img src=x onerror="alert(1)">'


@pytest.fixture
def folders(tmp_path):
    source, data = tmp_path / "projects", tmp_path / "data"
    source.mkdir()
    data.mkdir()
    return source, data


@pytest.fixture
def client(folders):
    return create_app(*folders).test_client()


# ---------- calls to the local app never go through a proxy ----------


class _Proxy:
    """A listener standing for an HTTP proxy: it counts who connects and answers nothing."""

    def __init__(self):
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen()
        self.sock.settimeout(0.2)
        self.port = self.sock.getsockname()[1]
        self.connections = 0
        self._stop = threading.Event()
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        while not self._stop.is_set():
            try:
                conn, _ = self.sock.accept()
            except OSError:
                continue
            self.connections += 1
            conn.close()

    def close(self):
        self._stop.set()
        self.sock.close()


def test_finding_and_stopping_the_app_never_goes_through_a_proxy(folders, monkeypatch):
    source, data = folders
    proxy = _Proxy()
    for name in ("HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy"):
        monkeypatch.setenv(name, f"http://127.0.0.1:{proxy.port}")
    for name in ("NO_PROXY", "no_proxy"):
        monkeypatch.delenv(name, raising=False)
    stopped = threading.Event()
    httpd = make_server("127.0.0.1", 0, create_app(source, data, stop_token="t0k", on_stop=stopped.set))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        (data / server.APP_FILE).write_text(json.dumps({"port": httpd.server_port, "token": "t0k"}))
        assert server.running_url(data) == f"http://127.0.0.1:{httpd.server_port}/"
        monkeypatch.setattr(server, "STOP_WAIT_SECONDS", 0.5)
        server.stop_platform(data)
        assert stopped.wait(2), "the stop request reached the app"
    finally:
        httpd.shutdown()
        httpd.server_close()
        proxy.close()
    assert proxy.connections == 0


# ---------- no other site can make the app do or send anything ----------


@pytest.mark.parametrize("path", [*PAGE_PATHS, "/api/home", "/api/profile/export", "/api/analytics/token-roadmap", "/api/advisor"])
@pytest.mark.parametrize("site", ["cross-site", "same-site"])
def test_a_request_from_another_site_is_refused(client, path, site):
    answer = client.get(path, headers={"Host": "127.0.0.1:8123", "Sec-Fetch-Site": site})
    assert answer.status_code == 403


@pytest.mark.parametrize("site", ["same-origin", "none", None])
def test_the_apps_own_pages_typed_addresses_and_tools_still_work(client, site):
    headers = {"Host": "127.0.0.1:8123"} | ({"Sec-Fetch-Site": site} if site else {})
    assert client.get("/", headers=headers).status_code == 200
    assert client.get("/api/home", headers=headers).status_code == 200


# ---------- bounded request bodies, plain-text errors ----------


def test_a_huge_body_is_refused_before_it_is_read(client):
    body = json.dumps({"text": "x" * 400_000})
    answer = client.post("/api/score", data=body, content_type="application/json")
    assert answer.status_code == 413
    assert answer.headers["Content-Type"].startswith("text/plain")


def test_deeply_nested_json_is_a_bad_request_not_a_crash(client):
    body = "[" * 50_000 + "]" * 50_000
    answer = client.post("/api/score", data=body, content_type="application/json")
    assert answer.status_code == 400


def test_a_wrong_method_is_a_plain_405(client):
    answer = client.put("/api/score", json={"text": "x"})
    assert answer.status_code == 405
    assert answer.headers["Content-Type"].startswith("text/plain")


# ---------- page scripts run only with the page's own nonce ----------


@pytest.mark.parametrize("path", PAGE_PATHS)
def test_inline_scripts_need_this_responses_nonce(client, path):
    # Each page is read before the next opens: Home streams, and the test client keeps one
    # streamed request open at a time.
    first = client.get(path)
    html = first.get_data(as_text=True)
    second = client.get(path)
    second.get_data()
    policy = first.headers["Content-Security-Policy"]
    script_src = re.search(r"script-src ([^;]+)", policy).group(1)
    assert "'unsafe-inline'" not in script_src
    nonce = re.search(r"'nonce-([^']+)'", script_src).group(1)
    assert nonce not in second.headers["Content-Security-Policy"]  # a new one each time
    for tag in re.findall(r"<script\b[^>]*>", html):
        assert "src=" in tag or f'nonce="{nonce}"' in tag, tag
    assert not re.search(r"<[^>]+\son[a-z]+\s*=", html)  # no inline handlers


# ---------- names from the logs are escaped ----------


def test_a_hostile_project_name_never_reaches_home(folders):
    source, data = folders
    conn = store.connect(data / store.DB_NAME)
    conn.execute(
        "INSERT INTO sessions (session_id, project_key, project_name, cwd) VALUES (?,?,?,?)",
        ("s1", "k", HOSTILE, f"/tmp/{HOSTILE}"),
    )
    conn.execute(
        "INSERT INTO prompts (uuid, session_id, ts, kind, text, own_text) VALUES (?,?,?,?,?,?)",
        ("u1", "s1", "2026-12-07T09:00:00Z", "typed", "made up", "made up"),
    )
    conn.execute(
        """INSERT INTO prompt_scores (uuid, session_id, rules_version, verdict, role, met, score10,
               goal, "where", context, done, example, constraints, plan)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        ("u1", "s1", RULES.version, "hold", "task", 1, 1.4, 1, 0, 0, 0, 0, 0, 0),
    )
    conn.commit()
    conn.close()
    c = create_app(source, data).test_client()
    html = c.get("/").get_data(as_text=True)
    # Home's cards name no project, so the name reaches neither the page nor its data.
    assert 'data-card="score"' in html
    assert HOSTILE not in html and "&lt;img" not in html
    assert "img src" not in c.get("/api/home").get_data(as_text=True)


# ---------- export and view never follow a link ----------


def test_a_linked_snapshot_is_never_exported_or_shown(folders, tmp_path):
    _, data = folders
    outside = tmp_path / "outside.json"
    outside.write_text('{"not": "headroom data"}')
    try:
        (data / "snapshot.json").symlink_to(outside)
    except OSError:
        pytest.skip("this computer does not allow symlinks (Windows without developer mode)")
    assert kept.export(data, "snapshot") is None
    assert kept.view(data, "snapshot") == {"id": "snapshot", "present": False}
    assert outside.exists()


# ---------- the export says what it holds ----------


def test_the_history_row_says_the_copies_are_full_logs():
    about = kept.BY_ID["history"].about
    assert "full" in about and "tool" in about


def test_the_profile_page_warns_the_export_may_hold_secrets(client):
    html = client.get("/profile").get_data(as_text=True)
    assert "may include secrets" in html


def test_an_unreadable_store_is_named_in_the_export_not_dropped_silently(folders):
    _, data = folders
    (data / store.DB_NAME).write_bytes(b"not a database at all" * 100)
    (data / "raw").mkdir()
    (data / "raw" / "a.jsonl").write_text("{}\n")
    found = kept.export(data, "history")
    assert found is not None
    f, _, _ = found
    with zipfile.ZipFile(io.BytesIO(f.read())) as z:
        names = z.namelist()
        assert "history/headroom.db" not in names
        assert "README.txt" in names
        assert "could not copy its store" in z.read("README.txt").decode()
