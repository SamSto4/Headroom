"""The days Claude Code's own stats cache says it counted: dates only.

Claude Code keeps `stats-cache.json` beside its `projects` folder, and its day-by-day list outlives
the chat logs it clears. Headroom reads that list for one thing: which days Claude Code recorded
activity on, so the Analytics page can name the days it has no chats left to count. It reads no
number from the file (the cache adds up every log line, so its totals run higher than Headroom's
and would not match), nothing else in it, and it changes nothing.

This file is a second source, beside the chat logs in `~/.claude/projects/`. The file is Claude Code's own
and not documented, so anything unexpected in it means "no answer", never an error: the page then
says only where Headroom's data starts.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from headroom.analytics import logs

CACHE = "stats-cache.json"
MAX_BYTES = 8 * 1024 * 1024  # a year of days is a few kilobytes; anything far bigger is not this file


def days(claude_dir: Path) -> set[str] | None:
    """The days (local, "2026-03-09") on which Claude Code recorded tokens, from `claude_dir`'s cache.

    None when there is no usable answer: no file, an unreadable or oversized one, or a shape other
    than a list of {"date": day, "tokensByModel": {model: count}}. One odd row counts as an odd file.
    An empty set is an answer: the cache lists no days yet."""
    path = Path(claude_dir) / CACHE
    try:
        if path.stat().st_size > MAX_BYTES:
            return None
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    rows = doc.get("dailyModelTokens") if isinstance(doc, dict) else None
    if not isinstance(rows, list):
        return None
    found: set[str] = set()
    for row in rows:
        counted = _counted(row)
        if counted is None:
            return None
        if counted:
            found.add(counted)
    return found


def _counted(row) -> str | None:
    """A row's day when it recorded tokens, "" when it recorded none, None when it is not a row."""
    if not isinstance(row, dict) or not isinstance(row.get("date"), str):
        return None
    models = row.get("tokensByModel")
    if not isinstance(models, dict):
        return None
    try:
        day = date.fromisoformat(row["date"]).isoformat()
    except ValueError:
        return None
    tokens = 0
    for count in models.values():
        if isinstance(count, bool) or not isinstance(count, (int, float)):
            return None
        tokens += count if count > 0 else 0  # a NaN or a negative adds nothing
    return day if tokens else ""


def days_beside(projects: Path | None = None) -> set[str] | None:
    """`days` for the Claude Code folder that holds `projects` (the one Headroom was given, else the
    real one, which `CLAUDE_CONFIG_DIR` moves). A demo or a test, pointed at its own folder, so never
    reads the real one."""
    return days((Path(projects) if projects else logs.projects_dir()).parent)
