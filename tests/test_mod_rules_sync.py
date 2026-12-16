"""The mod's copy of the shared rule file must match src/headroom/rubric/rules.json."""

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _gen():
    spec = importlib.util.spec_from_file_location("gen_mod_rules", ROOT / "scripts" / "gen_mod_rules.py")
    gen = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gen)
    return gen


def test_mod_rules_are_up_to_date():
    gen = _gen()
    assert gen.OUT.read_text(encoding="utf-8") == gen.render(), "run: python3 scripts/gen_mod_rules.py"


def test_the_mod_has_no_rules_of_its_own():
    """Every rule the mod applies comes from the shared file: none written in its rule code."""
    import json
    import re

    rules = json.loads((ROOT / "src" / "headroom" / "rubric" / "rules.json").read_text(encoding="utf-8"))
    sources = [p["source"] for p in rules["patterns"].values()] + [p["source"] for p in rules["vague_goal"]]
    for name in ("rubric.ts", "gate.ts"):
        code = (ROOT / "mod" / "hooks" / name).read_text(encoding="utf-8")
        assert not re.search(r"=\s*/", code), f"{name} assigns a pattern; put it in rules.json"
        for source in sources:
            assert source not in code, f"{name} repeats a rule from rules.json"
