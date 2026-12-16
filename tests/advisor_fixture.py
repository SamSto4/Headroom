"""A made-up data folder in which all three advisor rules fire, for the CLI, page and fixture tests.
Synthetic numbers only: twelve chats in a project called "shop", dated yesterday so the default
7-day window holds them."""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

from test_cost_cards import _chat, _task, _turn

from headroom import store

CHATS = 12


def build_store(data: Path) -> None:
    """Each chat: a 30k startup (heavy), a first task that misses most points (Context among them),
    and a second task that carries 111k of the first (a long chat)."""
    data.mkdir(parents=True, exist_ok=True)
    day = (datetime.now(UTC) - timedelta(days=1)).strftime("%Y-%m-%d")
    conn = store.connect(data / store.DB_NAME)
    try:
        for n in range(CHATS):
            chat = f"c{n}"
            _chat(conn, chat, "shop")
            _task(conn, chat, 1, "09:00", met=2, day=day)
            _turn(conn, chat, 1, "09:01", write=30_000, out=500, day=day)
            _turn(conn, chat, 2, "09:02", read=140_000, out=1_000, day=day)
            _task(conn, chat, 2, "09:30", met=2, day=day)
            _turn(conn, chat, 3, "09:31", read=150_000, out=500, day=day)
            _turn(conn, chat, 4, "09:32", read=150_000, out=500, day=day)
        conn.commit()
    finally:
        conn.close()


def use_folders(monkeypatch, tmp_path: Path, with_store: bool = True) -> Path:
    """Point the app at a data folder, an empty source of logs and a Claude folder with two skills."""
    data = tmp_path / "data"
    source = tmp_path / "projects"
    source.mkdir()
    claude = tmp_path / "claude"
    for name in ("grill-me", "handoff"):
        (claude / "skills" / name).mkdir(parents=True)
        (claude / "skills" / name / "SKILL.md").write_text("made up\n", encoding="utf-8")
    monkeypatch.setenv("HEADROOM_DATA", str(data))
    monkeypatch.setenv("HEADROOM_SOURCE", str(source))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(claude))
    os.makedirs(data, exist_ok=True)
    if with_store:
        build_store(data)
    return data
