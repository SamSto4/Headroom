"""Hosting a demo: extra Host names only in demo mode; the default app keeps refusing foreign Hosts."""

import json

import pytest

from headroom.web.app import create_app

SPACE = "my-space.hf.space"


def _client(tmp_path, **kwargs):
    return create_app(None, tmp_path / "data", **kwargs).test_client()


def _get(client, host, path="/api/health", **headers):
    return client.get(path, headers={"Host": host, **headers}).status_code


def test_the_default_app_refuses_foreign_hosts(tmp_path):
    c = _client(tmp_path)
    for host in (SPACE, "evil.example", "0.0.0.0:7860", "127.0.0.1.evil.example"):
        assert _get(c, host) == 403
    assert _get(c, "127.0.0.1:8123") == 200 and _get(c, "localhost") == 200


def test_extra_hosts_do_nothing_unless_demo_mode_is_on(tmp_path):
    c = _client(tmp_path, extra_hosts=("*.hf.space",))
    assert _get(c, SPACE) == 403


def test_a_demo_with_no_extra_hosts_still_refuses_foreign_hosts(tmp_path):
    c = _client(tmp_path, demo=True)
    assert _get(c, SPACE) == 403 and _get(c, "localhost:7860") == 200


@pytest.mark.parametrize(
    ("host", "status"),
    [
        (SPACE, 200),
        ("MY-SPACE.HF.SPACE", 200),
        (f"{SPACE}:7860", 200),
        ("a.b.hf.space", 200),
        ("hf.space", 403),
        ("evil.example", 403),
        (f"{SPACE}.evil.example", 403),
        (f"evil.example#.{SPACE}", 403),
        (f"evil.example/{SPACE}", 403),
        (f"evil.example@{SPACE}", 403),
        (f" {SPACE}", 403),
        ("nothf.space", 403),
        (".hf.space", 403),
        ("127.0.0.1", 200),
    ],
)
def test_a_demo_accepts_exactly_the_named_pattern(tmp_path, host, status):
    c = _client(tmp_path, demo=True, extra_hosts=("*.hf.space",))
    assert _get(c, host) == status


def test_an_exact_extra_host_is_accepted_and_nothing_else(tmp_path):
    c = _client(tmp_path, demo=True, extra_hosts=("demo.example.org",))
    assert _get(c, "demo.example.org") == 200 and _get(c, "other.example.org") == 403


def test_a_bare_wildcard_is_refused_at_start(tmp_path):
    for bad in ("*", "*.", "*.*", "**.hf.space", "hf.*"):
        with pytest.raises(ValueError):
            create_app(None, tmp_path / "d", demo=True, extra_hosts=(bad,))


# ---------- what a hosted demo relaxes, and what stays ----------


def test_a_hosted_demo_accepts_its_own_https_origin_on_posts(tmp_path):
    c = _client(tmp_path, demo=True, extra_hosts=("*.hf.space",))
    body = json.dumps({"text": "Add a search box to src/app.py"})

    def post(origin):
        return c.post("/api/score", data=body, content_type="application/json", headers={"Host": SPACE, "Origin": origin})

    assert post(f"https://{SPACE}").status_code == 200
    assert post("https://evil.example").status_code == 403
    assert post(f"http://{SPACE}").status_code == 200


def test_the_default_app_still_wants_the_http_origin(tmp_path):
    c = _client(tmp_path)
    body = json.dumps({"text": "x"})
    ok = c.post("/api/score", data=body, content_type="application/json", headers={"Origin": "http://localhost"})
    assert ok.status_code == 200
    bad = c.post("/api/score", data=body, content_type="application/json", headers={"Origin": "https://localhost"})
    assert bad.status_code == 403


def test_cross_site_reads_are_refused_by_default_but_allowed_for_the_embedding_page_of_a_hosted_demo(tmp_path):
    default = _client(tmp_path / "a")
    assert default.get("/", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
    hosted = _client(tmp_path / "b", demo=True, extra_hosts=("*.hf.space",))
    assert _get(hosted, SPACE, "/plan", **{"Sec-Fetch-Site": "cross-site"}) == 200
    body = json.dumps({"text": "x"})
    cross_post = hosted.post("/api/score", data=body, content_type="application/json", headers={"Host": SPACE, "Sec-Fetch-Site": "cross-site"})
    assert cross_post.status_code == 403


def test_only_a_hosted_demo_may_be_framed_and_only_by_hugging_face(tmp_path):
    default = _client(tmp_path / "a").get("/").headers["Content-Security-Policy"]
    assert "frame-ancestors 'none'" in default
    local_demo = _client(tmp_path / "b", demo=True).get("/").headers["Content-Security-Policy"]
    assert "frame-ancestors 'none'" in local_demo
    hosted = _client(tmp_path / "c", demo=True, extra_hosts=("*.hf.space",)).get("/", headers={"Host": SPACE})
    csp = hosted.headers["Content-Security-Policy"]
    assert "frame-ancestors https://huggingface.co https://*.huggingface.co" in csp
    assert "default-src 'self'" in csp and "connect-src 'self'" in csp  # nothing else loosened
