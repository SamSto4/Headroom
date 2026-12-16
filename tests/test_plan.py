"""Plan and write (TASK.md step 4): the 7-step builder, its live score from the rubric engine
through `/api/score`, and the latest prompts kept in the data folder."""

import json
import re
import stat
import sys
from pathlib import Path

import pytest

from headroom.rubric import RULES, engine
from headroom.web import saved
from headroom.web.app import create_app
from headroom.web.steps import STEPS

GOLDEN = [json.loads(line) for line in (Path(__file__).parent / "fixtures" / "golden_prompts.jsonl").open()]

# "Let's make a web page." is 1/7; the improved version covers all seven
# (tagline, three feature cards and an install button, works on a phone, looks like a pasted
# screenshot, plain HTML and CSS only, list the steps first). One line per builder step.
WEB_PAGE = {
    "goal": "Let's make a web page.",
    "where": "Put it in site/index.html.",
    "context": "Right now the bakery has no website, and customers phone us for the opening hours.",
    "done": "Done when it shows a tagline, three feature cards and an install button, and works on a phone.",
    "example": "It should look like the screenshot I pasted.",
    "constraints": "Use only plain HTML and CSS; don't add any packages.",
    "plan": "First list the steps, then wait for my OK before building.",
}


@pytest.fixture
def data(tmp_path):
    return tmp_path / "data"


@pytest.fixture
def client(tmp_path, data):
    (tmp_path / "projects").mkdir()
    return create_app(tmp_path / "projects", data).test_client()


def score(client, text):
    answer = client.post("/api/score", json={"text": text})
    assert answer.status_code == 200
    return answer.get_json()


# ---------- the live score ----------


def test_the_score_rises_step_by_step_on_the_web_page_example(client):
    assert [s.point for s in STEPS] == list(WEB_PAGE) == list(RULES.points)
    seen = []
    for n, step in enumerate(STEPS, start=1):
        text = "\n\n".join(WEB_PAGE[s.point] for s in STEPS[:n])  # as the page joins the steps
        s = score(client, text)
        # One meaning for the page (scoring v5): a point is lit when it has a bar. The
        # bare first step ("Let's make a web page.") has none, so it starts at 0 of 7, unlit;
        # the second step makes the goal specific, and from then on each step adds its own point.
        assert s["met"] == (0 if n == 1 else n), (step.point, s["missing"])
        assert s["points"][step.point]["met"] == (n > 1), step.point
        assert all(r["met"] == (r["bars"] > 0) for r in s["points"].values())
        seen.append(s["score10"])
    # Scoring v5: the bare first step has no bar (0); all seven covered is 8.4 or
    # more, and not 10, since most steps give one or two details of their point, not five. 9.1 since
    # the labelled examples: who it is for (customers) and a count of parts (three feature
    # cards) are details too.
    assert seen[0] == 0.0 and seen[-1] == 9.1
    assert seen == sorted(seen) and len(set(seen)) == 7
    assert s["missing"] == []


def test_the_vision_example_scores_as_the_golden_set_says(client):
    case = next(c for c in GOLDEN if c["id"] == "bad-web-page")
    s = score(client, case["prompt"])
    # The label counts Goal as met (1 of 7, score_10 1.4: the verdict's count). Scoring v5 gives
    # the bare request no bar, so the page shows 0 of 7, Goal unlit and asked for.
    assert case["expected"]["met"] == 1 and case["expected"]["score_10"] == 1.4
    assert s["met"] == 0 and s["score10"] == 0.0
    assert {p: r["met"] for p, r in s["points"].items()} == {**case["expected"]["points"], "goal": False}
    # The engine names missing points in the mod's priority order; the golden set in rubric order.
    assert sorted(s["missing"]) == sorted([RULES.labels["goal"], *case["expected"]["missing"]])


@pytest.mark.parametrize("case", GOLDEN, ids=[c["id"] for c in GOLDEN])
def test_the_page_and_the_rubric_engine_agree_on_the_golden_set(client, case):
    s, e = score(client, case["prompt"]), engine.score(case["prompt"])
    assert s["met"] == e.covered
    assert s["score10"] == e.score10
    assert {p: r["met"] for p, r in s["points"].items()} == {p: e.points[p].bars > 0 for p in RULES.points}
    assert {p: r["bars"] for p, r in s["points"].items()} == {p: e.points[p].bars for p in RULES.points}
    assert s["missing"] == [RULES.labels[p] for p in e.missing]
    assert s["rules_version"] == RULES.version


def test_an_empty_draft_scores_nothing(client):
    s = score(client, "")
    assert s["met"] == 0 and s["score10"] == 0.0


# ---------- the route only takes JSON from this app's own page ----------


def test_the_score_route_refuses_what_it_should(client):
    assert client.post("/api/score", data="text=hi", content_type="application/x-www-form-urlencoded").status_code == 415
    assert client.post("/api/score", json={"words": "hi"}).status_code == 400
    assert client.post("/api/score", json={"text": 5}).status_code == 400
    assert client.post("/api/score", json={"text": "x" * (saved.MAX_CHARS + 1)}).status_code == 400
    assert client.post("/api/score", json={"text": "hi"}, headers={"Origin": "http://evil.example"}).status_code == 403
    assert client.post("/api/score", json={"text": "hi"}, headers={"Origin": "http://localhost"}).status_code == 200
    assert client.post("/api/score", json={"text": "hi"}, headers={"Host": "evil.example"}).status_code == 403
    assert client.get("/api/score").status_code == 405


# ---------- the page ----------


def test_the_page_has_the_seven_steps_in_rubric_order(client):
    html = client.get("/plan").get_data(as_text=True)
    assert re.findall(r'id="step-(\w+)"', html) == list(RULES.points)
    # The new look: a closed step is one line, its number and its name.
    assert re.findall(r'<span class="step-num"><span class="visually-hidden">Step </span>(\d)</span>', html) == [
        str(n) for n in range(1, 8)
    ]
    assert "Goal: what do I actually want?" in html
    assert "Plan: in what order, and when do I want to check in?" in html
    for s in STEPS:
        assert f'<textarea id="in-{s.point}"' in html
        assert s.check.replace('"', "&#34;").replace("'", "&#39;") in html
    assert len(re.findall(r'class="cell[^"]*" data-point=', html)) == 7
    assert 'data-score>0.0<' in html
    assert "show up here" in html  # no saved prompts yet


def test_every_home_link_has_its_step(client):
    html = client.get("/plan").get_data(as_text=True)
    for point in RULES.points:
        assert f'id="step-{point}"' in html  # Home links to /plan#step-<point>


# ---------- the latest prompts, kept in the data folder ----------


def test_saving_keeps_the_prompt_with_its_engine_score_in_the_data_folder(client, data):
    full = "\n\n".join(WEB_PAGE.values())
    answer = client.post("/api/prompts", json={"text": full})
    assert answer.status_code == 200
    (entry,) = answer.get_json()
    assert entry["text"] == full and entry["score10"] == 9.1 and entry["met"] == 7
    path = data / saved.PROMPTS_FILE
    assert json.loads(path.read_text(encoding="utf-8"))[0]["text"] == full
    if sys.platform != "win32":  # Windows has no POSIX modes
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert client.get("/api/prompts").get_json() == [entry]
    html = client.get("/plan").get_data(as_text=True)
    assert "9.1/10" in html and "site/index.html" in html


def test_a_saved_prompt_keeps_its_rules_version_and_older_scores_are_redone(client, data):
    """Scoring v5: a prompt saved under older rules is scored again when read, so the
    page never shows a version 4 score next to version 5 ones."""
    text = "\n\n".join(WEB_PAGE.values())
    (entry,) = client.post("/api/prompts", json={"text": text}).get_json()
    assert entry["rules_version"] == RULES.version
    path = data / saved.PROMPTS_FILE
    old = [{"text": text, "score10": 10.0, "met": 7, "saved_at": "2026-12-07T10:00:00Z"},
           {"text": "Let's make a web page.", "score10": 1.4, "met": 1, "saved_at": "2026-12-07T09:00:00Z",
            "rules_version": 4}]
    path.write_text(json.dumps(old))
    loaded = client.get("/api/prompts").get_json()
    assert [(e["score10"], e["met"], e["rules_version"]) for e in loaded] == [(9.1, 7, RULES.version), (0.0, 0, RULES.version)]
    assert [e["saved_at"] for e in loaded] == [o["saved_at"] for o in old]


def test_newest_first_no_repeats_and_at_most_ten(client):
    for n in range(12):
        client.post("/api/prompts", json={"text": f"add test {n} to src/app.py"})
    client.post("/api/prompts", json={"text": "add test 5 to src/app.py"})
    texts = [e["text"] for e in client.get("/api/prompts").get_json()]
    assert len(texts) == saved.MAX_PROMPTS
    assert texts[0] == "add test 5 to src/app.py" and texts.count("add test 5 to src/app.py") == 1
    assert texts[1] == "add test 11 to src/app.py"


def test_an_empty_prompt_is_not_saved(client, data):
    assert client.post("/api/prompts", json={"text": "   "}).status_code == 400
    assert not (data / saved.PROMPTS_FILE).exists()


def test_a_saved_prompt_is_escaped_on_the_page(client):
    client.post("/api/prompts", json={"text": "make <script>alert(1)</script> in a.html"})
    html = client.get("/plan").get_data(as_text=True)
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html


def test_a_damaged_prompts_file_reads_as_none_yet(client, data):
    data.mkdir(parents=True)
    (data / saved.PROMPTS_FILE).write_text("{not json")
    assert client.get("/api/prompts").get_json() == []
    assert client.get("/plan").status_code == 200
    (data / saved.PROMPTS_FILE).write_text(json.dumps([{"text": 3}, "x", {"text": "ok", "score10": 1.4}]))
    assert [e["text"] for e in saved.load_prompts(data)] == ["ok"]
    assert saved.delete_prompts(data) is True and saved.delete_prompts(data) is False


# ---------- one step at a time, a pasted draft, a clear meter ----------


def test_one_step_is_open_at_a_time_and_each_folds_from_its_own_button(client):
    html = client.get("/plan").get_data(as_text=True)
    toggles = re.findall(r'<button class="step-toggle" type="button" aria-expanded="(true|false)" aria-controls="body-(\w+)"', html)
    assert [point for _, point in toggles] == list(RULES.points)
    # Step 1 starts open; the others start folded.
    assert [open_ for open_, _ in toggles] == ["true"] + ["false"] * 6
    for point in RULES.points:
        assert f'id="body-{point}"' in html
    assert len(re.findall(r'id="body-\w+" class="step-body" hidden', html)) == 6
    # Every field stays in the form when folded, named by its step's title.
    assert len(re.findall(r'<textarea id="in-\w+" name="\w+" aria-labelledby="title-\w+"', html)) == 7


def test_a_prompt_you_already_have_can_start_the_build(client):
    html = client.get("/plan").get_data(as_text=True)
    form = html[html.index('id="builder"'):html.index("</form>")]
    # The draft is inside the builder's form, before the steps, so it leads the prompt.
    assert '<textarea id="draft" name="draft"' in form
    assert form.index('id="draft"') < form.index('id="step-goal"')
    assert 'id="missing"' in form  # opens the first step the draft still misses


def test_the_meter_numbers_its_seven_cells_like_the_steps(client):
    html = client.get("/plan").get_data(as_text=True)
    cells = re.findall(r'<span class="cell[^"]*" data-point="(\w+)" title="([^"]+)">(\d)</span>', html)
    assert [p for p, _, _ in cells] == list(RULES.points)
    assert [n for _, _, n in cells] == [str(n) for n in range(1, 8)]
    assert [t for _, t, _ in cells] == [f"Step {n}: {RULES.labels[p]}" for n, p in enumerate(RULES.points, 1)]


def test_under_the_score_a_checklist_line_per_step_says_what_it_needs(client):
    import html as htmllib

    page = client.get("/plan").get_data(as_text=True)
    panel = page[page.index('id="score-title"'):page.index('id="next"')]
    items = re.findall(r'<li class="check-item" data-point="(\w+)">(.*?)</li>', panel, re.S)
    assert [p for p, _ in items] == list(RULES.points) == [s.point for s in STEPS]
    for (point, body), step in zip(items, STEPS):
        assert f'data-open="step-{point}"' in body  # a line opens its own step
        assert htmllib.unescape(body).count(step.check) == 1  # the step's own check, in its words
        assert 'class="checkbox-fill"' in body and 'class="success-ripple"' in body
        assert "checked" not in body  # nothing is ticked before there is a prompt
    assert panel.index('id="cells"') < panel.index('id="checklist"')  # under the score


def test_the_checklist_ticks_from_the_engine_score_not_from_clicks(client):
    page = client.get("/plan").get_data(as_text=True)
    assert 'item.classList.toggle("checked", met)' in page
    assert 'type="checkbox"' not in page  # no box the user can tick by hand
    css = (Path(__file__).parents[1] / "src/headroom/web/static/headroom.css").read_text(encoding="utf-8")
    assert ".checked .success-ripple" in css and "prefers-reduced-motion: no-preference" in css


def _evidence_lines(script, values):
    """Runs the page's own `evidenceLine` on each value in node; None if node is not installed."""
    import shutil
    import subprocess

    body = re.search(r"function evidenceLine\(evidence\) \{.*?\n\}", script, re.S)
    assert body, "a ticked line's text comes from one small function"
    node = shutil.which("node")
    if node is None:
        return None
    out = subprocess.run([node, "-e", body.group() + f"\nconsole.log(JSON.stringify({json.dumps(values)}.map(evidenceLine)))"],
                         capture_output=True, text=True, encoding="utf-8", check=True, timeout=30).stdout
    return json.loads(out)


def test_a_ticked_checklist_line_shows_what_matched_and_an_unticked_one_shows_nothing(client):
    """Every point shows its evidence: a ticked line says
    what the rubric engine matched, as the open step does; an unticked line looks as before."""
    text = "make the login page better"
    s, own = score(client, text), engine.score(text)
    assert s["points"]["where"]["met"] and s["points"]["where"]["evidence"] == own.points["where"].evidence != ""
    for point, r in s["points"].items():
        assert r["evidence"] == (own.points[point].evidence if r["met"] else "")
    page = client.get("/plan").get_data(as_text=True)
    script = page[page.index("<script"):]
    checklist = script[script.index("checks.forEach"):]
    checklist = checklist[:checklist.index("\n  });")]
    assert "evidenceLine(" in checklist and "textContent" in checklist  # set as text, never markup
    for sink in ("innerHTML", "outerHTML", "insertAdjacentHTML"):
        assert sink not in script, sink
    assert 'data-done' in checklist and '"Done."' in checklist  # the screen reader's word stays
    assert "data-evidence" not in page[:page.index("<script")]  # unticked lines are as before
    long_path = "src/" + "very-long-folder-name/" * 6 + "page.tsx"
    values = [r["evidence"] if r["met"] else "" for r in s["points"].values()] + [long_path]
    lines = _evidence_lines(script, values)
    if lines is None:
        pytest.skip("node is not installed; the source checks above still ran")
    shown = dict(zip(s["points"], lines))
    assert shown["where"] == f'In the prompt: "{own.points["where"].evidence}".'
    assert shown["goal"] == f'In the prompt: "{own.points["goal"].evidence}".'
    assert all(shown[p] == "" for p, r in s["points"].items() if not r["met"])
    cut = lines[-1][len('In the prompt: "'):-len('".')]
    assert cut.endswith("…") and len(cut) <= 60 and long_path.startswith(cut[:-1])


def test_the_title_is_the_site_maps(client):
    html = client.get("/plan").get_data(as_text=True)
    # The site map's modest title: a heading, no full stop, no Display hero.
    assert re.search(r'<h1 class="plan-title">Write the prompt Claude (?:doesn&#39;t|doesn\'t) have to guess</h1>', html)


# ---------- the new look: the site map's split screen in the design system ----------

CSS = Path(__file__).parents[1] / "src/headroom/web/static/headroom.css"


def _plan_css():
    css = CSS.read_text(encoding="utf-8")
    start = css.index("/* ---------- Plan and write ---------- */")
    end = css.find("/* ---------- ", start + 1)
    return css[start:end if end != -1 else None]


def test_plan_and_write_is_a_split_screen_with_one_primary_button(client):
    html = client.get("/plan").get_data(as_text=True)
    assert "<title>Plan and write · Headroom</title>" in html
    assert 'class="plan-layout"' in html and 'class="plan-steps"' in html and 'class="plan-score"' in html
    # Copy is the one Blue button on the page; Save and every other button are secondary.
    assert len(re.findall(r'class="plan-btn plan-btn-primary', html)) == 1
    assert re.search(r'<button class="plan-btn plan-btn-primary" id="copy"', html)
    assert re.search(r'<button class="plan-btn plan-btn-secondary" id="save"', html)
    assert "plan-btn-primary" not in html[html.index("<script"):]  # saved prompts' Copy stays secondary
    # The point bars run from 0 to the rules' most bars, which the script reads from data-max.
    assert f'id="cells" data-max="{RULES.bars.max}"' in html


def test_the_score_panel_stays_in_view_beside_the_steps_and_follows_them_on_a_narrow_screen(client):
    css = _plan_css()
    layout = re.search(r"\n\.plan-layout \{([^}]*)\}", css).group(1)
    assert "grid-template-columns: repeat(3, minmax(0, 1fr))" in layout
    assert re.search(r"\n\.plan-steps \{[^}]*grid-column: span 2", css)
    score = re.search(r"\n\.plan-score \{([^}]*)\}", css).group(1)
    assert "position: sticky" in score and "top: 24px" in score
    # Copy and Save stay at the panel's foot while the panel scrolls inside itself.
    assert "position: sticky" in re.search(r"\n\.plan-panel-actions \{([^}]*)\}", css).group(1)
    # No visual reordering. Under 1024 the page is one column in DOM order,
    # steps then the score panel, so Tab order matches the screen (as on Home).
    assert not re.search(r"\border\s*:", css)
    narrow = css[css.index("@media (max-width: 1023px)"):]
    assert ".plan-layout { grid-template-columns: minmax(0, 1fr); }" in narrow
    assert "position: static" in narrow
    # The panel scrolls inside itself on desktop, so it can take focus; it shows the Blue ring.
    assert re.search(r"\.plan-score:focus-visible \{[^}]*outline: var\(--focus-ring\)", css)
    assert ".plan-panel-actions { position: static" in narrow


def test_the_point_bars_and_ticks_use_the_design_systems_colours():
    css = _plan_css()
    assert re.search(r"\.cell::before \{[^}]*background: var\(--sunken\)", css)
    assert re.search(r"\.cell::after \{[^}]*background: var\(--data-1\)", css)
    assert re.search(r"\.checkbox-fill \{[^}]*background: var\(--blue\)", css)
    assert "font-size: 16px" in re.search(r"\n\.plan-field \{([^}]*)\}", css).group(1)
    # The saved prompt's score is the design system's neutral Tag: Inter 600 13/18 on Sunken.
    tag = re.search(r"\n\.plan-tag \{([^}]*)\}", css).group(1)
    assert "font: 600 13px/18px var(--font-text)" in tag and "background: var(--sunken)" in tag


def test_the_page_uses_no_old_look():
    """The old look is gone from Plan's markup, script and CSS: no pill buttons, pills, dashed
    boxes, ticks meter or tiles, and none of the old token names."""
    template = (Path(__file__).parents[1] / "src/headroom/web/templates/plan.html").read_text(encoding="utf-8")
    # Every class the markup and the script give, in class="..." and className = "...".
    used = {c for group in re.findall(r'class(?:Name)?\s*=\s*"([^"]*)"', template) for c in group.split()}
    old = {"button", "outline", "pill", "big-number", "page-head", "lead", "prompt-box", "label", "small",
           "muted", "tile", "box", "small-card", "section", "stack", "actions", "latest-meta", "draft-card",
           "score-panel", "builder", "steps", "tick"}
    assert used and not used & old, used & old
    css = _plan_css()
    for alias in ("--accent", "--ground", "--muted", "--card2", "--cool", "--new", "--line)", "--line,",
                  "--focus)", "--font-sans", "dashed", "repeating-linear-gradient", "#"):
        assert alias not in css, alias


# ---------- the same number as the mod: weighted for the person's level ----------
# The mod shows engine.level_score(own score, level), with the level the first-run tour saved in
# profile.json in the data folder (mod/hooks/profile.ts). The page must show the same number.

FULL = " ".join(WEB_PAGE.values())


def _level(data, text):
    data.mkdir(parents=True, exist_ok=True)
    (data / "profile.json").write_text(text)


@pytest.mark.parametrize("level", [1, 2, 3, 4])
def test_the_live_score_is_weighted_for_the_level_like_the_mod(client, data, level):
    _level(data, json.dumps({"level": level, "set": "2026-12-09"}))
    own = engine.score(FULL).score10
    body = client.post("/api/score", json={"text": FULL}).get_json()
    assert body["score10"] == engine.level_score(own, level)
    assert body["own_score10"] == own and body["level"] == level


@pytest.mark.parametrize("text", ["", "not json", '{"level": 7}', '{"level": "2"}', "[1]", "x" * 5000])
def test_no_usable_level_shows_the_prompts_own_score_like_the_mod(client, data, text):
    _level(data, text)
    body = client.post("/api/score", json={"text": FULL}).get_json()
    assert body["score10"] == engine.score(FULL).score10 and body["level"] is None


def test_no_profile_file_shows_the_own_score(client):
    body = client.post("/api/score", json={"text": FULL}).get_json()
    assert body["score10"] == engine.score(FULL).score10 and body["level"] is None


def test_saved_prompts_keep_their_own_score_and_show_the_weighted_one(client, data):
    _level(data, '{"level": 1}')
    own = engine.score(FULL).score10
    shown = client.post("/api/prompts", json={"text": FULL}).get_json()[0]
    assert shown["score10"] == engine.level_score(own, 1)
    assert json.loads((data / saved.PROMPTS_FILE).read_text(encoding="utf-8"))[0]["score10"] == own  # stored unweighted, like the mod's log
    assert client.get("/api/prompts").get_json()[0]["score10"] == engine.level_score(own, 1)
    html = client.get("/plan").get_data(as_text=True)
    assert f"{engine.level_score(own, 1)}/10" in html


def test_the_page_says_the_score_is_weighted_for_the_level(client, data):
    assert "weighted for the level" not in client.get("/plan").get_data(as_text=True)
    _level(data, '{"level": 1}')
    assert "weighted for the level" in client.get("/plan").get_data(as_text=True)


def _mod_leveled():
    """The mod's own level cases (mod/hooks/golden-cases.ts LEVELED): its levels.test.ts checks that
    the mod shows exactly `shown` for each prompt at each level."""
    ts = (Path(__file__).parents[1] / "mod" / "hooks" / "golden-cases.ts").read_text(encoding="utf-8")
    body = ts.split("export const LEVELED: LeveledCase[] = ", 1)[1]
    return [c for c in json.JSONDecoder().raw_decode(body)[0] if c["shown"] is not None]


def test_the_page_shows_the_number_the_mod_shows_for_every_level_case(client, data):
    cases = _mod_leveled()
    assert len(cases) >= 20
    for case in cases:
        if case["level"] is None:
            (data / "profile.json").unlink(missing_ok=True)
        else:
            _level(data, json.dumps({"level": case["level"]}))
        body = client.post("/api/score", json={"text": case["prompt"]}).get_json()
        assert body["score10"] == case["shown"], (case["id"], case["level"])
