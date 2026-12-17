"""Public catalogues here: the public catalogues holding events in a panel's time range, found as the web
app's public index finds those with events on a date: the server's search of every public catalogue,
its events counted by catalogue."""
from datetime import datetime, timezone

import cocat_rs
import pytest

from SciQLop.plugins.sciqlop_cocat import public_here as ph

from .test_public import DONKI, INDEXED, listed, server
from .test_provider_rooms import make_provider, opened, run  # noqa: F401

START, STOP = datetime(2020, 1, 1, tzinfo=timezone.utc), datetime(2020, 1, 1, 12, tzinfo=timezone.utc)
FLARES = {**DONKI, "id": "public.donki.flr", "name": "Flares", "count": 7}


def test_the_search_asks_for_the_events_touching_the_range():
    where = cocat_rs.parse_query(ph.touching(START, STOP))["where"]["and"]
    assert where == [{"cmp": ["start", "<", int(STOP.timestamp() * 1e9)]},
                     {"cmp": ["stop", ">", int(START.timestamp() * 1e9)]}]


def test_the_events_found_are_counted_by_catalogue():
    found = ph.found({"catalogue": ["a", "b", "a", None], "count": 12000, "capped": True})
    assert found == ph.Found(counts={"a": 2, "b": 1}, total=12000, capped=True)


class _Room:
    def __init__(self, answer):
        self.answer, self.asked = answer, None

    def preview(self, text, public=False, limit=None):
        self.asked = (text, public)
        return self.answer


def test_the_search_is_the_server_s_public_one():
    room = _Room({"catalogue": ["a"], "count": 1})
    assert ph.search(room, START, STOP) == ph.Found({"a": 1}, 1, False)
    assert room.asked == (ph.touching(START, STOP), True)


@pytest.fixture
def dialog(qtbot):
    shown = []
    d = ph.PublicHereDialog(on_toggled=lambda row, on: shown.append((row["id"], on)), shown_ids={FLARES["id"]})
    qtbot.addWidget(d)
    return d, shown


def _texts(d):
    return [d.list.item(i).text() for i in range(d.list.count())]


def test_most_events_first_with_how_many_are_here(dialog):
    d, _ = dialog
    d.show_found(ph.Found({DONKI["id"]: 1, FLARES["id"]: 5}, 6, False), [INDEXED, FLARES])
    assert _texts(d) == ["Flares · 5 events here", "CMEs · 1 event here"]
    assert "SOHO, STEREO A" in d.list.item(1).toolTip()


def test_a_catalogue_already_on_the_panel_comes_ticked_and_ticking_shows_one(dialog):
    from PySide6.QtCore import Qt
    d, shown = dialog
    d.show_found(ph.Found({DONKI["id"]: 1, FLARES["id"]: 5}, 6, False), [DONKI, FLARES])
    assert d.list.item(0).checkState() == Qt.CheckState.Checked
    d.list.item(1).setCheckState(Qt.CheckState.Checked)
    assert shown == [(DONKI["id"], True)]


def test_a_capped_search_says_some_may_be_missing(dialog):
    d, _ = dialog
    d.show_found(ph.Found({DONKI["id"]: 3}, 25000, True), [DONKI])
    assert "first 10,000 of 25,000" in d.note.text()


def test_nothing_here_says_so(dialog):
    d, _ = dialog
    d.show_found(ph.Found({}, 0, False), [DONKI])
    assert d.list.count() == 0 and "No public catalogue" in d.note.text()


def test_a_catalogue_the_list_does_not_hold_is_left_out(dialog):
    d, _ = dialog
    d.show_found(ph.Found({"public.gone": 4, DONKI["id"]: 1}, 5, False), [DONKI])
    assert _texts(d) == ["CMEs · 1 event here"]


def test_a_failed_search_says_why(dialog):
    d, _ = dialog
    d.show_failure("Sign in to search the public catalogues")
    assert "Sign in" in d.note.text()


def test_ticking_one_shows_it_on_the_panel_and_loads_it(qtbot, make_provider, opened):
    from SciQLop.components.plotting.ui.time_sync_panel import TimeSyncPanel
    p = make_provider(server())
    run(p.connect())
    panel = TimeSyncPanel("public-here", show_search_overlay=False)
    qtbot.addWidget(panel)
    view = listed(p)

    async def scenario():
        ph.show_on(panel, p, DONKI, True)
        assert view.uuid in panel.catalog_manager.catalog_uuids and p.is_loading(view)
        ph.show_on(panel, p, DONKI, False)
    run(scenario())
    assert view.uuid not in panel.catalog_manager.catalog_uuids


class _Provider:
    def __init__(self, found=None, error=None, online=True):
        self._found, self._error, self._online = found, error, online

    async def public_here(self, start, stop):
        self.asked = (start, stop)
        if self._error:
            raise self._error
        return self._found

    def listed_public(self):
        return [DONKI, FLARES]

    def can_search_public(self):
        return self._online


def _panel(qtbot):
    from SciQLop.components.plotting.ui.time_sync_panel import TimeSyncPanel
    from SciQLop.core import TimeRange
    panel = TimeSyncPanel("public-here", show_search_overlay=False)
    qtbot.addWidget(panel)
    panel.time_range = TimeRange(START.timestamp(), STOP.timestamp())
    return panel


def _opened(qtbot, provider, panel):
    async def scenario():
        dialog = ph.open_for(provider, panel)
        await __import__("asyncio").sleep(0.05)
        return dialog
    return run(scenario())


def test_the_window_searches_the_panel_s_range_and_lists_what_it_found(qtbot):
    provider = _Provider(found=ph.Found({FLARES["id"]: 2}, 2, False))
    dialog = _opened(qtbot, provider, _panel(qtbot))
    assert provider.asked == (START, STOP)
    assert _texts(dialog) == ["Flares · 2 events here"]


def test_the_window_says_why_the_search_failed(qtbot):
    dialog = _opened(qtbot, _Provider(error=RuntimeError("server down")), _panel(qtbot))
    assert "server down" in dialog.note.text()


def test_the_panel_s_catalogs_menu_offers_it_only_when_the_public_catalogues_can_be_searched(qtbot):
    from PySide6.QtWidgets import QMenu
    from SciQLop.components.command_palette.backend.registry import COMMANDS
    from SciQLop.core.extensions import owned_by
    from SciQLop.core.menus import MENUS

    def entries(provider):
        with owned_by("ph_test"):
            ph.register(provider)
        panel = _panel(qtbot)
        menu = QMenu()
        panel.catalog_manager.build_catalogs_menu(menu)
        catalogs = next(a.menu() for a in menu.actions() if a.text() == "Catalogs")
        return [a.text() for a in catalogs.actions()]
    try:
        assert "Public catalogues here…" in entries(_Provider())
        assert "Public catalogues here…" not in entries(_Provider(online=False))
    finally:
        MENUS.remove_owner("ph_test")
        COMMANDS.remove_owner("ph_test")
