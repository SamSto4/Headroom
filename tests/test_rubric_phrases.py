"""Checks the format of the rubric phrase bank (tests/fixtures/rubric_phrases.jsonl).

The bank is the labelled list of phrasings that must and must not count for each point,
written before the rule changes (labels before rules). These tests check its
format, and that rules version 4 recognises it (measured by scripts/measure_rubric.py on the
agreed labels): every point misses under 15% of its must-count phrasings, and no
point's false hits rise above the rules-version-3 baseline.
"""
import importlib.util
import json
import re
from collections import Counter
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
FIXTURE = ROOT / "tests" / "fixtures" / "rubric_phrases.jsonl"
SCRIPT = ROOT / "scripts" / "measure_rubric.py"
POINTS = {"goal", "where", "context", "done", "example", "constraints", "plan"}
FIELDS = {"id", "point", "text", "should_count", "why", "label_status"}
MIN_TRUE, MIN_FALSE = 25, 10
MAX_MISSED_SHARE = 0.15  # every point misses under 15% of its must-count phrasings
# False hits at rules version 3 on the agreed labels (python3 scripts/measure_rubric.py --status agreed):
# rules version 4 must not rise above any of them.
BASELINE_FALSE_HITS = {"goal": 6, "where": 7, "context": 7, "done": 7, "example": 8, "constraints": 9, "plan": 7}

LINES = [line for line in FIXTURE.read_text(encoding="utf-8").splitlines() if line.strip()]
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
LINK = re.compile(r"https?://([^/\s\"']+)", re.IGNORECASE)
PUBLIC_EXAMPLE_HOSTS = {"example.com", "example.org", "example.net", "localhost", "127.0.0.1"}
RESERVED_SUFFIX = ".test"  # reserved for testing (RFC 2606), never a real host


def entries() -> list[dict]:
    return [json.loads(line) for line in LINES]


def test_every_line_is_a_json_object():
    for number, line in enumerate(LINES, 1):
        entry = json.loads(line)
        assert isinstance(entry, dict), f"line {number} is not an object"


def test_fields_and_types():
    for entry in entries():
        assert set(entry) == FIELDS, entry.get("id")
        assert isinstance(entry["id"], str) and entry["id"]
        assert isinstance(entry["text"], str) and entry["text"].strip(), entry["id"]
        assert isinstance(entry["why"], str) and entry["why"].strip(), entry["id"]
        assert isinstance(entry["should_count"], bool), entry["id"]


def test_ids_unique_and_named_after_their_point():
    ids = [e["id"] for e in entries()]
    assert len(ids) == len(set(ids))
    for entry in entries():
        assert re.fullmatch(rf"{entry['point']}-\d+", entry["id"]), entry["id"]


def test_point_names_valid():
    assert {e["point"] for e in entries()} == POINTS


def test_label_status_valid():
    assert {e["label_status"] for e in entries()} <= {"draft", "agreed"}


def test_texts_unique_within_a_point():
    pairs = Counter((e["point"], e["text"]) for e in entries())
    assert [p for p, n in pairs.items() if n > 1] == []


@pytest.mark.parametrize("point", sorted(POINTS))
def test_enough_phrasings_per_point(point):
    rows = [e for e in entries() if e["point"] == point]
    assert sum(e["should_count"] for e in rows) >= MIN_TRUE
    assert sum(not e["should_count"] for e in rows) >= MIN_FALSE


def test_no_email_addresses_or_private_links():
    for number, line in enumerate(LINES, 1):
        assert not EMAIL.search(line), f"line {number} has an email address"
        for host in LINK.findall(line):
            host = host.split(":")[0].lower()
            allowed = host in PUBLIC_EXAMPLE_HOSTS or host.endswith(RESERVED_SUFFIX)
            assert allowed, f"line {number} links to {host}"


def _measure():
    spec = importlib.util.spec_from_file_location("measure_rubric", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.measure(module.load_bank(FIXTURE, status="agreed"))


def test_the_measured_set_is_big_enough():
    result = _measure()
    small = {
        p: (r["should_count"], r["should_not_count"])
        for p, r in result["points"].items()
        if r["should_count"] < MIN_TRUE or r["should_not_count"] < MIN_FALSE
    }
    assert small == {}  # an empty or thin agreed set must not pass the release gate


def test_rules_recognise_the_bank():
    result = _measure()
    assert result["rules_version"] >= 4
    too_many = {
        p: f"{r['missed']}/{r['should_count']}"
        for p, r in result["points"].items()
        if r["missed_share"] > MAX_MISSED_SHARE
    }
    assert too_many == {}


def test_false_hits_do_not_rise():
    result = _measure()
    risen = {p: r["false_hits"] for p, r in result["points"].items() if r["false_hits"] > BASELINE_FALSE_HITS[p]}
    assert risen == {}
