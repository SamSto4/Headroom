"""The timeframe of an analytics number: where its window starts. One definition for every card.

`days` is the period every data function takes:

- an int N: the last N x 24 hours up to now (7d, 30d; `headroom holds --days N`);
- `TODAY`: since midnight in the computer's local time zone, not the last 24 hours;
- None: everything kept.

Stored times are UTC ISO strings, so the start is turned into UTC before it is compared.
`now()` is the one clock the analytics read when no moment is passed in; tests replace it.

`series()` is the line on the Analytics page's big card: a card's number per hour
since local midnight on Day, else per local day from the day the window starts (so it holds every
event the number counts) or, for everything, from the first event, at most `SERIES_CAP` days. Every
card's line is made by it.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Iterable
from datetime import UTC, datetime, time, timedelta, tzinfo

TODAY = "today"  # a JSON-safe marker: it is echoed back as the card's `days`

Days = int | str | None

SERIES_CAP = 365  # a line over everything kept shows at most a year of days


def now() -> datetime:
    """The current moment, in UTC."""
    return datetime.now(UTC)


def length(days: int | str) -> timedelta:
    """How long one period is: N x 24 hours, or one day for today (for "the period before")."""
    return timedelta(days=1 if days == TODAY else days)


def start(days: Days, at: datetime | None = None, tz: tzinfo | None = None) -> datetime | None:
    """When the window up to `at` (default: `now()`) begins, in UTC; None for everything.

    A naive `at` is UTC. `tz` is the local zone for today's midnight; None is the computer's own."""
    if days is None:
        return None
    at = at or now()
    if at.tzinfo is None:
        at = at.replace(tzinfo=UTC)
    if days == TODAY:
        local_day = at.astimezone(tz).date()
        midnight = datetime.combine(local_day, time.min)  # naive, so a DST day gets its own offset
        midnight = midnight.replace(tzinfo=tz) if tz is not None else midnight.astimezone()
        return midnight.astimezone(UTC)
    return (at - timedelta(days=days)).astimezone(UTC)


def since(days: Days, at: datetime | None = None, tz: tzinfo | None = None) -> str | None:
    """`start` as the text stored times are compared with ("2026-12-07T05:00:00"), or None."""
    moment = start(days, at, tz)
    return None if moment is None else moment.strftime("%Y-%m-%dT%H:%M:%S")


def parse(ts: datetime | str | None) -> datetime | None:
    """A stored time (ISO text, "Z" or not) or a datetime, as an aware UTC moment. Naive is UTC."""
    if isinstance(ts, str):
        try:
            ts = datetime.fromisoformat(ts)
        except ValueError:
            return None
    if not isinstance(ts, datetime):
        return None
    return ts.replace(tzinfo=UTC) if ts.tzinfo is None else ts.astimezone(UTC)


def _total(values: list) -> float:
    return sum(values)


def series(
    events: Iterable[tuple[datetime | str | None, object]],
    days: Days,
    at: datetime | None = None,
    tz: tzinfo | None = None,
    reduce: Callable[[list], object] = _total,
    previous: bool = False,
) -> dict:
    """A card's number over the timeframe, for its line: {"unit": "hour" | "day", "points": [{"t", "value"}]}.

    `events` are (time, value) pairs; those in the window (`start` < time <= `at`) are put in their
    local hour (Day) or local day, and each bucket's values become its point by `reduce` (default:
    their sum, 0 for none; a card may answer None for "nothing to show that day"). The line covers
    the number's own window: it starts on the local day the window starts, so a week
    is 8 points, the first a part day, and every event the number counts is on it. Everything starts
    on the first event's day, at most `SERIES_CAP` days back; `capped` says whether days were left
    off. With `previous`, the sum of the values in the same stretch one period earlier and the
    change on it (in %, None with nothing before) are added; never for everything."""
    at = parse(at) or now()
    local = at.astimezone(tz)
    begin = start(days, at, tz)
    rows = [(when, v) for t, v in events if (when := parse(t)) is not None]
    mine = [(w, v) for w, v in rows if (begin is None or w > begin) and w <= at]
    hourly = days == TODAY
    if hourly:
        keys = [f"{local.date().isoformat()}T{h:02d}:00" for h in range(local.hour + 1)]
    else:
        if days is None:
            first = min((w.astimezone(tz).date() for w, _ in mine), default=local.date())
            earliest = local.date() - timedelta(days=SERIES_CAP - 1)
            capped, first = first < earliest, max(first, earliest)
        else:
            first = begin.astimezone(tz).date()
        keys = [(first + timedelta(days=n)).isoformat() for n in range((local.date() - first).days + 1)]
    buckets: dict[str, list] = defaultdict(list)
    for w, v in mine:
        lw = w.astimezone(tz)
        buckets[f"{lw.date().isoformat()}T{lw.hour:02d}:00" if hourly else lw.date().isoformat()].append(v)
    out: dict = {"unit": "hour" if hourly else "day", "points": [{"t": k, "value": reduce(buckets.get(k, []))} for k in keys]}
    if days is None:
        out["capped"] = capped
    if previous and days is not None:
        back = length(days)
        before = sum(v for w, v in rows if begin - back < w <= at - back)
        now_total = sum(v for _, v in mine)
        out["previous"] = before
        out["change_pct"] = round(100 * (now_total - before) / before, 1) if before else None
    return out
