from .fixtures import *
import pytest
from datetime import datetime, timezone, timedelta

BASE = datetime(2020, 1, 1, tzinfo=timezone.utc)


@pytest.fixture
def settings_dir(tmp_path, monkeypatch):
    monkeypatch.setattr("SciQLop.components.settings.backend.entry.SCIQLOP_CONFIG_DIR", str(tmp_path))


def _set_solid_edges(value):
    from SciQLop.components.catalogs.backend.span_settings import CatalogSpanSettings
    with CatalogSpanSettings() as settings:
        settings.solid_edges = value


@pytest.fixture
def provider():
    """Unregistered after the test: a leftover "DummyProvider" shadows other tests' lookups by name."""
    from SciQLop.components.catalogs import CatalogRegistry
    from SciQLop.components.catalogs.backend.dummy_provider import DummyProvider
    p = DummyProvider(num_catalogs=0)
    yield p
    CatalogRegistry.instance()._forget_for_tests(p)


def _edge_alphas(provider):
    """The edge opacity of an instant event's span and of a one-hour event's span."""
    from SciQLop.components.catalogs.backend.overlay import CatalogOverlay
    from SciQLop.components.catalogs.backend.provider import CatalogEvent
    from SciQLop.components.plotting.ui.time_sync_panel import TimeSyncPanel
    from SciQLop.core import TimeRange

    panel = TimeSyncPanel("test-panel")
    panel.time_range = TimeRange(BASE.timestamp(), (BASE + timedelta(days=1)).timestamp())
    at = BASE + timedelta(hours=2)
    catalog = provider.import_events("Shocks", [
        CatalogEvent(uuid="instant", start=at, stop=at),
        CatalogEvent(uuid="wide", start=at, stop=at + timedelta(hours=1)),
    ])
    overlay = CatalogOverlay(catalog=catalog, panel=panel)

    def alphas():
        return {span.id: span.borders_color().alpha() for span in overlay._span_collection.spans()}
    return alphas


def test_an_instant_event_has_solid_edges_by_default(qtbot, qapp, settings_dir, provider):
    """An event whose start is its stop is only its edge line: at the fill's 30% it was nearly invisible."""
    alphas = _edge_alphas(provider)()

    assert alphas["instant"] == 255
    assert alphas["wide"] < 255


def test_every_event_can_get_solid_edges(qtbot, qapp, settings_dir, provider):
    _set_solid_edges("All events")

    assert _edge_alphas(provider)() == {"instant": 255, "wide": 255}


def test_solid_edges_can_be_turned_off(qtbot, qapp, settings_dir, provider):
    _set_solid_edges("No events")

    assert all(alpha < 255 for alpha in _edge_alphas(provider)().values())


def test_a_changed_setting_redraws_open_panels(qtbot, qapp, settings_dir, provider):
    alphas = _edge_alphas(provider)

    _set_solid_edges("All events")

    assert alphas() == {"instant": 255, "wide": 255}
