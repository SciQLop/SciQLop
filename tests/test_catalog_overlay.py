from .fixtures import *
import pytest
from datetime import datetime, timezone, timedelta


def test_format_tooltip_escapes_meta_values(qapp):
    """Meta values (and the catalog name) go straight into an HTML tooltip
    string -- a value containing '&' or '<' must not corrupt the markup or
    be interpreted as a tag (2026-09-06 review)."""
    from SciQLop.components.catalogs.backend.overlay import _format_tooltip
    from SciQLop.components.catalogs.backend.provider import CatalogEvent

    event = CatalogEvent(
        uuid="u1",
        start=datetime(2020, 1, 1, tzinfo=timezone.utc),
        stop=datetime(2020, 1, 1, 1, tzinfo=timezone.utc),
        meta={"note": "Q&A <important>", "<injected>": "x"},
    )
    html = _format_tooltip(event, "R&D <catalog>")

    assert "<important>" not in html
    assert "&lt;important&gt;" in html
    assert "R&D" not in html or "R&amp;D" in html
    assert "&amp;D" in html
    assert "<injected>" not in html
    assert "&lt;injected&gt;" in html


def _overlay_with_one_event(qapp):
    from SciQLop.components.catalogs.backend.overlay import CatalogOverlay
    from SciQLop.components.catalogs.backend.dummy_provider import DummyProvider
    from SciQLop.components.plotting.ui.time_sync_panel import TimeSyncPanel
    from SciQLop.core import TimeRange

    panel = TimeSyncPanel("test-panel")
    base = datetime(2020, 1, 1, tzinfo=timezone.utc)
    panel.time_range = TimeRange(base.timestamp(), (base + timedelta(days=200)).timestamp())
    catalog = DummyProvider(num_catalogs=1, events_per_catalog=1).catalogs()[0]
    overlay = CatalogOverlay(catalog=catalog, panel=panel)
    (span,) = overlay._span_collection.spans()
    return overlay, overlay._event_by_span_id[span.id], span


def test_select_event_selects_its_span(qtbot, qapp):
    """`span.selected = True` silently did nothing before SciQLopPlots 0.44."""
    overlay, event, span = _overlay_with_one_event(qapp)

    overlay.select_event(event)

    assert span.selected


def _tooltip(span) -> str:
    # SciQLopPlots 0.53: a method on plot spans, a property on MultiPlotsVerticalSpan.
    tip = span.tooltip
    return tip() if callable(tip) else tip


def test_overlay_tooltip_follows_event_range_edits(qtbot, qapp):
    """GH #37: the hover text kept the range the span was created with."""
    overlay, event, span = _overlay_with_one_event(qapp)

    event.stop = event.start + timedelta(hours=5, minutes=7, seconds=9)

    assert event.stop.strftime("%H:%M:%S") in _tooltip(span)


def test_overlay_tooltip_follows_event_meta_edits(qtbot, qapp):
    overlay, event, span = _overlay_with_one_event(qapp)

    event.meta["note"] = "edited after creation"
    event.meta_changed.emit("note")

    assert "edited after creation" in _tooltip(span)


def test_editing_an_event_after_its_panel_is_destroyed_is_harmless(qtbot, qapp):
    """The overlay wires the provider-owned event to closures over its spans; the
    panel dying (dock closed) took the overlay down without disconnecting them,
    so the next edit of that event called into deleted objects."""
    import shiboken6
    from PySide6.QtWidgets import QApplication
    from SciQLop.components.catalogs.backend.dummy_provider import DummyProvider
    from SciQLop.components.plotting.ui.time_sync_panel import TimeSyncPanel
    from SciQLop.core import TimeRange

    panel = TimeSyncPanel("test-panel")
    base = datetime(2020, 1, 1, tzinfo=timezone.utc)
    panel.time_range = TimeRange(base.timestamp(), (base + timedelta(days=200)).timestamp())
    provider = DummyProvider(num_catalogs=1, events_per_catalog=1)
    catalog = provider.catalogs()[0]
    panel._catalog_manager.add_catalog(catalog)
    (event,) = provider.events(catalog)

    shiboken6.delete(panel)
    QApplication.processEvents()

    with qtbot.captureExceptions() as exceptions:
        event.stop = event.start + timedelta(hours=3)
        event.meta_changed.emit("note")
        qtbot.wait(100)  # the range sync is debounced by a 50ms timer

    assert exceptions == []


def test_overlay_creates_spans(qtbot, qapp):
    from SciQLop.components.catalogs.backend.overlay import CatalogOverlay
    from SciQLop.components.catalogs.backend.dummy_provider import DummyProvider
    from SciQLop.components.plotting.ui.time_sync_panel import TimeSyncPanel
    from SciQLop.core import TimeRange

    panel = TimeSyncPanel("test-panel")
    base = datetime(2020, 1, 1, tzinfo=timezone.utc)
    panel.time_range = TimeRange(base.timestamp(), (base + timedelta(days=200)).timestamp())

    provider = DummyProvider(num_catalogs=1, events_per_catalog=5)
    catalog = provider.catalogs()[0]

    overlay = CatalogOverlay(catalog=catalog, panel=panel)
    assert overlay.span_count == 5


def test_overlay_read_only_default(qtbot, qapp):
    from SciQLop.components.catalogs.backend.overlay import CatalogOverlay
    from SciQLop.components.catalogs.backend.dummy_provider import DummyProvider
    from SciQLop.components.plotting.ui.time_sync_panel import TimeSyncPanel
    from SciQLop.core import TimeRange

    panel = TimeSyncPanel("test-panel")
    base = datetime(2020, 1, 1, tzinfo=timezone.utc)
    panel.time_range = TimeRange(base.timestamp(), (base + timedelta(days=200)).timestamp())

    provider = DummyProvider(num_catalogs=1, events_per_catalog=3)
    catalog = provider.catalogs()[0]

    overlay = CatalogOverlay(catalog=catalog, panel=panel)
    assert overlay.read_only is True


def test_overlay_set_read_only(qtbot, qapp):
    from SciQLop.components.catalogs.backend.overlay import CatalogOverlay
    from SciQLop.components.catalogs.backend.dummy_provider import DummyProvider
    from SciQLop.components.plotting.ui.time_sync_panel import TimeSyncPanel
    from SciQLop.core import TimeRange

    panel = TimeSyncPanel("test-panel")
    base = datetime(2020, 1, 1, tzinfo=timezone.utc)
    panel.time_range = TimeRange(base.timestamp(), (base + timedelta(days=200)).timestamp())

    provider = DummyProvider(num_catalogs=1, events_per_catalog=3)
    catalog = provider.catalogs()[0]

    overlay = CatalogOverlay(catalog=catalog, panel=panel)
    overlay.read_only = False
    assert overlay.read_only is False


def test_overlay_reacts_to_add_event(qtbot, qapp):
    from SciQLop.components.catalogs.backend.overlay import CatalogOverlay
    from SciQLop.components.catalogs.backend.dummy_provider import DummyProvider
    from SciQLop.components.catalogs.backend.provider import CatalogEvent
    from SciQLop.components.plotting.ui.time_sync_panel import TimeSyncPanel
    from SciQLop.core import TimeRange

    panel = TimeSyncPanel("test-panel")
    base = datetime(2020, 1, 1, tzinfo=timezone.utc)
    panel.time_range = TimeRange(base.timestamp(), (base + timedelta(days=200)).timestamp())

    provider = DummyProvider(num_catalogs=1, events_per_catalog=3)
    catalog = provider.catalogs()[0]

    overlay = CatalogOverlay(catalog=catalog, panel=panel)
    assert overlay.span_count == 3

    new_event = CatalogEvent(
        uuid="overlay-new-1",
        start=base + timedelta(days=50),
        stop=base + timedelta(days=50, hours=1),
    )
    provider.add_event(catalog, new_event)
    assert overlay.span_count == 4


def test_overlay_reacts_to_remove_event(qtbot, qapp):
    from SciQLop.components.catalogs.backend.overlay import CatalogOverlay
    from SciQLop.components.catalogs.backend.dummy_provider import DummyProvider
    from SciQLop.components.plotting.ui.time_sync_panel import TimeSyncPanel
    from SciQLop.core import TimeRange

    panel = TimeSyncPanel("test-panel")
    base = datetime(2020, 1, 1, tzinfo=timezone.utc)
    panel.time_range = TimeRange(base.timestamp(), (base + timedelta(days=200)).timestamp())

    provider = DummyProvider(num_catalogs=1, events_per_catalog=5)
    catalog = provider.catalogs()[0]

    overlay = CatalogOverlay(catalog=catalog, panel=panel)
    assert overlay.span_count == 5

    event_to_remove = provider.events(catalog)[2]
    provider.remove_event(catalog, event_to_remove)
    assert overlay.span_count == 4


def test_overlay_eager_for_small_catalogs(qtbot, qapp):
    """Catalogs with < 5000 events load all events eagerly."""
    from SciQLop.components.catalogs.backend.overlay import CatalogOverlay
    from SciQLop.components.catalogs.backend.dummy_provider import DummyProvider
    from SciQLop.components.plotting.ui.time_sync_panel import TimeSyncPanel
    from SciQLop.core import TimeRange

    panel = TimeSyncPanel("test-panel")
    base = datetime(2020, 1, 1, tzinfo=timezone.utc)
    panel.time_range = TimeRange(base.timestamp(), (base + timedelta(days=200)).timestamp())

    provider = DummyProvider(num_catalogs=1, events_per_catalog=100)
    catalog = provider.catalogs()[0]

    overlay = CatalogOverlay(catalog=catalog, panel=panel)
    assert overlay.span_count == 100
    assert overlay._lazy is False


def test_overlay_lazy_flag_set_for_large_catalogs(qtbot, qapp):
    """Catalogs with >= 5000 events should set _lazy = True."""
    from SciQLop.components.catalogs.backend.overlay import CatalogOverlay
    from SciQLop.components.catalogs.backend.dummy_provider import DummyProvider
    from SciQLop.components.plotting.ui.time_sync_panel import TimeSyncPanel
    from SciQLop.core import TimeRange

    panel = TimeSyncPanel("test-panel")
    base = datetime(2020, 1, 1, tzinfo=timezone.utc)
    # Panel shows first 200 days; catalog has 5000 events (one per day)
    panel.time_range = TimeRange(base.timestamp(), (base + timedelta(days=200)).timestamp())

    provider = DummyProvider(num_catalogs=1, events_per_catalog=5000)
    catalog = provider.catalogs()[0]

    overlay = CatalogOverlay(catalog=catalog, panel=panel)
    assert overlay._lazy is True
    # Should only have loaded events visible in the panel range (with margin),
    # not all 5000
    assert overlay.span_count < 5000


def test_overlay_uses_color_mapper(qtbot, qapp, tmp_path, monkeypatch):
    """When a color mapper is set, spans should get per-event colors."""
    monkeypatch.setattr(
        "SciQLop.components.settings.backend.entry.SCIQLOP_CONFIG_DIR",
        str(tmp_path),
    )
    from SciQLop.components.catalogs.backend.overlay import CatalogOverlay
    from SciQLop.components.catalogs.backend.color_mapper import ColorMapper
    from SciQLop.components.catalogs.backend.color_mapper_storage import set_color_mapper
    from SciQLop.components.catalogs.backend.dummy_provider import DummyProvider
    from SciQLop.components.plotting.ui.time_sync_panel import TimeSyncPanel
    from SciQLop.core import TimeRange

    panel = TimeSyncPanel("test-panel")
    base = datetime(2020, 1, 1, tzinfo=timezone.utc)
    panel.time_range = TimeRange(base.timestamp(), (base + timedelta(days=200)).timestamp())

    provider = DummyProvider(num_catalogs=1, events_per_catalog=3)
    catalog = provider.catalogs()[0]
    events = provider.events(catalog)
    events[0]._meta["class"] = "solar_wind"
    events[1]._meta["class"] = "magnetosheath"
    events[2]._meta["class"] = "solar_wind"

    set_color_mapper(catalog, ColorMapper(column="class"))

    overlay = CatalogOverlay(catalog=catalog, panel=panel)
    assert overlay.span_count == 3
    assert overlay._mapper.column == "class"


def test_overlay_update_color_mapper_recreates_spans(qtbot, qapp, tmp_path, monkeypatch):
    """Calling update_color_mapper should recreate spans with new colors."""
    monkeypatch.setattr(
        "SciQLop.components.settings.backend.entry.SCIQLOP_CONFIG_DIR",
        str(tmp_path),
    )
    from SciQLop.components.catalogs.backend.overlay import CatalogOverlay
    from SciQLop.components.catalogs.backend.color_mapper import ColorMapper
    from SciQLop.components.catalogs.backend.dummy_provider import DummyProvider
    from SciQLop.components.plotting.ui.time_sync_panel import TimeSyncPanel
    from SciQLop.core import TimeRange

    panel = TimeSyncPanel("test-panel")
    base = datetime(2020, 1, 1, tzinfo=timezone.utc)
    panel.time_range = TimeRange(base.timestamp(), (base + timedelta(days=200)).timestamp())

    provider = DummyProvider(num_catalogs=1, events_per_catalog=5)
    catalog = provider.catalogs()[0]

    overlay = CatalogOverlay(catalog=catalog, panel=panel)
    assert overlay.span_count == 5
    assert overlay._mapper.column is None

    # Switch to categorical mapping
    overlay.update_color_mapper(ColorMapper(column="class"))
    assert overlay.span_count == 5
    assert overlay._mapper.column == "class"

    # Switch to continuous mapping
    overlay.update_color_mapper(ColorMapper(column="score", colormap="plasma"))
    assert overlay.span_count == 5
    assert overlay._mapper.column == "score"

    # Switch back to uniform
    overlay.update_color_mapper(ColorMapper())
    assert overlay.span_count == 5
    assert overlay._mapper.column is None


def test_an_event_filter_draws_only_the_kept_events_and_none_draws_all(qtbot, qapp):
    from SciQLop.components.catalogs.backend.overlay import CatalogOverlay
    from SciQLop.components.catalogs.backend.dummy_provider import DummyProvider
    from SciQLop.components.plotting.ui.time_sync_panel import TimeSyncPanel
    from SciQLop.core import TimeRange

    panel = TimeSyncPanel("filter-panel")
    base = datetime(2020, 1, 1, tzinfo=timezone.utc)
    panel.time_range = TimeRange(base.timestamp(), (base + timedelta(days=400)).timestamp())
    catalog = DummyProvider(num_catalogs=1, events_per_catalog=3).catalogs()[0]
    overlay = CatalogOverlay(catalog=catalog, panel=panel)
    first, *rest = catalog.provider.events(catalog)
    overlay.set_event_filter({first.uuid})
    assert set(overlay._event_by_span_id) == {first.uuid} and overlay.span_count == 1
    overlay.set_event_filter(None)
    assert overlay.span_count == 3


def test_a_big_catalog_whose_events_arrive_later_draws_only_around_the_panel(qtbot, qapp):
    """A catalogue loading in the background is empty when dropped on a panel: it drew every event
    on arrival, freezing the window."""
    from SciQLop.components.catalogs.backend.overlay import CatalogOverlay
    from SciQLop.components.catalogs.backend.dummy_provider import DummyProvider
    from SciQLop.components.plotting.ui.time_sync_panel import TimeSyncPanel
    from SciQLop.core import TimeRange

    panel = TimeSyncPanel("late-panel")
    base = datetime(2020, 1, 1, tzinfo=timezone.utc)
    panel.time_range = TimeRange(base.timestamp(), (base + timedelta(days=200)).timestamp())
    provider = DummyProvider(num_catalogs=1, events_per_catalog=5000)
    catalog = provider.catalogs()[0]
    events = provider.events(catalog)
    provider._set_events(catalog, [])
    overlay = CatalogOverlay(catalog=catalog, panel=panel)
    provider._set_events(catalog, events)

    provider.events_changed.emit(catalog)

    assert 0 < overlay.span_count < 1000
    first_day = {e.uuid for e in events[:1]}
    assert first_day <= set(overlay._event_by_span_id)
    panel.time_range = TimeRange((base + timedelta(days=3000)).timestamp(), (base + timedelta(days=3200)).timestamp())
    qtbot.waitUntil(lambda: overlay.span_count and not first_day & set(overlay._event_by_span_id), timeout=3000)
