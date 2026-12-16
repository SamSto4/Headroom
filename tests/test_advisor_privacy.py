"""The template advisor makes no network call and starts no program, and its file is one Headroom
keeps: listed, exported and removed by delete everything. A later AI backend must fail this test
on purpose and be rechecked (docs/privacy-checklist.md section 1)."""

import ast
import io
import json
import zipfile
from pathlib import Path

from advisor_fixture import use_folders

from headroom.web import kept
from headroom.web.app import create_app

ADVISOR = Path(__file__).resolve().parents[1] / "src" / "headroom" / "advisor"
FORBIDDEN_MODULES = {
    "subprocess", "socket", "ssl", "urllib", "http", "httpx", "requests", "aiohttp", "smtplib",
    "ftplib", "telnetlib", "asyncio", "anthropic", "openai", "multiprocessing", "webbrowser",
}
FORBIDDEN_CALLS = {"system", "popen", "spawn", "spawnl", "spawnv", "startfile", "run", "Popen", "urlopen"}


def _sources():
    files = sorted(ADVISOR.glob("*.py"))
    assert {f.name for f in files} >= {"inputs.py", "rules.py", "rank.py", "templates.py", "pipeline.py"}
    return files


def test_the_advisor_imports_nothing_that_reaches_the_network_or_starts_a_program():
    for path in _sources():
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                names = [node.module or ""]
            else:
                continue
            for name in names:
                assert name.split(".")[0] not in FORBIDDEN_MODULES, f"{path.name} imports {name}"


def test_the_advisor_calls_nothing_that_starts_a_program():
    for path in _sources():
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call):
                fn = node.func
                name = fn.attr if isinstance(fn, ast.Attribute) else getattr(fn, "id", "")
                assert name not in FORBIDDEN_CALLS, f"{path.name} calls {name}"


def _client(data):
    return create_app(data.parent / "projects", data).test_client()


def test_advice_json_is_kept_listed_exported_and_deleted_with_everything(monkeypatch, tmp_path):
    data = use_folders(monkeypatch, tmp_path)
    c = _client(data)
    body = c.get("/api/advisor").get_json()
    assert body["advice"] and (data / "advice.json").is_file()
    row = next(r for r in c.get("/api/profile/kept").get_json() if r["id"] == "advice")
    assert row["present"] is True and row["files"] == 1
    export = c.get("/api/profile/export?kind=advice")
    assert json.loads(export.get_data(as_text=True))["advice"] == body["advice"]
    export.close()  # on Windows an open download would keep delete from removing the file
    everything = zipfile.ZipFile(io.BytesIO(c.get("/api/profile/export").get_data()))
    assert "advice/advice.json" in everything.namelist()
    gone = c.post("/api/profile/delete", json={"kind": "everything", "confirm": kept.DELETE_ALL_WORDS},
                  headers={"Origin": "http://localhost"})
    assert gone.status_code == 200
    assert not (data / "advice.json").exists()


def test_deleting_the_advice_kind_alone_removes_the_file(monkeypatch, tmp_path):
    data = use_folders(monkeypatch, tmp_path)
    c = _client(data)
    c.get("/api/advisor")
    assert kept.delete(data, "advice") is True
    assert not (data / "advice.json").exists()
