"""Load `rules.json`: the router's tunable weights, thresholds and word lists.

Everything in the file is a PLACEHOLDER until the router is replayed over real history.
Patterns are Python regular expressions, case-insensitive.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path


@dataclass(frozen=True)
class LargeClass:
    name: str
    points: int
    label: str
    patterns: tuple[re.Pattern, ...]


@dataclass(frozen=True)
class Rules:
    version: int
    calibrated: bool
    thresholds: dict
    points: dict
    large_classes: tuple[LargeClass, ...]
    large_class_cap: int
    patterns: dict[str, tuple[re.Pattern, ...]]
    stopwords: frozenset[str]
    foreign_stopwords: frozenset[str]
    skill_hints: dict[str, str]

    def matches(self, name: str, text: str) -> bool:
        return any(p.search(text) for p in self.patterns[name])


def _compile(patterns: list[str]) -> tuple[re.Pattern, ...]:
    return tuple(re.compile(p, re.IGNORECASE | re.MULTILINE) for p in patterns)


@lru_cache(maxsize=1)
def load() -> Rules:
    raw = json.loads(Path(__file__).with_name("rules.json").read_text(encoding="utf-8"))  # not importlib.resources: slow to import
    return Rules(
        version=raw["version"],
        calibrated=raw["calibrated"],
        thresholds=raw["thresholds"],
        points=raw["points"],
        large_classes=tuple(
            LargeClass(name, c["points"], c["label"], _compile(c["patterns"])) for name, c in raw["large_classes"].items()
        ),
        large_class_cap=raw["large_class_cap"],
        patterns={k: _compile(v) for k, v in raw["patterns"].items()},
        stopwords=frozenset(raw["english_stopwords"]),
        foreign_stopwords=frozenset(raw["foreign_stopwords"]),
        skill_hints=raw["skill_hints"],
    )
