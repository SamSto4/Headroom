"""The Advisor page and GET /api/advisor (follows tests/test_profile_page.py). Made-up data."""

from advisor_fixture import use_folders

from headroom.web.app import create_app


def client_for(data):
    return create_app(data.parent / "projects", data).test_client()


def test_the_page_is_in_the_nav_and_loads_its_advice_from_the_api(monkeypatch, tmp_path):
    data = use_folders(monkeypatch, tmp_path, with_store=False)
    page = client_for(data).get("/advisor").get_data(as_text=True)
    assert 'href="/advisor" aria-current="page"' in page
    assert 'fetch("/api/advisor")' in page and 'id="advice-empty"' in page
    home = client_for(data).get("/plan").get_data(as_text=True)
    assert 'href="/advisor"' in home


def test_the_api_on_an_empty_folder_is_the_honest_empty_state(monkeypatch, tmp_path):
    data = use_folders(monkeypatch, tmp_path, with_store=False)
    body = client_for(data).get("/api/advisor").get_json()
    assert body["advice"] == [] and body["enough_data"] is False
    assert "Not enough history yet" in body["note"]


def test_the_api_on_the_fixture_folder_has_each_rule(monkeypatch, tmp_path):
    data = use_folders(monkeypatch, tmp_path)
    r = client_for(data).get("/api/advisor")
    assert r.status_code == 200
    body = r.get_json()
    assert {"missed-context", "heavy-startup", "long-chats"} <= {x["rule_id"] for x in body["advice"]}
    assert all(x["next_step"] and x["why"] and x["headline"] for x in body["advice"])


def test_a_failure_answers_the_no_data_shape_not_a_traceback(monkeypatch, tmp_path):
    data = use_folders(monkeypatch, tmp_path)

    def boom(*_a, **_k):
        raise RuntimeError("made-up failure")

    monkeypatch.setattr("headroom.advisor.inputs.gather", boom)
    body = client_for(data).get("/api/advisor").get_json()
    assert body["status"] == "no data"
    assert "made-up failure" not in str(body)


def test_the_api_goes_through_the_host_check(monkeypatch, tmp_path):
    data = use_folders(monkeypatch, tmp_path, with_store=False)
    c = client_for(data)
    assert c.get("/api/advisor", headers={"Host": "evil.example"}).status_code == 403
    assert c.get("/advisor", headers={"Host": "evil.example"}).status_code == 403


def test_a_failed_save_still_shows_the_advice(monkeypatch, tmp_path):
    """advice.json that cannot be written does not hide the advice."""
    from headroom.advisor import pipeline

    data = use_folders(monkeypatch, tmp_path)

    def full_disk(*_a, **_k):
        raise OSError("disk full")

    monkeypatch.setattr(pipeline, "persist", full_disk)
    body = client_for(data).get("/api/advisor").get_json()
    assert body["advice"] and not (data / "advice.json").exists()


def test_every_class_the_advisor_page_sets_has_a_rule(monkeypatch, tmp_path):
    """The Advisor page keeps its look: each class in its markup and in its script's el(tag, "class")
    calls has at least one rule in the one stylesheet."""
    import re
    from pathlib import Path

    template = (Path(__file__).parents[1] / "src/headroom/web/templates/advisor.html").read_text()
    given = r'class="([^"]*)"|\bel\(\s*"\w+"\s*,\s*"([^"]*)"'
    classes = {c for groups in re.findall(given, template) for g in groups for c in g.split()}
    assert {"card", "grid", "lead", "empty-state"} <= classes
    data = use_folders(monkeypatch, tmp_path, with_store=False)
    css = client_for(data).get("/static/headroom.css").get_data(as_text=True)
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    selectors = " ".join(re.findall(r"([^{}]+)\{", css))
    missing = sorted(c for c in classes if not re.search(rf"(?<![\w-])\.{re.escape(c)}(?![\w-])", selectors))
    assert not missing, missing
