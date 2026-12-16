"""Keyboard and phone: every page
starts with a skip link to `<main id="main">`, shown only on focus; under 640 px the nav keeps one
row; the Analytics view toggles get a 32 px hit area at 600 px and under; reduced motion is still
handled. Pages are rendered empty, with the made-up store from test_web and in demo mode."""

import re
from importlib import resources
from pathlib import Path

import pytest
from test_web import _store

from headroom.demo import build
from headroom.web.app import PAGES, create_app

PAGE_PATHS = [address for _, address, _ in PAGES]
CSS = Path(str(resources.files("headroom.web") / "static" / "headroom.css")).read_text()
# The first thing Tab can reach: a link, a form control, or anything with a tabindex of 0 or more.
FOCUSABLE = re.compile(
    r"<a\b[^>]*\bhref=|<(button|input|select|textarea|summary)\b|<[a-z]+\b[^>]*\btabindex=\"(?!-)",
    re.IGNORECASE,
)


def _pages(client):
    pages = {}
    for path in PAGE_PATHS:
        page = client.get(path)
        assert page.status_code == 200, path
        pages[path] = page.get_data(as_text=True)
    return pages


@pytest.fixture(scope="module")
def demo_made(tmp_path_factory):
    return build.build(tmp_path_factory.mktemp("keys-demo") / "demo")


@pytest.fixture
def all_pages(tmp_path, demo_made):
    empty_source, empty_data = tmp_path / "empty" / "projects", tmp_path / "empty" / "data"
    empty_source.mkdir(parents=True)
    source, data = tmp_path / "fixture" / "projects", tmp_path / "fixture" / "data"
    source.mkdir(parents=True)
    _store(data).close()
    with build.environment(demo_made):
        demo = _pages(create_app(demo_made.source, demo_made.data, demo=True).test_client())
    return {
        "empty": _pages(create_app(empty_source, empty_data).test_client()),
        "fixture": _pages(create_app(source, data).test_client()),
        "demo": demo,
    }


def _media_blocks(query: str) -> str:
    """The bodies of every `@media <query>` block in the stylesheet, joined."""
    out, i = [], 0
    while (start := CSS.find(f"@media {query}", i)) >= 0:
        j = CSS.index("{", start) + 1
        depth = 1
        while depth:
            depth += {"{": 1, "}": -1}.get(CSS[j], 0)
            j += 1
        out.append(CSS[start:j])
        i = j
    return "\n".join(out)


def test_the_skip_link_is_the_first_thing_tab_reaches(all_pages):
    for state, pages in all_pages.items():
        for path, html in pages.items():
            body = html.split("<body", 1)[1]
            first = FOCUSABLE.search(body)
            assert first, f"{state} {path}"
            tag = body[first.start():body.index(">", first.start()) + 1]
            assert 'class="skip-link' in tag and 'href="#main"' in tag, f"{state} {path}: {tag}"
            assert "visually-hidden" in tag, f"{state} {path}: hidden until it has focus"


def test_every_page_has_a_main_the_skip_link_can_focus(all_pages):
    for state, pages in all_pages.items():
        for path, html in pages.items():
            mains = re.findall(r"<main\b[^>]*>", html)
            assert len(mains) == 1, f"{state} {path}"
            assert 'id="main"' in mains[0] and 'tabindex="-1"' in mains[0], f"{state} {path}: {mains[0]}"
            assert html.count('id="main"') == 1, f"{state} {path}"


def test_the_skip_link_shows_only_on_focus():
    assert re.search(r"\.skip-link\b[^{]*\{[^}]*position:\s*absolute", CSS)
    assert re.search(r"\.skip-link:focus\b[^{]*\{[^}]*clip:\s*auto", CSS), "hidden until focused, then shown"


def test_reduced_motion_is_still_handled():
    assert "prefers-reduced-motion: reduce" in CSS
    assert "prefers-reduced-motion: no-preference" in CSS


def test_the_nav_keeps_one_row_on_a_phone():
    phone = _media_blocks("(max-width: 639px)")
    assert re.search(r"\.site-nav\s*\{[^}]*flex-wrap:\s*nowrap", phone)
    assert re.search(r"\.site-nav\s*\{[^}]*overflow-x:\s*auto", phone), "scrolls sideways when it can't fit"


def test_the_view_toggles_are_32px_tall_at_600px_and_under():
    small = _media_blocks("(max-width: 600px)")
    assert re.search(r"\.an-view\s*\{[^}]*min-height:\s*32px", small)


def test_a_click_on_the_pops_own_text_does_not_close_it(all_pages):
    """`<main tabindex="-1">` (the skip link's target) takes focus when a click lands on text. The
    Analytics pop-ups close when focus leaves them, so landing on `main` must count as staying, as
    landing nowhere does; otherwise a click on the pop's padding, or any option in Safari, closes it
    first. Runs the page's own `leavesPop` in node."""
    import json
    import shutil
    import subprocess

    page = all_pages["empty"]["/analytics"]
    handler = re.search(r"const leavesPop = .*?;\n", page, re.S)
    assert handler, "the pop-ups decide 'focus left' in one small function"
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    script = handler.group() + """
const inside = { id: "inside" }, button = { id: "pill" };
const pop = { contains: (x) => x === inside }, pill = { contains: (x) => x === button };
const cases = { nowhere: null, main: { id: "main" }, inside, button, elsewhere: { id: "other" } };
console.log(JSON.stringify(Object.fromEntries(Object.entries(cases).map(([k, v]) => [k, leavesPop(v, pill, pop)]))));
"""
    out = subprocess.run([node, "-e", script], capture_output=True, text=True, check=True, timeout=30).stdout
    assert json.loads(out) == {"nowhere": False, "main": False, "inside": False, "button": False, "elsewhere": True}
