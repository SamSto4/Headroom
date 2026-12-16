"""Measure how many phrasings in the rubric phrase bank the rules recognise.

The phrase bank (tests/fixtures/rubric_phrases.jsonl) lists, per point, phrasings a user adds
to a prompt that must count for that point and phrasings that must not. Each phrase is added
to a weak base task, BASE + ". " + phrase, and scored with the real engine (`decide()`). A
phrase is recognised when its point is met after it is added and was not met before.

Goal is the exception: BASE ("build a settings page") already meets Goal with "build", so
nothing could be measured. Goal phrases go on GOAL_BASE instead, the neutral base the first
measurement used. A prompt the engine bypasses (no score) counts as "not met": the user
sees no score for it.

Run it from the repository root (standard library plus headroom only, no network):

    python3 scripts/measure_rubric.py           # summary, then the misses and false hits
    python3 scripts/measure_rubric.py --json    # the numbers as JSON
    python3 scripts/measure_rubric.py --status agreed   # only the agreed labels

The target: every point misses under 15% of its must-count phrasings and false hits don't rise.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BANK = ROOT / "tests" / "fixtures" / "rubric_phrases.jsonl"
BASE = "build a settings page"
GOAL_BASE = "the settings page for the dashboard"
POINTS = ["goal", "where", "context", "done", "example", "constraints", "plan"]


def _engine():
    """The engine's `decide` and rules version; falls back to src/ when headroom is not installed."""
    try:
        from headroom.rubric import engine
    except ImportError:
        sys.path.insert(0, str(ROOT / "src"))
        from headroom.rubric import engine
    return engine.decide, engine.RULES.version


STATUSES = ("agreed", "draft", "all")


def load_bank(path: Path = BANK, status: str = "all") -> list[dict]:
    """The phrase bank, one entry per non-empty line. `status`: keep only entries whose
    `label_status` is "agreed" or "draft"; "all" keeps every entry."""
    if status not in STATUSES:
        raise ValueError(f"status must be one of {STATUSES}, not {status!r}")
    entries = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    return [e for e in entries if status == "all" or e.get("label_status") == status]


def base_for(point: str) -> str:
    return GOAL_BASE if point == "goal" else BASE


def measure(entries: list[dict]) -> dict:
    """Per point: must-count phrases recognised, must-not phrases that wrongly count, and which."""
    decide, version = _engine()

    def met(text: str, point: str) -> bool:
        decision = decide(text, None)
        return decision.score is not None and decision.score.points[point].met

    points = {}
    for point in POINTS:
        base = base_for(point)
        before = met(base, point)
        should = [e for e in entries if e["point"] == point and e["should_count"]]
        should_not = [e for e in entries if e["point"] == point and not e["should_count"]]

        def counts(entry: dict, point: str = point, base: str = base, before: bool = before) -> bool:
            return not before and met(f"{base}. {entry['text']}", point)

        misses = [e for e in should if not counts(e)]
        false_hits = [e for e in should_not if counts(e)]
        points[point] = {
            "base": base,
            "met_before": before,
            "should_count": len(should),
            "recognised": len(should) - len(misses),
            "missed": len(misses),
            "missed_share": round(len(misses) / len(should), 3) if should else 0.0,
            "should_not_count": len(should_not),
            "false_hits": len(false_hits),
            "misses": [{"id": e["id"], "text": e["text"]} for e in misses],
            "false_hit_list": [{"id": e["id"], "text": e["text"]} for e in false_hits],
        }
    return {"rules_version": version, "phrases": len(entries), "points": points}


def _one_line(text: str) -> str:
    return text.replace("\n", "\\n")


def summary(result: dict) -> str:
    rows = [
        (
            f"Rubric phrase bank: {len(result['points'])} points, {result['phrases']} phrases, "
            f"rules version {result['rules_version']}"
        ),
        f'Base: "{BASE}" (Goal: "{GOAL_BASE}", since the base already meets Goal)',
        "",
        f"{'point':<12} {'recognised':>14} {'missed':>8} {'false hits':>11}",
    ]
    for point, r in result["points"].items():
        recognised = f"{r['recognised']}/{r['should_count']}"
        share = f"{r['missed_share'] * 100:.0f}%"
        false_hits = f"{r['false_hits']}/{r['should_not_count']}"
        rows.append(f"{point:<12} {recognised:>14} {share:>8} {false_hits:>11}")
    total_should = sum(r["should_count"] for r in result["points"].values())
    total_rec = sum(r["recognised"] for r in result["points"].values())
    total_not = sum(r["should_not_count"] for r in result["points"].values())
    total_false = sum(r["false_hits"] for r in result["points"].values())
    missed_all = (1 - total_rec / total_should) * 100 if total_should else 0.0
    rows.append(f"{'all':<12} {f'{total_rec}/{total_should}':>14} "
                f"{missed_all:>7.0f}% {f'{total_false}/{total_not}':>11}")
    return "\n".join(rows)


def details(result: dict) -> str:
    rows = []
    for point, r in result["points"].items():
        if r["misses"]:
            rows.append(f"\n{point}: not recognised ({r['missed']})")
            rows += [f"  {m['id']:<16} {_one_line(m['text'])}" for m in r["misses"]]
        if r["false_hit_list"]:
            rows.append(f"\n{point}: wrongly counted ({r['false_hits']})")
            rows += [f"  {m['id']:<16} {_one_line(m['text'])}" for m in r["false_hit_list"]]
    return "\n".join(rows)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--json", action="store_true", help="print the numbers as JSON")
    parser.add_argument("--bank", type=Path, default=BANK, help="phrase bank to measure")
    parser.add_argument(
        "--status", choices=STATUSES, default="all", help="measure only agreed or draft labels (default: all)"
    )
    args = parser.parse_args(argv)
    result = measure(load_bank(args.bank, args.status))
    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        print(summary(result))
        print(details(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
