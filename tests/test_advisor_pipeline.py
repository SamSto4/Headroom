"""The advisor pipeline end to end on made-up inputs, and saving advice.json."""

import json

from test_advisor_rules import EMPTY_STARTUP, EMPTY_TAX, make_inputs, make_profile, startup, tax

from headroom.advisor import pipeline

KEYS = {"rule_id", "headline", "why", "next_step", "evidence", "tokens_at_stake", "confidence"}


def busy():
    return make_inputs(make_profile(context=(0.6, 18)), startup(median=30_000, share=45), tax(share=25, big=4))


def test_empty_history_gives_an_honest_empty_state():
    empty = make_inputs(make_profile(tasks=0, enough=False), EMPTY_STARTUP, EMPTY_TAX)
    out = pipeline.advise(empty)
    assert out["advice"] == [] and out["enough_data"] is False
    assert "Not enough history" in out["note"]
    assert out["days"] == 7 and out["generated_at"] == "2026-12-09T12:00:00Z"


def test_advice_has_the_documented_shape_and_is_ranked():
    out = pipeline.advise(busy())
    assert out["enough_data"] is True and 1 <= len(out["advice"]) <= 5
    assert {x["rule_id"] for x in out["advice"]} == {"missed-context", "heavy-startup", "long-chats"}
    for item in out["advice"]:
        assert set(item) == KEYS
    conf = [x["confidence"] for x in out["advice"]]
    assert conf == sorted(conf, reverse=True)


def test_enough_history_but_nothing_wrong_says_so_without_filler():
    out = pipeline.advise(make_inputs(make_profile(), startup(), tax()))
    assert out["enough_data"] is True and out["advice"] == []
    assert "Nothing stands out" in out["note"]


def test_persist_and_load_round_trip(tmp_path):
    out = pipeline.advise(busy())
    path = pipeline.persist(out, tmp_path / "data")
    assert path.name == "advice.json" and path.parent == tmp_path / "data"
    assert pipeline.load_saved(tmp_path / "data") == out
    assert [p.name for p in (tmp_path / "data").iterdir()] == ["advice.json"]  # no temp file left


def test_load_saved_tolerates_missing_and_corrupt_files(tmp_path):
    assert pipeline.load_saved(tmp_path) is None
    (tmp_path / "advice.json").write_text("{not json", encoding="utf-8")
    assert pipeline.load_saved(tmp_path) is None
    (tmp_path / "advice.json").write_text(json.dumps([1, 2]), encoding="utf-8")
    assert pipeline.load_saved(tmp_path) is None
    (tmp_path / "advice.json").write_text(json.dumps({"advice": "x"}), encoding="utf-8")
    assert pipeline.load_saved(tmp_path) is None
