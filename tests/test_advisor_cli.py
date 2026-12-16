"""`headroom advise`: an honest empty state on an empty folder, and on a made-up folder at least one
finding of each rule."""

import json

from advisor_fixture import use_folders

from headroom import cli

RULE_IDS = {"missed-context", "heavy-startup", "long-chats"}


def test_empty_folder_prints_the_honest_empty_state(capsys, monkeypatch, tmp_path):
    data = use_folders(monkeypatch, tmp_path, with_store=False)
    assert cli.main(["advise"]) == 0
    assert "Not enough history yet" in capsys.readouterr().out
    assert cli.main(["advise", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["advice"] == [] and out["enough_data"] is False
    assert (data / "advice.json").is_file()


def test_the_fixture_folder_shows_each_rule(capsys, monkeypatch, tmp_path):
    data = use_folders(monkeypatch, tmp_path)
    assert cli.main(["advise", "--json", "--days", "7"]) == 0
    out = json.loads(capsys.readouterr().out)
    ids = {x["rule_id"] for x in out["advice"]}
    assert RULE_IDS <= ids
    assert json.loads((data / "advice.json").read_text(encoding="utf-8")) == out
    startup = next(x for x in out["advice"] if x["rule_id"] == "heavy-startup")
    assert "shop" in startup["why"] and "shop" in startup["next_step"]
    assert cli.main(["advise"]) == 0
    text = capsys.readouterr().out
    assert "Next step:" in text and "1. " in text
    assert "/handoff" in text  # installed in the made-up Claude folder


def test_a_bad_days_value_exits_2_with_a_plain_message(capsys, monkeypatch, tmp_path):
    use_folders(monkeypatch, tmp_path, with_store=False)
    for bad in ("0", "-3"):
        assert cli.main(["advise", "--days", bad]) == 2
    assert "--days must be 1 or more" in capsys.readouterr().out
