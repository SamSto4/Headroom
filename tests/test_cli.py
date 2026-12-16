import subprocess
import sys
from pathlib import Path

import headroom
from headroom import cli

SRC = str(Path(__file__).resolve().parents[1] / "src")


def test_version_flag(capsys):
    try:
        cli.main(["--version"])
    except SystemExit as stop:
        assert stop.code == 0
    assert capsys.readouterr().out.strip() == f"headroom {headroom.__version__}"


def test_where_names_the_folders(capsys):
    assert cli.main(["where"]) == 0
    out = capsys.readouterr().out
    assert ".headroom" in out
    assert ".claude" in out


def test_no_command_opens_the_platform(capsys, monkeypatch):
    from headroom.web import server

    monkeypatch.setattr(server, "open_platform", lambda: "http://127.0.0.1:5555/")
    assert cli.main([]) == 0
    assert "http://127.0.0.1:5555/" in capsys.readouterr().out


def test_python_dash_m_works():
    # The Windows fallback when a launcher .exe is blocked; must work everywhere.
    result = subprocess.run(
        [sys.executable, "-m", "headroom", "--version"],
        capture_output=True,
        text=True,
        env={"PYTHONPATH": SRC},
        check=False,
    )
    assert result.returncode == 0
    assert result.stdout.strip() == f"headroom {headroom.__version__}"


FIXTURE_LOGS = Path(__file__).parent / "fixtures" / "claude_logs" / "projects"


def test_ingest_reads_the_logs_and_prints_counts_only(capsys, monkeypatch, tmp_path):
    monkeypatch.setenv("HEADROOM_SOURCE", str(FIXTURE_LOGS))
    monkeypatch.setenv("HEADROOM_DATA", str(tmp_path / "data"))
    assert cli.main(["ingest"]) == 0
    out = capsys.readouterr().out
    assert "2 chats in 2 projects, 10 prompts, 5 replies, 1 sub-agent replies" in out
    assert "fix the bug" not in out  # never prints prompt text
    assert cli.main(["ingest"]) == 0
    assert "Read 0 log file(s)" in capsys.readouterr().out  # nothing new the second time
    assert cli.main(["ingest", "--rebuild"]) == 0
    assert "10 prompts" in capsys.readouterr().out
