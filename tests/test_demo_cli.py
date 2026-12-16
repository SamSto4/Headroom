"""`headroom demo` and HEADROOM_DEMO=1: the entry points, and a real server on a free local port."""

import threading
import urllib.request

import pytest

from headroom import cli
from headroom.demo import run


@pytest.fixture
def seen(monkeypatch):
    """Replaces the blocking server with a recorder."""
    calls = []
    monkeypatch.setattr(run, "run", lambda options: calls.append(options) or 0)
    return calls


def test_demo_subcommand_defaults_to_this_computer_only(seen, monkeypatch):
    for name in ("HEADROOM_DEMO", "HEADROOM_DEMO_HOST", "HEADROOM_DEMO_PORT", "HEADROOM_DEMO_ALLOW_HOSTS", "HEADROOM_DEMO_PROXY"):
        monkeypatch.delenv(name, raising=False)
    assert cli.main(["demo"]) == 0
    (o,) = seen
    assert (o.host, o.port, o.allow_hosts, o.behind_proxy) == ("127.0.0.1", 0, (), False)
    assert o.open_browser is True


def test_demo_subcommand_options_for_a_hosted_space(seen):
    args = ["demo", "--host", "0.0.0.0", "--port", "7860", "--allow-host", "*.hf.space", "--allow-host", "x.example", "--behind-proxy", "--no-browser"]
    assert cli.main(args) == 0
    (o,) = seen
    assert (o.host, o.port, o.allow_hosts, o.behind_proxy, o.open_browser) == ("0.0.0.0", 7860, ("*.hf.space", "x.example"), True, False)


def test_demo_options_can_come_from_the_environment(seen, monkeypatch):
    monkeypatch.setenv("HEADROOM_DEMO_HOST", "0.0.0.0")
    monkeypatch.setenv("HEADROOM_DEMO_PORT", "7860")
    monkeypatch.setenv("HEADROOM_DEMO_ALLOW_HOSTS", "*.hf.space, x.example")
    monkeypatch.setenv("HEADROOM_DEMO_PROXY", "1")
    cli.main(["demo", "--no-browser"])
    (o,) = seen
    assert (o.host, o.port, o.allow_hosts, o.behind_proxy) == ("0.0.0.0", 7860, ("*.hf.space", "x.example"), True)


def test_a_bad_port_is_refused(seen, capsys):
    assert cli.main(["demo", "--port", "70000"]) == 2
    assert not seen and "port" in capsys.readouterr().out


def test_env_var_turns_plain_headroom_and_serve_into_the_demo(seen, monkeypatch):
    monkeypatch.setenv("HEADROOM_DEMO", "1")
    monkeypatch.setattr("headroom.web.server.open_platform", lambda *a, **k: pytest.fail("opened the real app"))
    monkeypatch.setattr("headroom.web.server.serve", lambda *a, **k: pytest.fail("served the real app"))
    assert cli.main([]) == 0
    assert cli.main(["serve", "--no-browser"]) == 0
    assert len(seen) == 2 and seen[1].open_browser is False


def test_without_the_env_var_plain_headroom_is_unchanged(seen, monkeypatch):
    monkeypatch.delenv("HEADROOM_DEMO", raising=False)
    opened = []
    monkeypatch.setattr("headroom.web.server.open_platform", lambda *a, **k: opened.append(1) or "http://127.0.0.1:1/")
    assert cli.main([]) == 0 and opened and not seen


def test_the_normal_serve_command_has_no_host_or_allow_host_option():
    parser = cli.build_parser()
    for extra in (["--host", "0.0.0.0"], ["--allow-host", "x.example"]):
        with pytest.raises(SystemExit):
            parser.parse_args(["serve", *extra])


def test_the_real_server_serves_the_demo_on_a_free_local_port(tmp_path):
    options = run.Options(open_browser=False)
    running = run.start(options, root=tmp_path / "demo-root")
    thread = threading.Thread(target=running.serve, daemon=True)
    thread.start()
    try:
        assert running.url.startswith("http://127.0.0.1:")
        html = urllib.request.urlopen(running.url, timeout=20).read().decode()  # noqa: S310 (local)
        assert "Demo: made-up data" in html
        assert (tmp_path / "demo-root").is_dir()
    finally:
        running.stop()
        thread.join(5)
    assert not thread.is_alive()
    assert not (tmp_path / "demo-root").exists()  # the throwaway folder goes with the demo
