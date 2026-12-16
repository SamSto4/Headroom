"""With nothing read yet, the Analytics
chart was a blank box with a flat line along the bottom, three zeros and a dash under each. When no
metric has anything to plot, the page says "No data yet" in the chart's place and keeps the toggles
out; as soon as any metric has a value, the chart and the toggles are as before. The rule is one
small function in the page's script, run here in node."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from test_web import _store

from headroom.web.app import create_app


def _page(tmp_path, *, with_store):
    source, data = tmp_path / "projects", tmp_path / "data"
    source.mkdir(parents=True)
    if with_store:
        _store(data).close()
    else:
        data.mkdir()
    return create_app(source, data).test_client().get("/analytics").get_data(as_text=True)


def _script(page):
    return page[page.index("<script"):]


def _draw_chart(script):
    start = script.index("function drawChart(")
    return script[start:script.index("\n}\n", start)]


def _has_nothing(script, cases):
    body = re.search(r"const hasNothing = .*?;\n", script, re.S)
    assert body, "the empty rule is one small function in the page's script"
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed; the source checks still ran")
    code = body.group() + f"\nconsole.log(JSON.stringify({json.dumps(cases)}.map(hasNothing)))"
    out = subprocess.run([node, "-e", code], capture_output=True, text=True, check=True, timeout=30).stdout
    return json.loads(out)


def _metric(*values):
    return {"series": {"points": [{"t": f"2026-12-{5 + i:02d}", "value": v} for i, v in enumerate(values)]}}


def test_nothing_to_plot_means_no_metric_has_a_value(tmp_path):
    cases = [
        [],  # no metric at all
        [{"series": None}, {}],  # metrics without a series
        [_metric(0, 0, 0)],  # a flat line of zeros: the first-run case
        [_metric(None, None)],  # gaps only
        [_metric(0, 0), _metric(0, 0), _metric(0, 0)],  # all three Overview metrics at zero
        [_metric(0, 0, 3)],  # one value
        [_metric(0, 0), _metric(0, 5)],  # one of two metrics has data: the toggles stay
        [_metric(0.5)],  # a small value still counts
    ]
    got = _has_nothing(_script(_page(tmp_path, with_store=False)), cases)
    assert got == [True, True, True, True, True, False, False, False]


def test_the_chart_says_no_data_yet_instead_of_drawing_a_flat_line(tmp_path):
    draw = _draw_chart(_script(_page(tmp_path, with_store=False)))
    assert "hasNothing(metrics)" in draw
    assert '"No data yet"' in draw and "H.empty(" in draw
    assert 'hidden = ' in draw  # the zeros and dashes are out until there is data
    # The flat plot is only drawn when there is something to plot.
    assert draw.index("hasNothing(metrics)") < draw.index("H.chart(")


def test_the_message_says_how_to_get_data_and_follows_the_word_guide(tmp_path):
    draw = _draw_chart(_script(_page(tmp_path, with_store=False)))
    message = draw[draw.index("H.empty("):]
    message = message[:message.index(");")]
    assert "Use Claude Code" in message
    for banned in ("session", "about ", "on this computer", "Next step", "your "):
        assert banned not in message.lower(), banned


def test_a_filter_with_nothing_in_it_says_so_not_that_nothing_was_read(tmp_path):
    draw = _draw_chart(_script(_page(tmp_path, with_store=False)))
    assert "filter" in draw[draw.index("hasNothing(metrics)"):draw.index("H.chart(")]
    assert "No data for this filter" in draw


def test_a_page_with_data_still_has_its_chart_and_toggles(tmp_path):
    page = _page(tmp_path, with_store=True)
    assert 'id="tiles"' in page and "H.chart($(\"view\"), visible, enter)" in _draw_chart(_script(page))
    css = (Path(__file__).parents[1] / "src/headroom/web/static/headroom.css").read_text()
    assert "prefers-reduced-motion: reduce" in css  # the chart's motion handling is untouched
