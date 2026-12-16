"""Headroom's 7-point rubric (docs/rubric.md).

- `rules.json`: the ONE rule file, shared with the mod (copied into the mod by
  `scripts/gen_mod_rules.py`, because the mod cannot open files while it runs).
- `rules.py`: loads it and compiles each pattern the way JavaScript reads it.
- `engine.py`: the engine (score, complex check, decision).
"""

from headroom.rubric.rules import RULES, Rules, load

__all__ = ["RULES", "Rules", "load"]
