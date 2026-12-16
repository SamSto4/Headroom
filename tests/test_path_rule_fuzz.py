"""The `path` rule under stress: wrapped in punctuation and other scripts, generated in bulk,
run through the mod's own code, and timed on long adversarial input (rules version 2).

Complements tests/test_path_rule.py (the hand-picked cases). Every text here is synthetic.
"""

import json
import random
import shutil
import subprocess
import time
from pathlib import Path

import pytest

from headroom.rubric import RULES
from headroom.rubric.engine import decide, is_complex, paths, score

ROOT = Path(__file__).resolve().parent.parent

# What sits around a path in a real prompt: quotes, brackets, markdown, sentence ends,
# a line number, other scripts and emoji. None of it may become part of the path.
WRAPPERS = [
    ("(", ")"),
    ('"', '"'),
    ("`", "`"),
    ("'", "'"),
    ("[", "]"),
    ("<", ">"),
    ("**", "**"),
    ("“", "”"),  # curly quotes
    ("«", "»"),  # guillemets
    ("", "."),
    ("", ","),
    ("", "!"),
    ("", "?"),
    ("", ";"),
    ("", ":"),
    ("", "..."),
    ("", "…"),  # one-character ellipsis
    ("", "\n"),
    ("\t", "\t"),
    (" ", " "),  # no-break space
    ("東京 ", " です"),  # Japanese words around it
    ("", "。"),  # Japanese full stop
    ("\U0001f600", "\U0001f600"),  # emoji
    ("→", "←"),  # arrows
    ("see ", " now"),
    ("1. ", ""),
    ("- ", ""),
    ("(see ", ")."),
    ("", ":42"),
]

# Real paths: each must be found whole, exactly once, whatever wraps it.
REAL = [
    "src/app.ts",
    "README.md",
    "site/",
    "./scripts",
    "../lib/x.py",
    "~/notes/todo.md",
    "/usr/local/bin",
    "docs/specs/",
    "src/components",
    "lib/utils",
    "frontend/src/app",
    "example.com/pricing",
    ".github/workflows",
    "localhost:3000/dashboard",
    "127.0.0.1:8000/docs",
    "node_modules/react",
    "app.module.ts",
    "src/__init__.py",
    ".vscode/settings.json",
    "index.d.ts",
]

# Prose with a slash or a dot: never a path, whatever wraps it.
PROSE = [
    "and/or",
    "input/output",
    "client/server",
    "24/7",
    "4.3/10",
    "e.g.",
    "U.S.",
    "first_name/last_name",
    "small/medium/large",
    "km/h",
    "true/false",
    "TODO/FIXME",
    "A/B",
    "n/a",
    "login/logout",
    "sign-in/sign-up",
    "GET/POST",
    "HTTP/1.1",
    "iOS/Android",
    "v1/v2",
    "2026/12/04",
    "1/3",
    "Ph.D./M.D.",
    "a.k.a./aka",
    "w/o",
    "/clear",
    "localhost:3000",
    "10:30/11:30",
]


@pytest.mark.parametrize("core", REAL)
def test_a_real_path_is_found_whole_in_any_wrapping(core):
    for before, after in WRAPPERS:
        text = before + core + after
        assert paths(text) == [core], repr(text)


@pytest.mark.parametrize("core", PROSE)
def test_prose_is_never_a_path_in_any_wrapping(core):
    for before, after in WRAPPERS:
        text = before + core + after
        assert paths(text) == [], repr(text)


def test_two_real_paths_in_a_sentence_are_two_paths():
    rng = random.Random(4)
    for _ in range(300):
        a, b = rng.sample(REAL, 2)
        (b1, a1), (b2, a2) = rng.choice(WRAPPERS), rng.choice(WRAPPERS)
        text = f"compare {b1}{a}{a1} with {b2}{b}{a2}"
        assert paths(text) == [a, b], repr(text)
        assert is_complex(text)


def test_a_sentence_full_of_prose_slashes_stays_a_small_task():
    """However many slash phrases a short prompt has, they never make it complex."""
    rng = random.Random(5)
    for _ in range(200):
        phrases = rng.sample(PROSE, 4)
        text = f"label the {phrases[0]}, {phrases[1]} and {phrases[2]} rows ({phrases[3]})"
        assert paths(text) == [], text
        assert not is_complex(text), text


def test_more_everyday_slash_phrases_are_not_paths():
    for text in [
        "$5/month",
        "$12/mo.",
        "100 req/s",
        "50ms/req",
        "s/foo/bar/g",
        "Q3/Q4",
        "a/b test",
        "c/o",
        "w/e",
        "AND/OR",
        "on/off",
        "start/stop",
        "before/after",
        "light/dark mode",
        "1st/2nd",
        "x/y/z",
        "it's in/out",
        "http/https",
        "http/2",
        "HTTP/2.0",
        "IPv4/IPv6",
        "macOS/Windows",
        "Mac/PC",
        "Python 3.12/3.13",
        "e.g./i.e.",
        "etc./etc.",
        "U.S./U.K.",
        "Mr./Mrs.",
        "St./Ave.",
        "hello.world",
        "window.location",
        "v1.2.3",
        "1.2.3.4",
        "3.14",
        "10.0.0.0/8",
        "http://localhost:3000",
        "~",
    ]:
        assert paths(text) == [], text


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("postgres://user:pass@localhost:5432/db", ["localhost:5432/db"]),
        ("redis://localhost:6379/0", ["localhost:6379/0"]),
        ("ws://localhost:8080/socket", ["localhost:8080/socket"]),
        ("http://localhost:3000/api/users?id=1&x=2", ["localhost:3000/api/users"]),
        ("http://10.0.0.1/x", ["10.0.0.1/x"]),
        ("file:///usr/local/bin", ["/usr/local/bin"]),
        ("https://github.com/a/b/blob/main/src/app.ts#L42", ["github.com/a/b/blob/main/src/app.ts"]),
        ("src/app.ts#L10-L20", ["src/app.ts"]),
        ("src/app.ts@main", ["src/app.ts"]),
        ("see src/app.ts:42:7", ["src/app.ts"]),
        ("in src/checkout/...", ["src/checkout/"]),
        ("data.json...", ["data.json"]),
        ("src/a.ts,src/b.ts", ["src/a.ts", "src/b.ts"]),
        ("foo.ts|bar.ts", ["foo.ts", "bar.ts"]),
        ("--out=dist/app.js", ["dist/app.js"]),
        ("archive.tar.gz", ["archive.tar.gz"]),
        ("~/.bashrc", ["~/.bashrc"]),
        ("src/.env", ["src/.env"]),
        ("the .github/workflows/ci.yml file", [".github/workflows/ci.yml"]),
        ("a/../b.py", ["a/../b.py"]),
        ("SRC/APP.TS", ["SRC/APP.TS"]),
    ],
)
def test_more_real_path_forms(text, expected):
    assert paths(text) == expected


def test_a_route_folder_path_alone_does_not_make_a_task_complex():
    """One Next.js route path is one place, so a one-line edit to it is not held."""
    assert decide("rename the heading in app/[id]/page.tsx").verdict == "pass"


# Where's file-exists check on the evidence forms rules version 2 produces.


@pytest.fixture
def project(tmp_path):
    for name in ["src/upload/handler.py", "src/checkout/cart.ts", "scripts/build.sh", "site/index.html", "README.md"]:
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text("", encoding="utf-8")
    return tmp_path


@pytest.mark.parametrize(
    ("prompt", "evidence"),
    [
        ("The bug is in src/upload/handler.py.", "src/upload/handler.py"),
        ("Fix it, the code is in src/checkout/.", "src/checkout/"),
        ("Put it in site/.", "site/"),
        ("run ./scripts", "./scripts"),
        ("Update README.md.", "README.md"),
        ("Update (readme.md).", "readme.md"),  # letter case doesn't matter
        ("see `src/checkout/cart.ts:12`", "src/checkout/cart.ts"),
    ],
)
def test_where_finds_the_file_after_trimming_punctuation(project, prompt, evidence):
    where = score(prompt, project=project).points["where"]
    assert (where.met, where.evidence, where.found) == (True, evidence, True)
    assert score(prompt, project=project).evidence_line("where") == f"Where: found `{evidence}`"


@pytest.mark.parametrize(
    "prompt",
    [
        "open localhost:3000/dashboard",
        "open http://127.0.0.1:8000/docs",
        "like https://example.com:8080/x",
        "check ~/notes/todo.md",
        "postgres://user:pass@localhost:5432/db",
    ],
)
def test_a_web_address_or_home_path_is_a_where_not_found_in_the_project(project, prompt):
    """The check never fails on a ':' or a '~', and 'not found' never changes the score."""
    with_project = score(prompt, project=project)
    where = with_project.points["where"]
    assert where.met and where.found is False
    assert "(not found in the project)" in with_project.evidence_line("where")
    assert with_project.met == score(prompt).met


# The mod's own code (mod/hooks/rubric.ts and gate.ts) on generated prompts, plus timing.

ATOMS = [
    "src", "lib", "app", "a", "x", "ts", "py", "md", "json", "com", "io", "localhost", "127", "0", "1", "10",
    "3000", "e", "g", "U", "S", "é", "ü", "日本", "\U0001f600", "_", "-", ".", "..", "/",
    "//", "~", "~/", "./", "../", ":", "://", "http", "https", " ", " ", " ", ",", ")", "(", '"', "'", "`",
    "\\", "C:", "?", "!", ";", "=", "@", "#", "+", "[", "]", "\n", "\t", " ", "ſ", "K",
    "İ", "ı", "node_modules", "components", ".github", ".env", "README", "site", "and/or", "24/7",
    "4.3/10", "e.g.", "www", "example", "dev", "ai", "html", "svelte", "yml", "tar", "gz", "v1.2", "w/",
    "fix ", "add ", "rename ", "the page ", "since Monday ", "don't ", "first ", "done when ",
]

# Long runs that could make a backtracking matcher slow (the mod checks at Enter in 300 ms).
SLOW_UNITS = [
    "a.", "_.", "1.", ".a", "-.", ".-", "a-.", "a.b/", "./", "../", "~/", "a:1/", "localhost/",
    "localhost:1/", "a.b.c", ".a/", "-/", "x.py/", "src/", "a/b.c/", "//a", "/.", "a.py.", "1.1.1.1/",
    ".localhost", "-.pya", ":1.1.1.1", "-a.b:1/a", "é/", "a/é", "\U0001f600a/", "a" * 50 + ".",
    "+a/", "a/+a", "+a.", "[a]/", "[[...a]]/", "(a)/", "[a].", "é/a", "aéa/", "://[::1]:1/", "://a:1/",
]
SLOW_TEXTS = [unit * (20_000 // len(unit)) for unit in SLOW_UNITS] + [
    "a" * 20_000 + "-",
    "a" + ".a" * 10_000 + "/",
    "/" + "a/" * 10_000 + "a",
    "~/" + "a/" * 10_000,
    "1." * 10_000 + "a/",
]

MOD_RUNNER = """
import { decide } from './mod/hooks/gate.ts'
import { paths, score, POINTS } from './mod/hooks/rubric.ts'
const { texts, slow } = JSON.parse(await Bun.stdin.text())
const out = texts.map(text => {
  const d = decide(text)
  const s = score(text)
  return { paths: paths(text), verdict: d.verdict, met: s.met, evidence: POINTS.map(p => s.points[p].evidence ?? '') }
})
const ms = slow.map(text => {
  const start = performance.now()
  paths(text)
  return performance.now() - start
})
process.stdout.write(JSON.stringify({ out, ms }))
"""


def _generated(count: int, seed: int) -> list[str]:
    rng = random.Random(seed)
    return ["".join(rng.choice(ATOMS) for _ in range(rng.randint(1, 16))) for _ in range(count)]


def _wrapped() -> list[str]:
    return [b + core + a for core in REAL + PROSE for b, a in WRAPPERS]


# Letters whose case folds differently in other engines (long s, Kelvin sign, dotted and
# dotless i): with re.ASCII and JavaScript without the u flag, neither side may fold them
# into an ASCII extension or folder name.
CASE_FOLDING = [
    "x.jſ", "ſrc/app", "x.ıo", "README.mİ", "README.mK", "the K.py",
    "K/app.ts", "src/ſ/app.ts", "LOCALHOST:3000/x", "localhoſt:3000/x",
    "ſrc/app.tſ", "x.htKl", "x.jı",
]


@pytest.mark.skipif(shutil.which("bun") is None, reason="needs bun to run the mod's TypeScript")
def test_the_mod_finds_the_same_paths_and_stays_fast(tmp_path):
    texts = _generated(1500, seed=12) + _wrapped() + CASE_FOLDING
    runner = tmp_path / "run.ts"
    runner.write_text(MOD_RUNNER.replace("./mod/", f"{ROOT.as_posix()}/mod/"), encoding="utf-8")
    result = subprocess.run(
        [shutil.which("bun"), str(runner)],
        input=json.dumps({"texts": texts, "slow": SLOW_TEXTS}),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    mod = json.loads(result.stdout)
    assert sum(1 for js in mod["out"] if js["paths"]) > 300  # the comparison is not vacuous
    for text, js in zip(texts, mod["out"], strict=True):
        s = score(text)
        py = {
            "paths": paths(text),
            "verdict": decide(text).verdict,
            "met": s.met,
            "evidence": [s.points[p].evidence for p in RULES.points],
        }
        assert py == js, f"Python and the mod differ on {text!r}"
    for text, ms in zip(SLOW_TEXTS, mod["ms"], strict=True):
        assert ms < 300, f"the mod took {ms:.0f} ms on {text[:12]!r}..."


def test_python_stays_fast_on_long_adversarial_input():
    for text in SLOW_TEXTS:
        start = time.perf_counter()
        paths(text)
        assert time.perf_counter() - start < 0.3, f"{text[:12]!r}..."
