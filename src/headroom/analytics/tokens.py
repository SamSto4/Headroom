"""Token counting: every reply's own numbers, read from Headroom's store.

Ported from Pompy's `tokens.py`: its counting rules, not its dashboard shapes.

- **Nothing is estimated.** Each reply carries the four counts Claude reported (cache read,
  cache write, uncached input, output), stored once per reply.
- **Each reply is credited to one prompt:** the latest prompt sent before it in the same chat.
  `prompt_no` is how many prompts the chat had by then (typed text, /commands, shell commands and
  accepted suggestions all count: each one starts a reply).
- **Sub-agents are counted apart but rolled up:** a helper's replies are marked `helper`, keep
  their own context id (`<chat>/<agent>`), and count toward the project of the chat that started
  them.

The rows have the `Reply` shape from `logs.py`, so every analytics component works unchanged.
"""

from __future__ import annotations

import sqlite3
from bisect import bisect_right
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from headroom.analytics.logs import Reply, _model


def read_replies(conn: sqlite3.Connection) -> list[Reply]:
    """Every reply in the store (the user's chats and their sub-agents), oldest first."""
    project = projects(conn)
    prompt_times: dict[str, list[datetime]] = defaultdict(list)
    for session_id, ts in conn.execute("SELECT session_id, ts FROM prompts"):
        when = _time(ts)
        if when is not None:
            prompt_times[session_id].append(when)
    for times in prompt_times.values():
        times.sort()

    replies: list[Reply] = []
    for row in conn.execute(
        """SELECT message_id, session_id, ts, input_tokens, output_tokens, cache_read_tokens,
                  cache_creation_tokens, cache_write_1h_tokens, model FROM turns"""
    ):
        mid, chat, ts, inp, out, read, write, write_1h, model = row
        when = _time(ts)
        if when is None:
            continue
        number = bisect_right(prompt_times.get(chat, []), when)
        replies.append(
            Reply(mid, chat, chat, project.get(chat, ""), False, when,
                  read or 0, write or 0, inp or 0, out or 0, write_1h or 0, number, _model(model))
        )
    for row in conn.execute(
        """SELECT message_id, session_id, agent_id, ts, input_tokens, output_tokens,
                  cache_read_tokens, cache_creation_tokens, cache_write_1h_tokens, model FROM agent_turns"""
    ):
        mid, chat, agent, ts, inp, out, read, write, write_1h, model = row
        when = _time(ts)
        if when is None:
            continue
        replies.append(
            Reply(mid, chat, f"{chat}/{agent}", project.get(chat, ""), True, when,
                  read or 0, write or 0, inp or 0, out or 0, write_1h or 0, 0, _model(model))
        )
    return sorted(replies, key=lambda r: r.ts)


def projects(conn: sqlite3.Connection) -> dict[str, str]:
    """Each chat's project: its folder's name. A chat that logged no folder takes the name of
    another chat in the same log folder, else the last name in the log folder's own name
    (`store.folder_name`). A name only, never a path: the log folder's name encodes the whole path."""
    from headroom.store import folder_name

    folder_of: dict[str, str] = {}  # chat -> its log folder (the encoded path; never shown)
    for key, session_id in conn.execute("SELECT source_path, session_id FROM files"):
        folder_of[session_id] = key.split("/", 1)[0]
    for key, in conn.execute("SELECT path FROM agent_files"):
        parts = key.split("/")
        if len(parts) >= 2:
            folder_of.setdefault(parts[1], parts[0])
    named = {session_id: name for session_id, name in conn.execute("SELECT session_id, project_name FROM sessions") if name}
    by_folder: dict[str, str] = {}
    for session_id, name in sorted(named.items()):
        if session_id in folder_of:
            by_folder.setdefault(folder_of[session_id], name)
    names = {chat: by_folder.get(folder) or folder_name(folder) for chat, folder in folder_of.items()}
    names.update(named)
    return names


def _time(value) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        ts = datetime.fromisoformat(value)  # Python 3.11+ reads the "Z"
    except ValueError:
        return None
    return ts if ts.tzinfo else None


def load(source: Path | None = None, data: Path | None = None) -> list[Reply]:
    """Bring the store up to date with Claude Code's logs (new lines only), then read it.
    This is what the Analytics page uses."""
    from headroom import ingest, store

    data = data or ingest.data_dir()
    ingest.ingest(source, data)
    conn = store.connect(data / store.DB_NAME)
    try:
        return read_replies(conn)
    finally:
        conn.close()
