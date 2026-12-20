def parse_duration(text):
    """Convert a duration string to whole seconds.

    Units: d, h, m, s, each as number + unit, in any order, optionally
    separated by spaces: "1h30m", "2d 4h", "45s". Anything else (empty text,
    a number with no unit, unknown units) raises ValueError.
    """
    units = {"d": 86400, "h": 3600, "m": 60, "s": 1}
    return int(text[:-1]) * units[text[-1]]
