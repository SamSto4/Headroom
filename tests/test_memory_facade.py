"""The read-only memory facade (`memory/facade.py`): every layer present and absent, the "not built"
answer, read-only, and off the Enter path."""

import ast
import json
import sqlite3
from pathlib import Path

import pytest
from test_holds import entry, write
from test_nudges_analytics import many
from test_profile import NOW, PROMPT_TEXT, _add

from headroom import store
from headroom.memory import facade
from headroom.memory.facade import NO_DATA, NOT_BUILT, OK, Memory
from headroom.rubric import RULES

ROOT = Path(__file__).resolve().parents[1]
LAYERS = ("profile", "snapshot", "nudge_rates", "episodes", "limit_hits")


@pytest.fixture
def full(tmp_path):
    """A data folder with every layer present: a store with tasks and a limit hit, a snapshot and
    a hold log with nudges."""
    data = tmp_path / "data"
    data.mkdir()
    conn = store.connect(data / store.DB_NAME)
    for n in range(12):
        _add(conn, n, n % 5, [p for p in RULES.points if p != "where"])
    conn.execute(
        "INSERT INTO limit_hits VALUES (?,?,?,?,?)", ("l1", "s1", "2026-12-04T09:00:00.000Z", "five_hour", None)
    )
    conn.commit()
    conn.close()
    (data / facade.SNAPSHOT).write_text(json.dumps({"snapshot_version": 1, "tasks": 12, "weakest": ["where"]}))
    write(data / facade.HOLD_LOG, "chat-a", [entry(1, "hold", kind="task"), *many(4, 3, 0, 0)])
    return data


def test_every_layer_answers_ok_when_present(full):
    m = Memory(full, now=NOW)
    answers = m.layers()
    assert set(answers) == set(LAYERS)
    assert {a["status"] for a in answers.values()} == {OK}

    profile = answers["profile"]["data"]
    assert profile["tasks"] == 12 and profile["weakest"] == ["where"]
    assert answers["snapshot"]["data"]["weakest"] == ["where"]
    assert answers["nudge_rates"]["data"] == {"caveman-at-80": {"shown": 4, "accepted": 3, "rate": 0.75}}
    assert answers["episodes"]["data"]["episodes"] == 12
    assert answers["limit_hits"]["data"]["hits"] == 1


def test_every_layer_says_no_data_when_absent(tmp_path):
    m = Memory(tmp_path / "nothing-here", now=NOW)
    for name, answer in m.layers().items():
        assert answer == {"layer": name, "status": NO_DATA, "message": "No data yet."}
    assert m.search("login page")["status"] == NO_DATA


def test_an_empty_store_or_a_broken_snapshot_is_no_data(tmp_path):
    store.connect(tmp_path / store.DB_NAME).close()
    (tmp_path / facade.SNAPSHOT).write_text("{not json")
    m = Memory(tmp_path, now=NOW)
    assert m.profile()["status"] == NO_DATA  # no tasks yet
    assert m.episodes()["status"] == NO_DATA
    assert m.snapshot()["status"] == NO_DATA
    assert m.limit_hits()["data"]["hits"] == 0  # the table is there: zero hits is an answer


def test_a_store_it_cannot_read_is_no_data_never_an_error(tmp_path):
    (tmp_path / store.DB_NAME).write_text("not a database")
    m = Memory(tmp_path, now=NOW)
    assert m.profile()["status"] == NO_DATA
    assert m.limit_hits()["status"] == NO_DATA


@pytest.mark.parametrize("layer", LAYERS)
def test_a_layer_whose_module_is_not_on_main_says_not_built(full, monkeypatch, layer):
    monkeypatch.setitem(facade.LAYERS, layer, ("headroom.not_on_main_yet", "later"))
    answer = getattr(Memory(full, now=NOW), layer)()
    assert answer == {"layer": layer, "status": NOT_BUILT, "message": "Not built yet."}


def test_search_is_a_socket_with_ids_and_scores_never_the_words(full, monkeypatch):
    answer = Memory(full, now=NOW).search("made-up prompt", limit=3)
    assert answer["status"] == OK
    assert len(answer["data"]) == 3
    assert PROMPT_TEXT not in json.dumps(answer)
    assert set(answer["data"][0]) == {"uuid", "ts", "score10", "missing", "score", "keyword_rank"}
    assert Memory(full).search("   ")["status"] == NO_DATA
    monkeypatch.setitem(facade.LAYERS, "search", ("headroom.not_on_main_yet", "later"))
    assert Memory(full).search("made-up")["status"] == NOT_BUILT


def test_no_layer_ever_answers_prompt_text(full):
    assert PROMPT_TEXT not in json.dumps(Memory(full, now=NOW).layers())


def test_it_is_read_only(full):
    def files():  # SQLite's own -wal/-shm lock files, which any reader of a WAL store opens, aside
        return {p.name: p.read_bytes() for p in full.rglob("*") if p.is_file() and not p.name.endswith(("-wal", "-shm"))}

    before = files()
    m = Memory(full, now=NOW)
    m.layers()
    m.search("made-up prompt")
    assert files() == before  # nothing written, ingested or cached (no vectors.db)
    with pytest.raises(sqlite3.OperationalError):
        m._store().execute("DELETE FROM prompts")


def test_it_never_creates_a_store(tmp_path):
    Memory(tmp_path, now=NOW).layers()
    assert list(tmp_path.iterdir()) == []


def _imports(path: Path) -> set[str]:
    found = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            found.add(node.module)
            found |= {f"{node.module}.{a.name}" for a in node.names}
    return found


def test_nothing_on_the_enter_path_imports_the_facade():
    """Only the platform app (`headroom.web`) may import it: not the commands, not ingest, not the
    snapshot the mod reads, and the mod (which runs at Enter) never names it."""
    users = sorted(
        p.relative_to(ROOT).as_posix()
        for p in (ROOT / "src" / "headroom").rglob("*.py")
        if p.name != "facade.py" and "headroom.memory.facade" in _imports(p)
    )
    assert users and all(u.startswith("src/headroom/web/") for u in users), users
    for p in (ROOT / "mod").rglob("*"):
        if p.is_file() and p.suffix in {".ts", ".tsx", ".js", ".json", ".sh"} and "node_modules" not in p.parts:
            assert "facade" not in p.read_text(encoding="utf-8", errors="ignore"), p
