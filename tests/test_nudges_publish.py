"""The nudge catalog reaches the mod's data folder (src/headroom/memory/nudges.py)."""

import json

from headroom.memory import nudges


def test_publish_copies_the_catalog_and_it_is_valid(tmp_path):
    assert nudges.publish(tmp_path / "data") is True
    written = (tmp_path / "data" / nudges.FILE_NAME).read_text(encoding="utf-8")
    catalog = json.loads(written)
    assert {n["skill"] for n in catalog["nudges"]} == {"caveman", "handoff", "grill-me"}  # the new skills' nudges come later
    assert list((tmp_path / "data").glob(".nudges-*")) == []  # no temp file left behind


def test_publish_refuses_what_the_mod_would_refuse(tmp_path):
    assert nudges.publish(tmp_path, "not json") is False
    assert nudges.publish(tmp_path, " " * (nudges.MAX_BYTES + 1)) is False
    assert not (tmp_path / nudges.FILE_NAME).exists()


def test_ingest_refresh_publishes_the_catalog(tmp_path):
    from headroom.memory import snapshot

    snapshot.refresh(tmp_path)
    assert (tmp_path / nudges.FILE_NAME).exists()


def test_the_wheel_ships_the_skills_folder_where_publish_looks():
    # A real install has no repository `skills/` folder: without this the catalog is never published.
    # The whole folder, not only the catalog: the skill folders ship from the same place.
    import tomllib
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    config = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    included = config["tool"]["hatch"]["build"]["targets"]["wheel"]["force-include"]
    assert included["skills"] == "headroom/_skills"
    assert (root / "skills" / nudges.FILE_NAME).is_file()
