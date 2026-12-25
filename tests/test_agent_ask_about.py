"""Right-click something in SciQLop, ask the assistant about it."""
import pytest

from .fixtures import *
from .test_agent_parallel_sessions import dock, loop  # noqa: F401


@pytest.fixture
def chat(dock, main_window, monkeypatch):
    from SciQLop.components.agents import chat_dock
    monkeypatch.setattr(main_window, chat_dock._DOCK_ATTR, dock, raising=False)
    return dock


@pytest.fixture
def panel(main_window, qtbot):
    import numpy as np
    from SciQLop.user_api.plot import create_plot_panel
    panel = create_plot_panel()
    x = np.arange(10, dtype=float)
    panel.plot_data(x, x, name="first")
    panel.plot_data(x, 2 * x, name="second")
    qtbot.waitUntil(lambda: len(panel.plots) == 2, timeout=2000)
    yield panel
    panel.close()


def _entry(menu):
    return next((a for a in menu.actions() if a.text() == "Ask the assistant…"), None)


def test_a_plot_goes_to_the_chat_by_its_place_and_its_curves(chat, panel):
    impl = panel._impl
    _entry(impl._build_context_menu(impl.plots()[1])).trigger()
    message = chat._input.payload()
    [(mark, meaning)] = message.references
    assert message.text == mark == f"#second in {panel.name}"
    assert meaning == f'the plot at index 1 of the plot panel named "{panel.name}", which shows "second"'


def test_beside_the_plots_the_whole_panel_is_meant(chat, panel):
    _entry(panel._impl._build_context_menu()).trigger()
    assert chat._input.payload().references == ((f"#{panel.name}", f'the plot panel named "{panel.name}"'),)


def test_it_adds_to_what_is_already_written_and_sends_nothing(chat, panel):
    chat._input.add_line("Why is this flat?")
    _entry(panel._impl._build_context_menu()).trigger()
    assert chat._input.toPlainText() == f"Why is this flat? #{panel.name} "
    assert not chat._sessions[chat._current].messages


def test_an_event(chat, panel, qapp):
    from SciQLop.components.catalogs.backend.dummy_provider import DummyProvider
    from SciQLop.components.catalogs.backend.registry import CatalogRegistry
    from SciQLop.components.catalogs.ui.event_menu import add_event_section
    from PySide6.QtWidgets import QMenu
    from types import SimpleNamespace
    provider = DummyProvider(num_catalogs=1, events_per_catalog=2)
    try:
        catalog = provider.catalogs()[0]
        event = provider.events(catalog)[1]
        menu = QMenu()
        add_event_section(menu, panel._impl, SimpleNamespace(catalog=catalog, read_only=True, can_delete_events=False), event)
        _entry(menu).trigger()
        [(mark, meaning)] = chat._input.payload().references
        assert mark == f"#event {event.start:%Y-%m-%d %H:%M:%S}" and event.uuid in meaning
    finally:
        CatalogRegistry.instance().unregister(provider)


def test_a_product(chat, main_window):
    from SciQLop.components.products.product_context_menu import build_product_menu
    _entry(build_product_menu(main_window, ["root", "speasy", "amda", "imf"], main_window)).trigger()
    assert chat._input.payload().references == (("@imf", 'the product "speasy//amda//imf"'),)


def test_many_events_go_by_their_catalogue(chat, qapp):
    from SciQLop.components.agents.ask_about import ask_about_events
    from SciQLop.components.catalogs.backend.dummy_provider import DummyProvider
    from SciQLop.components.catalogs.backend.registry import CatalogRegistry
    provider = DummyProvider(num_catalogs=1, events_per_catalog=40)
    try:
        catalog = provider.catalogs()[0]
        uuids = [e.uuid for e in provider.events(catalog)]
        for picked in (uuids, []):
            chat._input.clear()
            ask_about_events(f"{provider.name}::{catalog.uuid}", ",".join(picked))
            assert chat._input.toPlainText() == f"@{catalog.name} "
        chat._input.clear()
        ask_about_events(f"{provider.name}::{catalog.uuid}", ",".join(uuids[:20]))
        assert len(chat._input.payload().references) == 20
    finally:
        CatalogRegistry.instance().unregister(provider)


def test_nothing_is_offered_without_an_assistant(panel, main_window, monkeypatch):
    from SciQLop.components.agents import ask_about, chat_dock
    monkeypatch.setattr(main_window, chat_dock._DOCK_ATTR, None, raising=False)
    assert _entry(panel._impl._build_context_menu()) is None
    ask_about.ask_about_plot(panel.name)
    assert main_window.statusBar().currentMessage() == chat_dock.NO_ASSISTANT_NOTICE
