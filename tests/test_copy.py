"""The word guide (docs/copy.md) holds on every page: one word per idea ("chat",
"prompt", "task"; never "session"), privacy said once (in Profile's data section), and no filler in
headings. Pages are rendered with the made-up store from test_web, with an empty data folder and in
demo mode; the scripts' sentences are read from the component files and each template's inline
script.

`visible_text` and `sentences_in_js` are shared with the advice-card tests."""

import html as html_lib
import re
import shutil
import subprocess
from importlib import resources
from pathlib import Path

import pytest
from advisor_fixture import use_folders
from test_advisor_rank_templates import all_findings, tiers_startup
from test_web import _store

from headroom.advisor import fmt, templates
from headroom.analytics import components
from headroom.demo import build
from headroom.web.app import PAGES, create_app

ROOT = Path(__file__).resolve().parents[1]
GUIDE = ROOT / "docs" / "copy.md"
PAGE_PATHS = [address for _, address, _ in PAGES]
WEB = resources.files("headroom.web")
TEMPLATES = sorted(Path(str(WEB / "templates")).glob("*.html"))
COMPONENT_JS = sorted(Path(str(WEB / "components")).glob("*.js"))
SESSION = re.compile(r"\bsessions?\b", re.IGNORECASE)
ON_THIS_COMPUTER = re.compile(r"on this computer", re.IGNORECASE)


# ---------- helpers (the advice-card tests reuse these) ----------


def visible_text(html: str) -> str:
    """The words a reader sees: the page without its scripts, styles, comments and tags."""
    text = re.sub(r"<(script|style)\b[^>]*>.*?</\1\s*>", " ", html, flags=re.DOTALL | re.IGNORECASE)
    text = re.sub(r"<!--.*?-->", " ", text, flags=re.DOTALL)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", html_lib.unescape(text)).strip()


# A `/` after one of these (or at the start) opens a regular expression, not a division.
_REGEX_BEFORE = set("(,=:[!&|?{};+-*%<>~^")


def _js_strings(src: str, i: int = 0, stop: str = "") -> tuple[list[str], int]:
    """The string literals in JavaScript `src` from `i`, skipping comments and regular expressions,
    until an unmatched `stop` brace. A template literal comes back whole, each `${...}` as `{}`;
    literals inside its `${...}` come back on their own too."""
    out: list[str] = []
    depth, prev = 0, ""
    while i < len(src):
        c = src[i]
        if src.startswith("//", i):
            i = src.find("\n", i)
            i = len(src) if i < 0 else i
            continue
        if src.startswith("/*", i):
            end = src.find("*/", i + 2)
            i = len(src) if end < 0 else end + 2
            continue
        if c in "\"'":
            j, buf = i + 1, []
            while j < len(src) and src[j] != c and src[j] != "\n":
                buf.append(src[j : j + 2] if src[j] == "\\" else src[j])
                j += 2 if src[j] == "\\" else 1
            out.append("".join(buf))
            i, prev = j + 1, c
            continue
        if c == "`":
            j, buf = i + 1, []
            while j < len(src) and src[j] != "`":
                if src[j] == "\\":
                    buf.append(src[j : j + 2])
                    j += 2
                elif src.startswith("${", j):
                    inner, j = _js_strings(src, j + 2, stop="}")
                    out.extend(inner)
                    buf.append("{}")
                else:
                    buf.append(src[j])
                    j += 1
            out.append("".join(buf))
            i, prev = j + 1, c
            continue
        if c == "/" and (prev == "" or prev in _REGEX_BEFORE):
            j, in_class = i + 1, False
            while j < len(src) and src[j] != "\n":
                if src[j] == "\\":
                    j += 2
                    continue
                if src[j] == "[":
                    in_class = True
                elif src[j] == "]":
                    in_class = False
                elif src[j] == "/" and not in_class:
                    break
                j += 1
            i, prev = j + 1, "/r"
            continue
        if stop:
            if c == "{":
                depth += 1
            elif c == "}":
                if depth == 0:
                    return out, i + 1
                depth -= 1
        if not c.isspace():
            prev = c
        i += 1
    return out, i


def sentences_in_js(source: str) -> list[str]:
    """The string literals in a script that contain a space: the sentences a reader may see."""
    return [s for s in _js_strings(source)[0] if " " in s]


def _inline_scripts(template: str) -> str:
    bodies = re.findall(r"<script\b[^>]*>(.*?)</script>", template, flags=re.DOTALL | re.IGNORECASE)
    return "\n".join(re.sub(r"\{%-?\s*(end)?raw\s*-?%\}", "", b) for b in bodies)


def _script_sentences() -> list[tuple[str, str]]:
    """(file, sentence) for every sentence in the component files and the templates' scripts."""
    found = [(p.name, s) for p in COMPONENT_JS for s in sentences_in_js(p.read_text(encoding="utf-8"))]
    found += [(p.name, s) for p in TEMPLATES for s in sentences_in_js(_inline_scripts(p.read_text(encoding="utf-8")))]
    return found


def test_the_helpers_read_text_and_sentences():
    assert visible_text("<p>A <b>chat</b>&amp;</p><script>var s = 'session x';</script><style>p{}</style>") == "A chat &"
    src = 'const r = /[&<>"\']/g; // a "comment"\nconst a = "two words", b = `n ${x ? `in it` : "y z"} left`;'
    assert sentences_in_js(src) == ["two words", "in it", "y z", "n {} left"]


# ---------- the pages, in three states ----------


@pytest.fixture(scope="module")
def demo_made(tmp_path_factory):
    return build.build(tmp_path_factory.mktemp("copy-demo") / "demo")


def _pages(client) -> dict[str, str]:
    pages = {}
    for path in PAGE_PATHS:
        page = client.get(path)
        assert page.status_code == 200, path
        pages[path] = page.get_data(as_text=True)
    return pages


@pytest.fixture
def fixture_pages(tmp_path):
    source, data = tmp_path / "fixture" / "projects", tmp_path / "fixture" / "data"
    source.mkdir(parents=True)
    _store(data).close()
    return _pages(create_app(source, data).test_client())


@pytest.fixture
def empty_pages(tmp_path):
    source, data = tmp_path / "empty" / "projects", tmp_path / "empty" / "data"
    source.mkdir(parents=True)
    return _pages(create_app(source, data).test_client())


@pytest.fixture
def demo_pages(demo_made):
    with build.environment(demo_made):
        return _pages(create_app(demo_made.source, demo_made.data, demo=True).test_client())


@pytest.fixture
def all_pages(fixture_pages, empty_pages, demo_pages):
    return {"fixture": fixture_pages, "empty": empty_pages, "demo": demo_pages}


# ---------- the guide ----------


def test_the_word_guide_names_chat_prompt_and_task():
    guide = GUIDE.read_text(encoding="utf-8")
    for word in ("**chat**", "**prompt**", "**task**"):
        assert word in guide, word
    assert re.search(r"\bsession\b", guide, re.IGNORECASE), "the guide names 'session' as the word to avoid"


# ---------- one word per idea ----------


def test_no_page_says_session(all_pages):
    for state, pages in all_pages.items():
        for path, html in pages.items():
            hit = SESSION.search(visible_text(html))
            assert hit is None, f"{state} {path}: ...{visible_text(html)[max(0, hit.start() - 60):hit.end() + 20]}"
    said = [(f, s) for f, s in _script_sentences() if SESSION.search(s)]
    assert said == []
    for c in components.COMPONENTS:
        assert not SESSION.search(c.title), c.id
        assert not SESSION.search(c.summary), c.id


# ---------- privacy said once ----------


def test_on_this_computer_is_said_once(fixture_pages):
    where = [(path, m.group()) for path, html in fixture_pages.items() for m in ON_THIS_COMPUTER.finditer(visible_text(html))]
    where += [(f, s) for f, s in _script_sentences() if ON_THIS_COMPUTER.search(s)]
    assert where == [("/profile", "on this computer")], "said once, in Profile's data section"


def test_on_this_computer_is_said_once_in_the_demo(demo_pages):
    where = [path for path, html in demo_pages.items() for _ in ON_THIS_COMPUTER.finditer(visible_text(html))]
    assert len(where) <= 1, where


def test_profile_has_no_stays_on_this_computer_line(all_pages):
    for state, pages in all_pages.items():
        assert "All of it stays on this computer." not in pages["/profile"], state


def test_profile_keeps_privacy_in_its_data_section(fixture_pages):
    kept = fixture_pages["/profile"].split('id="kept-title"', 1)[1]
    assert re.search(r"Nothing is sent anywhere", visible_text(kept))
    assert ON_THIS_COMPUTER.search(visible_text(kept)), "the one place privacy is said can't become none"


# ---------- headings ----------


def test_no_filler_words_in_headings(all_pages):
    for state, pages in all_pages.items():
        for path, html in pages.items():
            for heading in re.findall(r"<h([1-3])\b[^>]*>(.*?)</h\1>", html, flags=re.DOTALL | re.IGNORECASE):
                text = visible_text(heading[1])
                assert not re.search(r"\b(about|your|often)\b", text, re.IGNORECASE), f"{state} {path}: {text}"


@pytest.mark.parametrize("skills", [frozenset({"grill-me", "handoff", "caveman"}), frozenset()])
def test_no_filler_words_in_advice_headlines(skills):
    """The advice cards' h3s are drawn by the page's script from explain(), so they are read here."""
    for finding in [*all_findings(), tiers_startup()]:
        headline = templates.explain(finding, skills)["headline"]
        assert not re.search(r"\b(about|your|often)\b", headline, re.IGNORECASE), headline


def test_the_advisor_note_does_not_repeat_privacy(monkeypatch, tmp_path):
    """The note /api/advisor sends (advisor/pipeline.py) shows on the page under the cards."""
    data = use_folders(monkeypatch, tmp_path)
    body = create_app(data.parent / "projects", data).test_client().get("/api/advisor").get_json()
    assert body["advice"], "the fixture folder gives advice, so the note is the one shown with cards"
    assert not ON_THIS_COMPUTER.search(body["note"])


# ---------- advice cards ----------

ADVISOR = Path(str(WEB / "templates" / "advisor.html")).read_text(encoding="utf-8")
ADVISOR_JS = _inline_scripts(ADVISOR)


def test_advice_cards_print_no_evidence_and_no_next_step_label():
    assert "Next step: " not in ADVISOR
    assert "item.evidence" not in ADVISOR_JS
    assert '"adv-step"' in ADVISOR_JS and "→ " in ADVISOR_JS


def test_advice_card_shows_tokens_at_stake_only_when_known():
    assert re.search(r"item\.tokens_at_stake\s*>\s*0", ADVISOR_JS), "no number when it is null or 0"
    assert '"adv-stake"' in ADVISOR_JS
    # The visible caption is the number's label (no screen-reader-only one): it is re-read tokens.
    assert '"adv-stake-note", "re-read in total"' in ADVISOR_JS and "tokens at stake\"" not in ADVISOR_JS
    css = Path(str(WEB / "static" / "headroom.css")).read_text(encoding="utf-8")
    assert re.search(r"\.adv-stake-note \{[^}]*color: var\(--graphite\)", css)
    assert ".adv-stake" in Path(str(WEB / "static" / "headroom.css")).read_text(encoding="utf-8")
    body = re.search(r"function short\(n\) \{.*?\n\}", ADVISOR_JS, re.DOTALL)
    assert body, "the card rounds with its own short(), as Analytics does"
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed; the source checks above still ran")
    values = [0, 950, 12_400, 12_250, 12_350, 30_000, 31_234, 99_950, 99_960, 110_000, 150_500, 999_500, 999_999,
              1_200_000, 1_250_000, 2_500_000_000]
    out = subprocess.run([node, "-e", body.group() + f"\nconsole.log(JSON.stringify({values}.map(short)))"],
                         capture_output=True, text=True, check=True, timeout=30).stdout
    assert out.strip() == str([fmt.short(v) for v in values]).replace("'", '"').replace(" ", "")


def test_advice_text_is_set_as_text_not_markup():
    for sink in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write"):
        assert sink not in ADVISOR_JS, sink
    for field in ("headline", "why", "next_step"):
        assert re.search(rf"el\([^)]*item\.{field}", ADVISOR_JS), field
