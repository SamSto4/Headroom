"""The `path` rule (Where, and 2+ paths make a task complex): real paths count, slash phrases don't.

Rules version 2 (docs/rubric.md, "What counts as a path"). The phrases below are also in
`corpus()` (tests/test_rubric_rules.py), so the Python-vs-JavaScript and Python-vs-mod parity
tests check them too.
"""

import pytest

from headroom.rubric import RULES
from headroom.rubric.engine import decide, is_complex, paths, score

# Plain words joined by a slash, or by a dot, that are not files or folders.
NOT_PATHS = [
    # the slash phrases that made the old rule count prose as files
    "files/directories",
    "and/or",
    "input/output",
    "yes/no",
    "pros/cons",
    "read/write",
    "client/server",
    "frontend/backend",
    "his/her",
    # more of the same: capitals, acronyms, numbers, hyphens, three or more words
    "Yes/No",
    "I/O",
    "TCP/IP",
    "CI/CD",
    "N/A",
    "UI/UX",
    "24/7",
    "1/2",
    "50/50",
    "03/12/2026",
    "4.3/10",
    "3.5/5",
    "1.5/2",
    "first_name/last_name",
    "created_at/updated_at",
    "public/private",
    "private/public",
    "static/dynamic",
    "test/prod",
    "config/settings",
    "settings/config",
    "app/website",
    "Google Docs/Sheets",
    "front-end/back-end",
    "opt-in/opt-out",
    "read/write-heavy",
    "he/she/they",
    "small/medium/large",
    "yes/no/maybe",
    "HTML/CSS/JS",
    "Mac/Windows/Linux",
    # slash commands, "with" and "without"
    "/clear",
    "/compact",
    "w/ tests",
    "w/o tests",
    # at the end of a sentence, or with no space after the full stop
    "and/or.",
    "yes/no.Then",
    # dots in ordinary writing
    "e.g.",
    "i.e.",
    "etc.",
    "vs.",
    "Mr.",
    "U.S.",
    "U.S",
    "a.m.",
    "p.m",
    "Ph.D",
    "done.Then",
    "it.So",
    # times, ratios and line numbers next to a slash are not web addresses
    "10:30/11:30",
    "16:9/4:3",
    "localhost:3000",
    "http://localhost:3000",
]

# Each real path, alone or in a sentence, and what the rule should find.
REAL_PATHS = [
    ("src/app.ts", ["src/app.ts"]),
    ("README.md", ["README.md"]),
    ("site/", ["site/"]),
    ("src/auth/login.ts", ["src/auth/login.ts"]),
    ("./scripts", ["./scripts"]),
    ("../lib/x.py", ["../lib/x.py"]),
    ("~/notes/todo.md", ["~/notes/todo.md"]),
    ("docs/specs/", ["docs/specs/"]),
    ("mod/hooks/gate.ts", ["mod/hooks/gate.ts"]),
    ("package.json", ["package.json"]),
    ("app/page.tsx", ["app/page.tsx"]),
    ("src/components", ["src/components"]),
    ("tests/", ["tests/"]),
    ("lib/utils", ["lib/utils"]),
    ("frontend/src/app", ["frontend/src/app"]),
    ("a.py and b.py", ["a.py", "b.py"]),
    ("/usr/local/bin", ["/usr/local/bin"]),
    ("GET /api/stats/weekly", ["/api/stats/weekly"]),
    ("like https://example.com/pricing", ["example.com/pricing"]),
    ("like example.com/pricing", ["example.com/pricing"]),
    (".github/workflows", [".github/workflows"]),
    ("node_modules/react", ["node_modules/react"]),
    ("v1.2/notes", ["v1.2/notes"]),
    ("scripts/gen_mod_rules.py", ["scripts/gen_mod_rules.py"]),
    ("src/headroom/rubric/rules.json", ["src/headroom/rubric/rules.json"]),
    ("tests/test_auth.py", ["tests/test_auth.py"]),
    ("app.module.ts", ["app.module.ts"]),
    ("Cargo.lock and shop.db", ["Cargo.lock", "shop.db"]),
    # a full stop ending the sentence is not part of the path
    ("Fix it, the code is in src/checkout/.", ["src/checkout/"]),
    ("Put it in site/.", ["site/"]),
    ("The bug is in src/upload/handler.py.", ["src/upload/handler.py"]),
    ("Update README.md.", ["README.md"]),
    # a local dev server or a web address with a port: the host, the port and the page
    ("localhost:3000/dashboard", ["localhost:3000/dashboard"]),
    ("open http://localhost:5173/settings", ["localhost:5173/settings"]),
    ("http://localhost:3000/api/users", ["localhost:3000/api/users"]),
    ("http://127.0.0.1:8000/docs", ["127.0.0.1:8000/docs"]),
    ("http://192.168.1.10/admin", ["192.168.1.10/admin"]),
    ("https://example.com:8080/x", ["example.com:8080/x"]),
    ("localhost:3000/", ["localhost:3000/"]),
    ("localhost/dashboard", ["localhost/dashboard"]),
    ("Check localhost:3000/settings.", ["localhost:3000/settings"]),
    # a line number after a file is not part of the path
    ("see src/app.ts:42", ["src/app.ts"]),
    ("handler.py:120", ["handler.py"]),
    # framework route files: a name may start with + (SvelteKit), a folder may be [id],
    # [...slug] or (group) (Next.js, SvelteKit); each is one path, not two
    ("src/routes/+page.svelte", ["src/routes/+page.svelte"]),
    ("routes/+layout.svelte", ["routes/+layout.svelte"]),
    ("+server.ts", ["+server.ts"]),
    ("app/[id]/page.tsx", ["app/[id]/page.tsx"]),
    ("[id]/page.tsx", ["[id]/page.tsx"]),
    ("app/[...slug]/page.tsx", ["app/[...slug]/page.tsx"]),
    ("app/(marketing)/about/page.tsx", ["app/(marketing)/about/page.tsx"]),
    ("pages/[id].tsx", ["pages/[id].tsx"]),
    # a + inside a word does not hide the path after it
    ("x+src/app.ts", ["src/app.ts"]),
    ("src/a.ts+src/b.ts", ["src/a.ts", "src/b.ts"]),
    ("a+b.py", ["b.py"]),
    ("+src/app.ts", ["src/app.ts"]),
    # a folder whose name has a non-ASCII letter: the file after it still counts
    ("東京/app.py", ["app.py"]),
    ("menü/index.html", ["index.html"]),
    ("café/app.ts", ["app.ts"]),
    # a dev server or container named by one word, or an IPv6 host, after http://
    ("http://api:8080/health", ["api:8080/health"]),
    ("http://web:3000/dashboard", ["web:3000/dashboard"]),
    ("http://[::1]:5173/x", ["[::1]:5173/x"]),
]


@pytest.mark.parametrize("text", NOT_PATHS)
def test_not_a_path(text):
    assert paths(text) == []


@pytest.mark.parametrize("text", [f"Please sort the {p} list for me" for p in NOT_PATHS[:9]])
def test_not_a_path_inside_a_sentence(text):
    assert paths(text) == []


@pytest.mark.parametrize(("text", "expected"), REAL_PATHS, ids=[t for t, _ in REAL_PATHS])
def test_a_real_path(text, expected):
    assert paths(text) == expected


def test_two_slash_phrases_do_not_make_a_task_complex():
    """Two 'paths' used to make any short prompt complex, so it could be held."""
    assert not is_complex("rename the input/output and yes/no labels")
    assert decide("rename the input/output and yes/no labels").verdict == "pass"
    assert decide("rename first_name/last_name to given_name/family_name").verdict == "pass"
    assert is_complex("rename x in src/a.ts and src/b.ts")


def test_a_slash_phrase_does_not_meet_where():
    """Kept free of other Where words ('the page', 'the file') so only the path rule decides."""
    assert not score("list the pros/cons of yes/no").points["where"].met
    assert not score("sort the files/directories by size").points["where"].met
    assert score("sort src/components by size").points["where"].met


def test_a_slash_phrase_does_not_anchor_a_vague_goal():
    """'update it' needs a symptom or a path to count as Goal; a slash phrase is neither."""
    assert not score("update it for input/output").points["goal"].met
    assert score("update it for src/io/reader.py").points["goal"].met


def test_a_dev_server_address_is_a_where():
    """Rules version 1 matched these only by accident ('3000/dashboard'); they must still count."""
    prompt = "fix localhost:3000/dashboard, it's blank since Monday's deploy"
    assert decide(prompt).verdict == "nudge"
    assert score(prompt).points["where"].met
    prompt = "add a dark mode toggle to localhost:5173/settings since users asked; don't add dependencies"
    assert score(prompt).points["where"].met
    assert decide(prompt).score.met == 4
    # the address also anchors a vague goal, as a path does
    met = score("localhost:3000/dashboard is blank after login, fix it").points
    assert met["goal"].met and met["where"].met
    met = score("update it on localhost:3000/settings").points
    assert met["goal"].met and met["where"].met


@pytest.mark.parametrize("name", ["+page.svelte", "+layout.svelte"])
def test_a_sveltekit_route_file_is_one_path(name):
    """The + made 'src/routes/+page.svelte' two paths ('src/routes/', 'page.svelte'), so a
    one-line edit to it was held."""
    text = f"rename the heading in src/routes/{name}"
    assert len(paths(text)) == 1, paths(text)
    assert decide(text).verdict == "pass"


def test_a_dynamic_route_folder_is_one_path():
    assert paths("rename the heading in app/[id]/page.tsx") == ["app/[id]/page.tsx"]
    assert decide("rename the heading in app/[id]/page.tsx").verdict == "pass"


@pytest.mark.parametrize(
    "text",
    [
        "rename the heading in 東京/app.py",
        "rename the heading in menü/index.html",
        "rename the heading in café/app.ts",
        "rename the heading in [id]/page.tsx",
    ],
)
def test_a_file_after_a_non_ascii_or_bracket_folder_still_counts_as_where(text):
    """The file after the folder's slash used to be skipped, so Where went unmet."""
    assert paths(text) != []
    assert score(text).points["where"].met


@pytest.mark.parametrize("text", ["http://api:8080/health", "http://web:3000/dashboard", "http://[::1]:5173/x"])
def test_a_one_word_host_with_a_port_is_a_where(text):
    """Docker service names (api, web, db) and IPv6 hosts are dev-server addresses too."""
    assert paths(text) != []
    assert score(f"the health check at {text} is down").points["where"].met


def test_one_web_address_is_one_path():
    """Two matches in one address would make the prompt complex on its own."""
    assert not is_complex("look at https://example.com:8080/x")
    assert not is_complex("open http://localhost:3000/api/users")


def test_the_rules_are_version_2_or_later():
    """A new version makes `headroom ingest` drop the old scores and score everything again
    (tests/test_rubric_history.py::test_new_rules_rescore_everything)."""
    assert RULES.version >= 2


def test_long_inputs_stay_fast():
    """No catastrophic backtracking on long runs of path characters (the Enter check has 300 ms)."""
    import time

    texts = ["a/" * 3000, "a-" * 3000, "a." * 3000, "a_" * 3000, "a/b." * 1500, "x " * 3000]
    texts += ["1.1.1.1:1/" * 600, "localhost:" * 600, "a.b:1/" * 1000, "1." * 3000, "://a" * 2000]
    texts += ["+a/" * 3000, "[a]/" * 3000, "(a)/" * 3000, "[[...a]]/" * 1000, "é/a" * 3000, "://[::1]:1/" * 600]
    for text in texts:
        start = time.perf_counter()
        paths(text)
        assert time.perf_counter() - start < 0.3, text[:10]
