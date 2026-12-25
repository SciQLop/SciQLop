"""The times and products an answer names: a click goes there."""
import pytest

from .fixtures import *


def _times(text):
    from SciQLop.components.agents.chat.places import places
    return {place.text: place.href.removeprefix("sciqlop:time?") for place in places(text, lambda path: False)}


@pytest.mark.parametrize("text, start, stop", [
    ("2015-10-16T13:05 to 2015-10-16T14:00", "2015-10-16T13:05:00Z", "2015-10-16T14:00:00Z"),
    ("2015-10-16 13:05:30.5 UTC – 13:06:00 UTC", "2015-10-16T13:05:30.500000Z", "2015-10-16T13:06:00Z"),
    ("2015-10-16 13:05-14:00", "2015-10-16T13:05:00Z", "2015-10-16T14:00:00Z"),
    ("2015-10-16T13:05:00Z/2015-10-16T14:00:00Z", "2015-10-16T13:05:00Z", "2015-10-16T14:00:00Z"),
    ("2015-10-16 to 2015-10-17", "2015-10-16T00:00:00Z", "2015-10-18T00:00:00Z")])
def test_an_interval(text, start, stop):
    assert _times(f"between **{text}**, then.") == {text: f"start={start}&stop={stop}"}


def test_an_instant():
    assert _times("See 2015-10-16T13:05:00Z, or 2015-10-16 14:00.") == {
        "2015-10-16T13:05:00Z": "start=2015-10-16T13:05:00Z", "2015-10-16 14:00": "start=2015-10-16T14:00:00Z"}


@pytest.mark.parametrize("text", [
    "2015-10-16", "2015-13-45T10:00", "2015-10-16T25:00", "13:05", "a_2015-10-16T13:05.cdf", "/x/2015-10-16T13:05",
    "2015-10-16T13:05:00+02:00", "2015-10-16 14:00-13:00", "9999-12-31 to 9999-12-31", "0001-01-01T00:00"])
def test_no_link_for(text):
    assert _times(f"see {text} there") == {}


def test_products_that_exist():
    from SciQLop.components.agents.chat.places import places
    known = {"speasy//amda//imf", "a//final / prelim//b?&c"}
    found = places("`speasy//amda//imf`, speasy//amda//imf. and `a//final / prelim//b?&c`, `a//b`, `https://x//y`",
                   known.__contains__)
    assert {p.text: p.href for p in found} == {
        "speasy//amda//imf": "sciqlop:product?path=speasy%2F%2Famda%2F%2Fimf",
        "a//final / prelim//b?&c": "sciqlop:product?path=a%2F%2Ffinal%20%2F%20prelim%2F%2Fb%3F%26c"}


def test_only_a_finished_answer_has_them(qapp):
    from SciQLop.components.agents.chat.messages import ChatMessage, TextBlock
    from SciQLop.components.agents.chat.render_model import transcript_model

    def shown(role, done):
        message = ChatMessage(role=role, done=done, blocks=[TextBlock(text="at 2015-10-16T13:05")])
        [model] = transcript_model([message], opened={}, role_labels={})
        return model["parts"][0]["places"]

    assert shown("assistant", True) == [
        {"text": "2015-10-16T13:05", "href": "sciqlop:time?start=2015-10-16T13:05:00Z", "tip": "Show this time in the plots"}]
    assert shown("assistant", False) == [] and shown("user", True) == []


# ----------------------------------------------------------- going there

@pytest.fixture
def panel(main_window):
    from SciQLop.user_api.plot import create_plot_panel
    panel = create_plot_panel()
    panel.time_range = (1000.0, 2000.0)
    yield panel
    panel.close()


def _range(panel):
    return panel.time_range.start(), panel.time_range.stop()


def _open(href):
    from SciQLop.components.agents.chat.links import open_link
    return open_link(href)


def test_an_interval_shows_in_the_panel(panel):
    assert _open("sciqlop:time?start=2015-10-16T13:00:00Z&stop=2015-10-16T13:10:00Z") is None
    assert _range(panel) == (1445000400.0, 1445001000.0)


def test_an_instant_is_centred_at_the_same_zoom(panel):
    assert _open("sciqlop:time?start=2015-10-16T13:00:00Z") is None
    assert _range(panel) == (1444999900.0, 1445000900.0)


def test_without_a_panel_it_says_so(main_window, monkeypatch):
    from SciQLop.components.agents.tools import context
    monkeypatch.setattr(context, "_active_panel", lambda _w: None)
    assert _open("sciqlop:time?start=2015-10-16T13:00:00Z") == "No plot panel to show it in. Open one, or click the one you want."


@pytest.mark.parametrize("href", [
    "sciqlop:", "sciqlop:quit", "sciqlop:time", "sciqlop:time?start=nan", "sciqlop:time?start=2015-10-16T13:00:00Z&stop=x",
    "sciqlop:time?start=2015-10-16T13:00:00Z&stop=2015-10-16T12:00:00Z", "sciqlop:product?path=no//such", "sciqlop:product",
    "SCIQLOP:time?start=", "sciqlop://time?start=2015-10-16T13:00:00Z"])
def test_a_link_an_agent_got_wrong_is_refused(panel, href):
    before = _range(panel)
    assert _open(href).startswith("Can't open this link")
    assert _range(panel) == before


def test_a_product_offers_where_to_plot_it(panel, monkeypatch):
    from PySide6.QtWidgets import QMenu
    from SciQLop.components.agents.chat import go_to
    shown = []
    monkeypatch.setattr(go_to, "is_product", lambda path: path == "a//b")
    monkeypatch.setattr(QMenu, "popup", lambda menu, _pos: shown.append([a.text() for a in menu.actions()]))
    assert _open("sciqlop:product?path=a%2F%2Fb") is None
    assert panel.name in shown[0] and "+ New plot panel" in shown[0]


def test_a_long_word_is_read_at_once():
    import time
    from SciQLop.components.agents.chat.places import places
    start = time.perf_counter()
    assert places("A" * 200_000 + " then speasy//amda//b_gse.", lambda p: p == "speasy//amda//b_gse")[0].text \
        == "speasy//amda//b_gse"
    assert time.perf_counter() - start < 1
