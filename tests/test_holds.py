"""`headroom holds`: reading the mod's hold log and counting what happened next."""

import json
from datetime import UTC, datetime

from headroom import cli, platform
from headroom.analytics import holds


def write(folder, chat, entries, extra=""):
    folder.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps(e) for e in entries]
    (folder / f"{chat}.jsonl").write_text("\n".join(lines) + "\n" + extra, encoding="utf-8")


def entry(minute, event, **fields):
    return {"t": f"2026-12-04T09:{minute:02d}:00.000Z", "session": "x", "event": event, **fields}


def sample(folder):
    write(
        folder,
        "chat-a",
        [
            entry(1, "hold", kind="task", score10=1.4, met=1, missing=["where", "done", "context"]),
            entry(2, "sent_edited", kind="task", score10=5.7, met=4, verdict="nudge"),
            entry(3, "hold", kind="task", score10=2.9, met=2, missing=["done", "context"]),
            entry(4, "sent_same", via="enter"),
            entry(5, "tip", kind="task", score10=4.3, met=3),
        ],
        extra="not json\n{\"event\": \"unknown\", \"t\": \"x\"}\n",
    )
    write(
        folder,
        "chat-b",
        [
            entry(6, "skip", kind="task", score10=1.4, met=1),
            entry(7, "hold", kind="task", score10=1.4, met=1, missing=["where"]),
            entry(8, "sent_edited", kind="task", score10=1.4, met=1, verdict="hold"),
            entry(9, "hold", kind="rejection"),
            entry(10, "dismiss"),
            entry(11, "hold", kind="task", score10=0, met=0, missing=["goal"]),
        ],
    )


def test_counts_what_happened_after_each_hold(tmp_path):
    sample(tmp_path)
    s = holds.summarize(holds.read(tmp_path))

    assert s["chats"] == 2
    assert s["holds"] == 5
    assert (s["edited"], s["improved"], s["no_longer_weak"]) == (2, 1, 1)
    assert s["average_gain"] == 2.2  # (5.7 - 1.4 and 1.4 - 1.4) / 2 = 2.15, rounded
    assert (s["sent_unchanged"], s["dismissed"], s["unanswered"]) == (1, 1, 1)
    assert (s["skipped_with_marker"], s["tips"]) == (1, 1)
    assert dict(s["missing_at_hold"]) == {"context": 2, "done": 2, "where": 2, "goal": 1}
    assert (s["first"], s["last"]) == ("2026-12-04", "2026-12-04")


def test_damaged_lines_and_a_missing_folder_are_fine(tmp_path):
    sample(tmp_path)

    assert len(holds.read(tmp_path)) == 11
    assert holds.read(tmp_path / "nowhere") == []
    assert "nothing logged yet" in holds.report(holds.summarize([]))


def test_days_keeps_only_recent_entries(tmp_path):
    sample(tmp_path)
    entries = holds.read(tmp_path)

    assert holds.summarize(entries, days=1, now=datetime(2026, 12, 4, 12, tzinfo=UTC))["holds"] == 5
    assert holds.summarize(entries, days=1, now=datetime(2026, 12, 9, 12, tzinfo=UTC))["holds"] == 0


def test_the_command_prints_the_report(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(platform, "data_dir", lambda: tmp_path)
    sample(tmp_path / holds.LOG_DIR)

    assert cli.main(["holds"]) == 0
    out = capsys.readouterr().out
    assert "Prompts held: 5" in out
    assert "edited and sent" in out and "Average change after editing: +2.2" in out

    assert cli.main(["holds", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["holds"] == 5
    assert cli.main(["holds", "--days", "0"]) == 2


def test_a_gain_is_counted_only_between_scores_from_the_same_rules(tmp_path):
    """Scoring v5: a hold scored by rules version 4 (no `rules_version` in the log) and an
    edit scored by version 5 are on different scales, so no gain is worked out between them."""
    from headroom.rubric import RULES

    now = RULES.version
    write(tmp_path, "chat-a", [
        entry(1, "hold", kind="task", score10=1.4, met=1),  # version 4: before versions were logged
        entry(2, "sent_edited", kind="task", score10=3.7, met=3, verdict="nudge", rules_version=now),
        entry(3, "hold", kind="task", score10=1.2, met=1, rules_version=now),
        entry(4, "sent_edited", kind="task", score10=3.8, met=3, verdict="nudge", rules_version=now),
    ])
    s = holds.summarize(holds.read(tmp_path))
    assert (s["edited"], s["improved"], s["no_longer_weak"]) == (2, 1, 2)
    assert s["average_gain"] == 2.6
