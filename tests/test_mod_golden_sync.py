"""The mod's copy of the labelled examples must match the .jsonl files."""

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_mod_golden_cases_are_up_to_date():
    spec = importlib.util.spec_from_file_location("gen_mod_golden", ROOT / "scripts" / "gen_mod_golden.py")
    gen = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gen)

    assert gen.OUT.read_text(encoding="utf-8") == gen.render(), "run: python3 scripts/gen_mod_golden.py"
