import re

_UNITS = {"d": 86400, "h": 3600, "m": 60, "s": 1}
_PART = re.compile(r"(\d+)([dhms])")


def parse_duration(text):
    """Convert a duration string to whole seconds.

    Units: d, h, m, s, each as number + unit, in any order, optionally
    separated by spaces: "1h30m", "2d 4h", "45s". Anything else (empty text,
    a number with no unit, unknown units) raises ValueError.
    """
    body = text.strip()
    if not body or not re.fullmatch(r"(?:\d+[dhms]\s*)+", body):
        raise ValueError(f"bad duration: {text!r}")
    return sum(int(n) * _UNITS[u] for n, u in _PART.findall(body))
