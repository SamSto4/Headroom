"""Every test runs with its own Headroom data folder, so no test ever writes to ~/.headroom."""

import pytest


@pytest.fixture(autouse=True)
def _private_data_folder(tmp_path, monkeypatch):
    monkeypatch.setenv("HEADROOM_DATA", str(tmp_path / "headroom-data"))
