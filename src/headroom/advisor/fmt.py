"""The one place numbers become text, so a template can only quote a number it was given."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal


def num(n: int | float) -> str:
    """A whole number with thousands separators: 1,234,567."""
    return f"{round(n):,}"


def approx(n: int | float) -> str:
    """Two significant figures with "about" when rounding changed the value; small values exact."""
    n = round(n)
    if abs(n) < 1000:
        return num(n)
    digits = len(str(abs(n)))
    rounded = round(n, -(digits - 2))
    return num(rounded) if rounded == n else f"about {num(rounded)}"


def _half_up(value: Decimal, places: int) -> Decimal:
    return value.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)


def short(n: int | float) -> str:
    """A big count at a glance, in the word guide's style: 950, 12.4k, 110k, 1.2M, 2.5B. Under 100 of
    a unit keeps one decimal (dropped when it is .0); a value that rounds up to 1000 moves up a unit.
    Halves round up (12,250 is 12.3k), as the Advisor page's own short() does with Math.round, so
    the page and `headroom advise` agree. Counts are never negative."""
    n = int(_half_up(Decimal(str(n)), 0))
    units = ((10**9, "B"), (10**6, "M"), (10**3, "k"))
    for i, (size, unit) in enumerate(units):
        if abs(n) < size:
            continue
        value = Decimal(n) / size
        rounded = _half_up(value, 0 if abs(value) >= 100 else 1)
        if abs(rounded) >= 1000 and i > 0:
            size, unit = units[i - 1]
            rounded = _half_up(Decimal(n) / size, 1)
        return f"{rounded:f}".removesuffix(".0") + unit
    return str(n)
