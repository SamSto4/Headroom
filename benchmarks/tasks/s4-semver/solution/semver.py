import re

_SEMVER = re.compile(r"(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z.-]+))?(?:\+[0-9A-Za-z.-]+)?")


def _parse(text):
    m = _SEMVER.fullmatch(text)
    if not m:
        raise ValueError(f"bad version: {text!r}")
    major, minor, patch, pre = m.groups()
    return (int(major), int(minor), int(patch)), (pre.split(".") if pre else None)


def _cmp(x, y):
    return (x > y) - (x < y)


def compare_versions(a, b):
    (core_a, pre_a), (core_b, pre_b) = _parse(a), _parse(b)
    if core_a != core_b:
        return _cmp(core_a, core_b)
    if pre_a is None or pre_b is None:
        return _cmp(pre_a is None, pre_b is None)
    for x, y in zip(pre_a, pre_b):
        if x == y:
            continue
        if x.isdigit() and y.isdigit():
            return _cmp(int(x), int(y))
        if x.isdigit() != y.isdigit():
            return -1 if x.isdigit() else 1
        return _cmp(x, y)
    return _cmp(len(pre_a), len(pre_b))
