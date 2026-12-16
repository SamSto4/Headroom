"""Nudges that helped: reading the mod's nudge events and comparing shown with held back."""

import json
from datetime import UTC, datetime, timezone

from headroom.analytics import components, nudges
from headroom.analytics.logs import Reply

NOW = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)


def entry(event, nudge_id="caveman-at-80", shown=True, t="2026-12-05T10:00:00Z", **extra):
    return {"t": t, "session": "chat", "event": event, "nudge_id": nudge_id, "skill": "caveman", "shown": shown, **extra}


def many(shown, accepted_of_shown, held, accepted_of_held):
    out = []
    for i in range(shown):
        out.append(entry("nudge", shown=True))
        out.append(entry("nudge_accepted" if i < accepted_of_shown else "nudge_ignored", shown=True))
    for i in range(held):
        out.append(entry("nudge", shown=False))
        out.append(entry("nudge_accepted" if i < accepted_of_held else "nudge_ignored", shown=False))
    return out


def test_counts_and_rates_per_nudge():
    result = nudges.build(many(shown=10, accepted_of_shown=6, held=5, accepted_of_held=1))
    n = result["nudges"][0]
    assert (n["shown"], n["held_back"], n["accepted_shown"], n["accepted_held_back"]) == (10, 5, 6, 1)
    assert n["shown_rate"] == 0.6 and n["held_back_rate"] == 0.2 and n["lift"] == 0.4
    assert n["verdict"] == "helped"


def test_too_early_until_both_groups_have_enough():
    assert nudges.build(many(10, 6, 2, 0))["nudges"][0]["verdict"] == "too_early"
    assert nudges.build(many(3, 3, 5, 0))["nudges"][0]["verdict"] == "too_early"
    assert nudges.build(many(10, 0, 0, 0))["nudges"][0]["held_back_rate"] is None


def test_no_clear_effect_when_the_gap_is_small_or_negative():
    assert nudges.build(many(10, 3, 5, 2))["nudges"][0]["verdict"] == "no_clear_effect"  # 0.3 vs 0.4
    assert nudges.build(many(10, 4, 5, 3))["nudges"][0]["verdict"] == "no_clear_effect"  # 0.4 vs 0.6


def test_a_lift_of_exactly_ten_points_counts_as_helped():
    # 0.6 - 0.5 is 0.0999... in floating point; the verdict uses the counts, so it is exactly 10 points.
    assert nudges.build(many(10, 6, 10, 5))["nudges"][0]["verdict"] == "helped"
    assert nudges.build(many(10, 7, 10, 6))["nudges"][0]["verdict"] == "helped"  # 0.7 - 0.6
    # Just under 10 points: 6 of 10 against 51 of 100.
    assert nudges.build(many(10, 6, 100, 51))["nudges"][0]["verdict"] == "no_clear_effect"
    assert nudges.verdict(10, 6, 10, 5) == "helped"


def test_the_card_never_shows_ten_points_for_a_gap_under_ten():
    # 6 of 9 against 4 of 7 is 2/21 (9.5 points): rounded it would read "10 points" next to "No clear effect".
    n = nudges.build(many(9, 6, 7, 4))["nudges"][0]
    assert n["verdict"] == "no_clear_effect" and n["lift_points"] == 9
    n = nudges.build(many(10, 6, 10, 5))["nudges"][0]
    assert n["verdict"] == "helped" and n["lift_points"] == 10 and n["lift"] == 0.1


def test_nothing_logged_is_an_empty_page_not_an_error():
    result = nudges.build([])
    assert result["empty"] is True and result["nudges"] == []


def test_days_window_and_other_nudges_kept_apart():
    old = entry("nudge", t="2026-11-01T10:00:00Z")
    other = entry("nudge", nudge_id="handoff-on-topic-change")
    result = nudges.build([old, other], days=7, now=NOW)
    assert [n["id"] for n in result["nudges"]] == ["handoff-on-topic-change"]


def test_read_skips_damaged_lines_other_events_and_never_needs_prompt_text(tmp_path):
    folder = tmp_path / "mod-log"
    folder.mkdir()
    lines = [
        json.dumps(entry("nudge")),
        "not json",
        json.dumps({"t": "2026-12-05T10:00:00Z", "event": "hold", "score10": 1.2}),
        json.dumps(entry("nudge_ignored")),
    ]
    (folder / "abc.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    entries = nudges.read(folder)
    assert [e["event"] for e in entries] == ["nudge", "nudge_ignored"]
    assert nudges.read(tmp_path / "missing") == []


def test_the_component_is_registered_and_has_its_card_file():
    component = components.get("nudges-helped")
    assert component is not None
    from headroom.web import server

    assert server.component_script("nudges-helped") is not None
    assert "nudges-helped" in [c["id"] for c in components.listing()]


# Tokens before and after: in-memory replies only (no real logs).


def chat_replies(per_prompt, chat="chat", replies_per_prompt=1, helper_tokens=0):
    """Replies for prompts 1..n of one chat; prompt k answered at 10:0k, its tokens split over its replies."""
    out = []
    for k, tokens in enumerate(per_prompt, start=1):
        for j in range(replies_per_prompt):
            share = tokens // replies_per_prompt
            ts = datetime(2026, 12, 5, 10, k, j, tzinfo=UTC)
            out.append(Reply(f"{chat}-{k}-{j}", chat, chat, "p", False, ts, share // 2, share // 4, share // 8, share - share // 2 - share // 4 - share // 8, 0, k))
        if helper_tokens:
            ts = datetime(2026, 12, 5, 10, k, 30, tzinfo=UTC)
            out.append(Reply(f"{chat}-{k}-h", chat, f"{chat}/a", "p", True, ts, helper_tokens, 0, 0, 0, 0, 0))
    return out


def fired_at(prompt_no):
    """Just before prompt `prompt_no`'s first reply: when the mod logs the nudge (at Enter)."""
    return f"2026-12-05T10:{prompt_no - 1:02d}:59Z"


def test_tokens_per_prompt_before_and_after_skip_the_nudges_own_prompt():
    replies = chat_replies([1000, 1000, 1000, 9000, 600, 600, 600])
    result = nudges.build([entry("nudge", t=fired_at(4))], replies=replies)
    shown = result["nudges"][0]["tokens"]["shown"]
    assert shown == {"n": 1, "before": 1000, "after": 600, "change": -0.4}
    assert result["nudges"][0]["tokens"]["held_back"]["n"] == 0
    assert result["token_window"] == nudges.TOKEN_WINDOW == 3


def test_a_prompts_tool_call_replies_add_up_and_helpers_are_left_out():
    replies = chat_replies([1000, 1000, 1000, 9000, 500, 500, 500], replies_per_prompt=4, helper_tokens=50_000)
    shown = nudges.build([entry("nudge", t=fired_at(4))], replies=replies)["nudges"][0]["tokens"]["shown"]
    assert (shown["before"], shown["after"], shown["change"]) == (1000, 500, -0.5)


def test_each_group_gets_its_median_change():
    replies = (
        chat_replies([100, 100, 100, 0, 50, 50, 50], chat="a")  # shown: -50%
        + chat_replies([100, 100, 100, 0, 70, 70, 70], chat="b")  # shown: -30%
        + chat_replies([100, 100, 100, 0, 90, 90, 90], chat="c")  # shown: -10%
        + chat_replies([100, 100, 100, 0, 120, 120, 120], chat="d")  # held back: +20%
    )
    entries = [dict(entry("nudge", t=fired_at(4)), session=s) for s in "abc"]
    entries.append(dict(entry("nudge", shown=False, t=fired_at(4)), session="d"))
    tokens = nudges.build(entries, replies=replies)["nudges"][0]["tokens"]
    assert tokens["shown"]["change"] == -0.3 and tokens["shown"]["n"] == 3
    assert tokens["held_back"]["change"] == 0.2


def test_no_figure_without_prompts_on_both_sides_or_in_another_chat():
    assert nudges.build([entry("nudge", t=fired_at(1))], replies=chat_replies([9000, 600]))["nudges"][0]["tokens"]["shown"]["n"] == 0
    assert nudges.build([entry("nudge", t=fired_at(3))], replies=chat_replies([1000, 1000, 9000]))["nudges"][0]["tokens"]["shown"]["n"] == 0
    other = chat_replies([1000, 1000, 1000, 9000, 600], chat="someone-else")
    assert nudges.build([entry("nudge", t=fired_at(4))], replies=other)["nudges"][0]["tokens"]["shown"] == {
        "n": 0, "before": None, "after": None, "change": None}


def test_a_handoff_gets_no_token_figure_because_it_starts_a_new_chat():
    handoff = dict(entry("nudge", nudge_id="handoff-on-topic-change", t=fired_at(4)), skill="handoff")
    n = nudges.build([handoff], replies=chat_replies([1000, 1000, 1000, 9000, 600]))["nudges"][0]
    assert n["tokens"] is None and n["tokens_note"] == "new_chat"


def test_without_replies_the_token_figure_is_absent_and_the_verdict_unchanged():
    n = nudges.build(many(10, 6, 10, 5))["nudges"][0]
    assert n["tokens"] is None and n["verdict"] == "helped"


def test_the_component_passes_claude_codes_replies_through(monkeypatch):
    seen = {}
    monkeypatch.setattr(nudges, "load", lambda **kw: seen.update(kw) or {"empty": True})
    replies = chat_replies([1])
    components.get("nudges-helped").data(replies)
    assert seen["replies"] is replies


def test_a_prompt_typed_while_claude_was_still_answering_still_skips_its_own_prompt():
    # Prompt 3's last reply comes after the nudge was logged (the next prompt was queued at Enter).
    replies = chat_replies([1000, 1000, 1000, 9000, 600, 600, 600])
    late = datetime(2026, 12, 5, 10, 3, 50, tzinfo=UTC)
    replies.append(Reply("late", "chat", "chat", "p", False, late, 0, 0, 0, 0, 0, 3))
    shown = nudges.build([entry("nudge", t="2026-12-05T10:03:30.000Z")], replies=replies)["nudges"][0]["tokens"]["shown"]
    assert shown == {"n": 1, "before": 1000, "after": 600, "change": -0.4}


def test_the_change_before_and_after_shown_come_from_one_chat_and_agree():
    pairs = [(100, 150), (1000, 1600), (500, 200)]  # +50%, +60%, -60%: separate medians would show +50% over 500 -> 200
    summary = nudges._token_summary(pairs)
    assert summary == {"n": 3, "before": 100, "after": 150, "change": 0.5}
    assert nudges._token_summary([(100, 50), (100, 150)])["change"] == -0.5  # even count: the lower middle
    assert nudges._token_summary([(0, 10)]) == {"n": 0, "before": None, "after": None, "change": None}
