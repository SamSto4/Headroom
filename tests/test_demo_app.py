"""Demo mode in the Flask app: the banner, AI features off, nothing that changes data, the rate limit."""

import json

import pytest

from headroom import demo as demo_mod
from headroom.demo import build
from headroom.web.app import PAGES, create_app

PAGE_PATHS = [address for _, address, _ in PAGES]
BANNER = "Demo: made-up data"


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    return build.build(tmp_path_factory.mktemp("demo-app") / "demo")


@pytest.fixture
def client(made, monkeypatch):
    with build.environment(made):
        yield create_app(made.source, made.data, demo=True).test_client()


@pytest.fixture
def normal(tmp_path):
    return create_app(None, tmp_path / "normal-data").test_client()


def _post(client, url, body, **headers):
    return client.post(url, data=json.dumps(body), content_type="application/json", headers=headers)


# ---------- banner and notes ----------


@pytest.mark.parametrize("path", PAGE_PATHS)
def test_every_page_carries_the_demo_banner(client, path):
    html = client.get(path).get_data(as_text=True)
    assert BANNER in html
    assert 'role="status"' in html.split(BANNER)[0].rsplit("<", 1)[1] or "demo-banner" in html


@pytest.mark.parametrize("path", PAGE_PATHS)
def test_a_normal_app_has_no_banner(normal, path):
    html = normal.get(path).get_data(as_text=True)
    assert BANNER not in html and "demo-banner" not in html


def test_the_footer_does_not_claim_the_visitors_own_files_are_read(client):
    html = client.get("/").get_data(as_text=True)
    assert "Everything here comes from files on this computer" not in html


def test_plan_and_advisor_say_the_ai_features_are_off(client, normal):
    for path in ("/plan", "/advisor"):
        assert "AI features are off in the demo" in client.get(path).get_data(as_text=True)
        assert "AI features are off in the demo" not in normal.get(path).get_data(as_text=True)


def test_the_ai_gate_follows_the_environment(monkeypatch):
    monkeypatch.delenv("HEADROOM_DEMO", raising=False)
    assert demo_mod.ai_allowed() is True and demo_mod.enabled() is False
    for value in ("1", "true", "YES", "on"):
        monkeypatch.setenv("HEADROOM_DEMO", value)
        assert demo_mod.enabled() is True and demo_mod.ai_allowed() is False
    for value in ("", "0", "no", "off"):
        monkeypatch.setenv("HEADROOM_DEMO", value)
        assert demo_mod.enabled() is False


# ---------- real data cannot be touched ----------


def test_profile_buttons_that_touch_data_are_disabled(client):
    html = client.get("/profile").get_data(as_text=True)
    assert 'href="/api/profile/export' not in html
    for button_id in ("delete-all",):
        tag = html.split(f'id="{button_id}"')[1].split(">")[0]
        assert "disabled" in tag
    assert 'data-act="delete"' not in html.replace('data-act="delete" disabled', "")
    assert "demo" in html.lower()


@pytest.mark.parametrize(
    ("method", "url", "body"),
    [
        ("post", "/api/profile/delete", {"kind": "everything", "confirm": "delete everything"}),
        ("post", "/api/profile/details", {"name": "x"}),
        ("post", "/api/profile/collecting", {"paused": True}),
        ("post", "/api/prompts", {"text": "save me"}),
        ("get", "/api/profile/export", None),
        ("get", "/api/profile/export?kind=prompts", None),
    ],
)
def test_changes_and_downloads_are_refused_in_demo(client, made, method, url, body):
    before = sorted(p.name for p in made.data.rglob("*"))
    response = _post(client, url, body) if method == "post" else client.get(url)
    assert response.status_code == 403
    assert sorted(p.name for p in made.data.rglob("*")) == before


def test_live_score_still_works_because_it_stores_nothing(client):
    response = _post(client, "/api/score", {"text": "Add a search box to src/app.py so users can filter notes."})
    assert response.status_code == 200 and "score10" in response.get_json()


def test_the_stop_route_does_not_exist_in_demo(client):
    assert client.post("/api/stop", headers={"X-Headroom-Token": "x"}).status_code == 404


def test_a_normal_app_still_deletes_and_saves(normal):
    assert _post(normal, "/api/prompts", {"text": "Add a search box to src/app.py"}).status_code == 200
    assert _post(normal, "/api/profile/collecting", {"paused": True}).status_code == 200


# ---------- pages show data ----------


def test_the_demo_pages_and_data_routes_answer_with_data(client):
    home = client.get("/api/home").get_json()
    assert home.get("status") != "no data"
    assert client.get("/analytics").status_code == 200
    advice = client.get("/api/advisor").get_json()
    assert advice and advice.get("status") != "no data"
    assert client.get("/api/profile").status_code == 200


# ---------- rate limit ----------


def test_api_calls_are_limited_per_address_pages_are_not(made):
    app = create_app(made.source, made.data, demo=True, rate_limit=(3, 60.0))
    c = app.test_client()
    first = [c.get("/api/health", environ_overrides={"REMOTE_ADDR": "198.51.100.1"}).status_code for _ in range(5)]
    assert first == [200, 200, 200, 429, 429]
    other = c.get("/api/health", environ_overrides={"REMOTE_ADDR": "198.51.100.2"})
    assert other.status_code == 200  # a different visitor has their own allowance
    assert c.get("/plan", environ_overrides={"REMOTE_ADDR": "198.51.100.1"}).status_code == 200


def test_a_forged_forwarding_header_does_not_dodge_the_limit_by_default(made):
    c = create_app(made.source, made.data, demo=True, rate_limit=(2, 60.0)).test_client()
    codes = [
        c.get("/api/health", headers={"X-Forwarded-For": f"203.0.113.{i}"}, environ_overrides={"REMOTE_ADDR": "198.51.100.9"}).status_code
        for i in range(4)
    ]
    assert codes == [200, 200, 429, 429]


def test_behind_a_proxy_the_address_the_proxy_appended_is_the_visitor(made):
    app = create_app(made.source, made.data, demo=True, rate_limit=(1, 60.0), behind_proxy=True)
    c = app.test_client()

    def hit(forwarded):
        return c.get("/api/health", headers={"X-Forwarded-For": forwarded}, environ_overrides={"REMOTE_ADDR": "10.0.0.1"}).status_code

    assert hit("1.1.1.1, 203.0.113.5") == 200
    assert hit("9.9.9.9, 203.0.113.5") == 429  # the left part is the visitor's own claim: ignored
    assert hit("1.1.1.1, 203.0.113.6") == 200


def test_the_limiter_forgets_and_does_not_grow_forever():
    from headroom.demo.ratelimit import RateLimiter

    now = [0.0]
    limiter = RateLimiter(2, 10.0, clock=lambda: now[0], max_keys=50)
    assert [limiter.allow("a") for _ in range(3)] == [True, True, False]
    now[0] = 11.0
    assert limiter.allow("a") is True
    for i in range(500):
        limiter.allow(f"k{i}")
    assert len(limiter) <= 50


def test_a_normal_app_has_no_rate_limit(normal):
    assert all(normal.get("/api/health").status_code == 200 for _ in range(300))
