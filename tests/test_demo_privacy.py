"""Demo mode never reads outside its own throwaway folder (and this repository's code), never opens a
network connection and never starts a program. Proved with Python's audit hook while the whole demo is
built and every page and data route is fetched, with a decoy "real" home folder next to it."""

import os
import sys
import sysconfig
import tempfile
from pathlib import Path

import pytest

from headroom.demo import build
from headroom.web import app as web_app

REPO = Path(__file__).resolve().parents[1]
CANARY = "CANARY-REAL-PROMPT-DO-NOT-LEAK"

EVENTS = []
RECORDING = [False]


def _hook(event, args):
    if not RECORDING[0]:
        return
    if event in ("open", "os.listdir", "os.scandir", "glob.glob", "sqlite3.connect", "os.mkdir", "os.remove", "os.rename", "shutil.copyfile", "shutil.rmtree"):
        EVENTS.append((event, args[0]))
    elif event in ("socket.connect", "socket.getaddrinfo", "socket.bind", "subprocess.Popen", "os.system", "os.exec", "os.posix_spawn", "os.spawn"):
        EVENTS.append((event, args))


sys.addaudithook(_hook)


@pytest.fixture
def decoy_home(tmp_path, monkeypatch):
    """A "real" home with a ~/.claude and ~/.headroom full of canaries; HOME points there."""
    home = tmp_path / "decoy-home"
    chat = home / ".claude" / "projects" / "-home-real-secret-project"
    chat.mkdir(parents=True)
    (chat / "real-chat.jsonl").write_text(
        '{"type":"user","uuid":"r1","sessionId":"real-chat","timestamp":"2026-12-10T10:00:00.000Z",'
        f'"cwd":"/home/real/secret-project","message":{{"role":"user","content":"{CANARY} add a login page"}}}}\n'
    )
    (home / ".headroom").mkdir()
    (home / ".headroom" / "profile.json").write_text(CANARY)
    for name in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(name, str(home))
    monkeypatch.delenv("HEADROOM_DATA", raising=False)  # conftest set it; the demo must set its own
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    monkeypatch.delenv("HEADROOM_SOURCE", raising=False)
    return home


def _allowed_roots(demo_root: Path) -> list[Path]:
    roots = {demo_root.resolve(), REPO, Path(tempfile.gettempdir()).resolve() / "never-used"}
    for name in ("stdlib", "platstdlib", "purelib", "platlib"):
        roots.add(Path(sysconfig.get_paths()[name]).resolve())
    for prefix in (sys.prefix, sys.base_prefix, sys.exec_prefix, sys.base_exec_prefix):
        roots.add(Path(prefix).resolve())
    # Installed packages' own folders (`uv run --with ...` layers them from its cache, outside sys.prefix);
    # Flask reads its dependencies' metadata from there. Only folders Python itself imports from.
    for entry in sys.path:
        if entry and Path(entry).is_dir():
            roots.add(Path(entry).resolve())
    return list(roots)


def _within(path: Path, roots: list[Path]) -> bool:
    return any(path == r or r in path.parents for r in roots)


def _routes(client):
    paths = ["/", "/plan", "/analytics", "/advisor", "/profile", "/api/home", "/api/advisor", "/api/profile",
             "/api/profile/details", "/api/profile/kept", "/api/prompts", "/api/analytics", "/api/analytics/periods",
             "/api/analytics/overview"]
    from headroom.analytics import components

    paths += [f"/api/analytics/{c.id}" for c in components.COMPONENTS]
    paths += [f"/components/{c.id}.js" for c in components.COMPONENTS]
    return paths


def test_demo_reads_nothing_outside_its_folder_the_repo_and_python(tmp_path, decoy_home):
    root = tmp_path / "demo-root"
    EVENTS.clear()
    RECORDING[0] = True
    try:
        demo = build.build(root)
        bodies = []
        with build.environment(demo):
            client = web_app.create_app(demo.source, demo.data, demo=True).test_client()
            for path in _routes(client):
                response = client.get(path)
                assert response.status_code == 200, path
                bodies.append(response.get_data(as_text=True))
            client.post("/api/score", json={"text": "Add a search box to src/app.py"})
    finally:
        RECORDING[0] = False

    roots = _allowed_roots(root)
    opened = [(e, a) for e, a in EVENTS if e in ("open", "os.listdir", "os.scandir", "sqlite3.connect", "glob.glob")]
    outside = []
    for event, target in opened:
        if isinstance(target, int) or target is None:
            continue  # a file descriptor, not a path
        try:
            path = Path(os.fsdecode(target)).resolve()
        except (TypeError, ValueError, OSError):
            continue
        if not path.is_absolute() or _within(path, roots):
            continue
        outside.append((event, str(path)))
    assert not outside, outside[:10]
    assert not any(CANARY in b for b in bodies)
    assert (decoy_home / ".headroom" / "profile.json").read_text() == CANARY
    assert [e for e in EVENTS if e[0] in ("socket.connect", "socket.getaddrinfo", "subprocess.Popen", "os.system")] == []
    assert not any(str(decoy_home) in str(a) for _, a in EVENTS)


def test_the_demo_folder_holds_no_copy_of_the_decoys_data(tmp_path, decoy_home):
    demo = build.build(tmp_path / "demo-root")
    for path in (tmp_path / "demo-root").rglob("*"):
        if path.is_file():
            assert CANARY.encode() not in path.read_bytes(), path


def test_environment_points_every_default_at_the_demo_folder_then_puts_things_back(tmp_path, decoy_home):
    from headroom import ingest, skills

    before = dict(os.environ)
    demo = build.build(tmp_path / "demo-root")
    with build.environment(demo):
        assert ingest.data_dir() == demo.data
        assert ingest.source_dir() == demo.source
        assert skills.default_dest().is_relative_to(demo.claude)
        assert os.environ["HEADROOM_DEMO"] == "1"
    assert dict(os.environ) == before
