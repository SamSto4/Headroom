"""Checks on the made-up Claude Code logs themselves (ported from Pompy's test_fixtures.py)."""

import json
from pathlib import Path

LOGS = Path(__file__).parent / "fixtures" / "claude_logs"
EXPECTED = json.loads((LOGS / "expected.json").read_text(encoding="utf-8"))


def _all_records():
    for path in (LOGS / "projects").rglob("*.jsonl"):
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                yield json.loads(line)  # every line must be valid JSON


def test_every_line_is_valid_json():
    assert sum(1 for _ in _all_records()) > 30


def test_answer_key_points_at_real_records():
    uuids = {r.get("uuid") for r in _all_records()}
    for uuid in list(EXPECTED["prompts"]) + list(EXPECTED["skipped_because"]):
        assert uuid in uuids, f"{uuid} is in expected.json but not in any fixture"


def test_every_user_record_is_classified():
    """Each user record must be listed as either a prompt or a skip, so nothing is untested."""
    classified = set(EXPECTED["prompts"]) | set(EXPECTED["skipped_because"])
    user_uuids = {r["uuid"] for r in _all_records() if r.get("type") == "user"}
    assert user_uuids == classified
