"""The Home page's numbers, one part per card: the point missed most, the
newest task's score and the point it missed, and this week at a glance (tokens day by day, limit
hits, nudges, holds). Counts, scores and dates only, never prompt text or project names.

Built on `analytics/scores.py` (the `prompt_scores` table `headroom ingest` fills). With no scored
task yet the answer is the "no data" shape, never an error; this week's parts are built anyway, so
the Tokens and Usage limits cards show without a scored task.
"""

from __future__ import annotations

import sqlite3
from datetime import UTC, date, datetime, time
from pathlib import Path

from headroom.analytics import (
    components,
    holds,
    limits,
    nudges,
    period,
    roadmap,
    scores,
    tokens,
)
from headroom.web.steps import BY_POINT, STEPS

LATEST = 1  # Home shows the newest task only
WEEK = 7  # days in "This week"

# What the coach did with a task, in the page's words (prompt_scores.verdict).
VERDICTS = {"hold": "Held", "nudge": "Tip", "silent": "Clear", "pass": "Small task"}

NO_DATA = {
    "status": "no data",
    "message": "No data yet. Headroom scores the tasks you type in Claude Code. "
    "Use Claude Code for a while, or run headroom ingest, then open this page again.",
}


def build(conn: sqlite3.Connection) -> dict:
    """How many tasks are scored, the point missed most and the newest task."""
    summary = scores.summarize(conn)
    if not summary["tasks"]:
        return dict(NO_DATA)
    top = next((m for m in summary["most_missed"] if m["missed"]), None)
    return {
        "status": "ok",
        "tasks": summary["tasks"],
        # The point missed most (an empty list when every task met all seven).
        "most_missed": [
            {
                "point": top["point"],
                "label": top["label"],
                "missed": top["missed"],
                "share": round(100 * top["missed"] / summary["tasks"]),
                # The point's one-line meaning, the text Profile shows under it.
                "meaning": BY_POINT[top["point"]].check if top["point"] in BY_POINT else "",
            }
        ]
        if top
        else [],
        "latest": latest(conn),
        "last_scored": last_scored(conn),
    }


def latest(conn: sqlite3.Connection, limit: int = LATEST) -> list[dict]:
    """The newest scored tasks: when, score, what the coach did and the first point missed. No words."""
    columns = ", ".join(f's."{s.point}"' for s in STEPS)
    rows = conn.execute(
        f"""SELECT p.ts, s.score10, s.verdict, {columns}
            FROM prompt_scores s JOIN prompts p ON p.uuid = s.uuid
            WHERE s.role = 'task' AND s.score10 IS NOT NULL
            ORDER BY p.ts DESC LIMIT ?""",
        (limit,),
    ).fetchall()
    return [
        {
            "when": _when(r[0]),
            "score": r[1],
            "verdict": VERDICTS.get(r[2], r[2]),
            "missed": _first_missed(r[2], r[3:]),
        }
        for r in rows
    ]


def last_scored(conn: sqlite3.Connection) -> dict | None:
    """The newest task scored on the seven points (not a small task): its score and day, or None.
    Home shows it under a small newest task, which has no score of its own."""
    row = conn.execute(
        """SELECT p.ts, s.score10 FROM prompt_scores s JOIN prompts p ON p.uuid = s.uuid
           WHERE s.role = 'task' AND s.verdict != 'pass' AND s.score10 IS NOT NULL
           ORDER BY p.ts DESC LIMIT 1"""
    ).fetchone()
    if row is None:
        return None
    return {"score": row[1], "day": _when(row[0]).rsplit(", ", 1)[0]}


def setup(conn: sqlite3.Connection) -> dict | None:
    """Whether Headroom has read any prompt at all, so an empty Home can say nothing was read yet.
    None when the store can't be read (the page then keeps its usual "no data yet" text).

    It does not ask the `claude` command whether the coach is installed: that takes over a second
    and a failed call reads the same as "not installed"."""
    try:
        return {"any_prompt": bool(conn.execute("SELECT EXISTS (SELECT 1 FROM prompts)").fetchone()[0])}
    except Exception:  # noqa: BLE001 (Home must fail soft)
        return None


def _first_missed(verdict: str, met: tuple) -> dict | None:
    """The first point the task missed, in rubric order; None when all are met or for a small task."""
    if verdict == "pass":
        return None
    for step, value in zip(STEPS, met, strict=True):
        if value == 0:
            return {"point": step.point, "title": step.title}
    return None


def _when(ts: str | None) -> str:
    """'Mon 7 Dec, 09:41' in this computer's time, from the UTC time Claude Code wrote."""
    if not ts:
        return ""
    try:
        moment = datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone()
    except ValueError:
        return ts[:10]
    return f"{moment:%a} {moment.day} {moment:%b}, {moment:%H:%M}"


short = components.short  # a big count at a glance, the same on Home and Analytics


def week(conn: sqlite3.Connection, data: Path, now: datetime) -> dict:
    """This week at a glance. Each part fails alone: a broken part is None, never an error."""

    def guarded(part):
        try:
            return part()
        except Exception:  # noqa: BLE001 (Home must fail soft)
            return None

    replies = guarded(lambda: tokens.read_replies(conn)) or []

    def token_part() -> dict | None:
        built = roadmap.build(replies, now=now.astimezone(), days=WEEK)
        if built["empty"]:
            return None
        total = built["total"]
        return {
            "total": total["total"],
            "total_short": short(total["total"]),
            "change_pct": built["change_pct"],
            "cached_share": round(100 * total["cached"] / total["total"]) if total["total"] else None,
            "days": _bars(built["parts"], now.astimezone()),
        }

    def hold_part() -> dict:
        h = holds.summarize(holds.read(data / holds.LOG_DIR), WEEK, now)
        return {k: h[k] for k in ("holds", "edited", "sent_unchanged", "dismissed")}

    def nudge_part() -> dict:
        n = nudges.build(nudges.read(data / nudges.LOG_DIR), WEEK, now)
        return {
            "shown": sum(x["shown"] for x in n["nudges"]),
            "accepted": sum(x["accepted_shown"] for x in n["nudges"]),
        }

    def limit_part() -> dict:
        return {"hits": limits.summarize(conn, days=WEEK, now=now)["hits"]}

    return {
        "tokens": guarded(token_part),
        "holds": guarded(hold_part),
        "nudges": guarded(nudge_part),
        "limits": guarded(limit_part),
    }


def _bars(parts: dict, now: datetime) -> list[dict]:
    """The card's bars, oldest first: the same days as the Analytics chart's line (period.series).
    The week is the last 7 x 24 hours, so the first bar is a part day, from the window's start
    to its midnight; with it the bars add up to the card's total. `since` is that
    start ("17:30") on the part day, None on whole days."""
    start = period.start(WEEK, now).astimezone(now.tzinfo)
    new = {p["t"]: p["value"] for p in parts["new"]["points"]}
    out = []
    for p in parts["cached"]["points"]:
        day = date.fromisoformat(p["t"])
        part = day == start.date() and start.time() != time.min
        out.append({
            "date": p["t"],
            "label": day.strftime("%a"),
            "cached": p["value"],
            "new": new.get(p["t"], 0),
            "since": f"{start:%H:%M}" if part else None,
        })
    return out


def load(source: Path | None = None, data: Path | None = None, now: datetime | None = None) -> dict:
    """Bring the store up to date with Claude Code's logs, then build Home's numbers."""
    from headroom import ingest, store

    data = data or ingest.data_dir()
    paused = ingest.ingest(source, data).paused
    conn = store.connect(data / store.DB_NAME)
    try:
        now = now or datetime.now(UTC)
        built = build(conn)
        built["week"] = week(conn, data, now)
        built["setup"] = setup(conn)
        built["paused"] = paused
        return built
    finally:
        conn.close()
