from __future__ import annotations

from html import escape

from PySide6.QtCore import QObject, Signal, Qt, QTimer
from datetime import datetime, timezone

from SciQLopPlots import MultiPlotsVSpanCollection
from SciQLop.core import TimeRange
from SciQLop.components.catalogs.backend.provider import CatalogEvent, Catalog, Capability
from SciQLop.components.catalogs.backend.color_palette import color_for_catalog
from SciQLop.components.catalogs.backend.color_mapper import ColorMapper
from SciQLop.components.catalogs.backend.color_mapper_storage import get_color_mapper
from SciQLop.components.sciqlop_logging import getLogger

from speasy.core import make_utc_datetime

log = getLogger(__name__)

_HIT_TOLERANCE_PX = 3  # a zero-length event is still a target


def _cursor_time(plot) -> float | None:
    """The time under the mouse in *plot*, from its crosshair: None while the crosshair is off."""
    key = getattr(plot, "crosshair_key", None)
    t = key() if callable(key) else key
    return None if t is None or t != t else t


def _events_at_time(plot, events, t: float) -> list[CatalogEvent]:
    r = plot.time_axis().range()
    tolerance = _HIT_TOLERANCE_PX * (r.stop() - r.start()) / max(plot.width(), 1)
    return [e for e in events if e.start.timestamp() - tolerance <= t <= e.stop.timestamp() + tolerance]


def _covers_pixel(span, x: int) -> bool:
    """simplify: a span's pixels count from the plot area's left edge, *x* from the plot widget's,
    so this is off by the y axis' width and misses short events; only used with the crosshair off.
    Upgrade path: a SciQLopPlots pixel -> time mapping per plot, or pixels in widget coordinates."""
    r = span.pixel_key_range()
    return r.start() - _HIT_TOLERANCE_PX <= x <= r.stop() + _HIT_TOLERANCE_PX


def _format_tooltip(event: CatalogEvent, catalog_name: str) -> str:
    lines = [
        f"<b>{escape(catalog_name)}</b>",
        f"{event.start.strftime('%Y-%m-%d %H:%M:%S')} — {event.stop.strftime('%Y-%m-%d %H:%M:%S')}",
    ]
    for key, value in event.meta.items():
        lines.append(f"<b>{escape(str(key))}:</b> {escape(str(value))}")
    return "<br>".join(lines)


def _disconnect_pairs(pairs: list[tuple]) -> None:
    for signal, slot in pairs:
        try:
            signal.disconnect(slot)
        except RuntimeError:
            pass


def _disconnect_all_events(connections: dict[str, list[tuple]]) -> None:
    for pairs in connections.values():
        _disconnect_pairs(pairs)
    connections.clear()


class CatalogOverlay(QObject):
    """Draws events from one Catalog as vertical spans on a TimeSyncPanel."""

    event_clicked = Signal(object)  # CatalogEvent
    selection_changed = Signal()

    def __init__(self, catalog: Catalog, panel, parent: QObject | None = None):
        super().__init__(parent or panel)
        self._catalog = catalog
        self._panel = panel
        self._color = color_for_catalog(catalog.uuid)
        self._read_only = True
        self._spans_visible = True
        self._lazy = False
        self._mapper = get_color_mapper(catalog)
        self._only: set[str] | None = None  # the event filter's kept events; None draws them all

        self._span_collection = MultiPlotsVSpanCollection(panel)
        self._event_by_span_id: dict[str, CatalogEvent] = {}
        self._event_connections: dict[str, list[tuple]] = {}  # uuid -> [(signal, slot), ...]
        # The slots are closures, which PySide cannot tie to this overlay's lifetime, and
        # the events are provider-owned: when the panel dies without clear() they would
        # keep calling into deleted spans. Only the dict and the events are touched here.
        self.destroyed.connect(lambda *_, c=self._event_connections: _disconnect_all_events(c))

        # React to event list changes
        catalog.provider.events_changed.connect(self._on_events_changed)

        # Decide: lazy or eager
        all_events = self._shown_events()
        self._event_colors = self._mapper(all_events, self._color)
        if len(all_events) >= 5000:
            self._lazy = True
            self._debounce = QTimer(self)
            self._debounce.setSingleShot(True)
            self._debounce.setInterval(200)
            self._debounce.timeout.connect(self._refresh_visible)
            # Connect to panel time range changes
            if hasattr(panel, 'time_range_changed'):
                panel.time_range_changed.connect(self._on_time_range_changed)
            self._refresh_visible()
        else:
            for event in all_events:
                self._add_span(event)

    def clear(self) -> None:
        try:
            self._catalog.provider.events_changed.disconnect(self._on_events_changed)
        except RuntimeError:
            pass
        if self._lazy and hasattr(self._panel, 'time_range_changed'):
            try:
                self._panel.time_range_changed.disconnect(self._on_time_range_changed)
            except RuntimeError:
                pass
        self._delete_spans()

    @property
    def catalog(self) -> Catalog:
        return self._catalog

    @property
    def color(self) -> str:
        return self._color

    @color.setter
    def color(self, color: str) -> None:
        self._color = color
        # Redraw existing spans with the new color.
        all_events = list(self._event_by_span_id.values())
        self._event_colors = self._mapper(all_events, self._color)
        self._delete_spans()
        for event in all_events:
            self._add_span(event)

    @property
    def spans_visible(self) -> bool:
        """Hidden spans keep the catalog attached, so Jump mode still drives the panel."""
        return self._spans_visible

    @spans_visible.setter
    def spans_visible(self, visible: bool) -> None:
        # Hidden means no span at all: SciQLopPlots re-shows a span hidden with
        # set_visible() as soon as it scrolls into view (updateVisibleSpans).
        if visible == self._spans_visible:
            return
        self._spans_visible = visible
        if not visible:
            self._delete_spans()
        elif self._lazy:
            self._refresh_visible()
        else:
            all_events = self._shown_events()
            self._event_colors = self._mapper(all_events, self._color)
            for event in all_events:
                self._add_span(event)

    def _delete_spans(self) -> None:
        for uuid in list(self._event_connections):
            self._disconnect_event(uuid)
        for span in self._span_collection.spans():
            self._span_collection.delete_span(span.id)
        self._event_by_span_id.clear()

    @property
    def span_count(self) -> int:
        return len(self._event_by_span_id)

    @property
    def read_only(self) -> bool:
        return self._read_only

    @read_only.setter
    def read_only(self, value: bool) -> None:
        self._read_only = value
        for span in self._span_collection.spans():
            span.set_read_only(value)

    def select_event(self, event: CatalogEvent) -> None:
        span = self._span_collection.span(event.uuid)
        if span is not None:
            span.selected = True

    def update_color_mapper(self, mapper: ColorMapper) -> None:
        self._mapper = mapper
        all_events = list(self._event_by_span_id.values())
        self._event_colors = self._mapper(all_events, self._color)
        self._delete_spans()
        for event in all_events:
            self._add_span(event)

    def _add_span(self, event: CatalogEvent):
        if not self._spans_visible:
            return
        color = self._event_colors.get(event.uuid, self._color)
        tr = TimeRange(event.start.timestamp(), event.stop.timestamp())
        span = self._span_collection.create_span(
            tr,
            color=color,
            read_only=self._read_only,
            tool_tip=_format_tooltip(event, self._catalog.name),
            id=event.uuid,
        )
        self._event_by_span_id[event.uuid] = event

        # Bidirectional sync: event range <-> span range
        # A shared list (mutable) tracks the sync source to break feedback loops.
        sync_source = [None]  # 'span' or 'event'

        def _apply_event_to_span(e=event, s=span):
            sync_source[0] = 'event'
            s.set_range(TimeRange(e.start.timestamp(), e.stop.timestamp()))
            sync_source[0] = None

        # The debounce timer is created on first use: most events are never
        # edited, and one QTimer per span costs ~0.2 ms × thousands of events
        # at overlay construction.
        debounce = [None]

        def _on_event_changed(src=sync_source, t=debounce):
            if src[0] == 'span':
                return
            if t[0] is None:
                t[0] = QTimer(self)
                t[0].setSingleShot(True)
                t[0].setInterval(50)
                t[0].timeout.connect(_apply_event_to_span)
            t[0].start()

        def _on_span_changed(r, e=event, src=sync_source):
            if src[0] != 'event':
                src[0] = 'span'
                self._on_span_range_changed(r, e)
                src[0] = None

        def _refresh_tooltip(*_, e=event, s=span):
            s.set_tooltip(_format_tooltip(e, self._catalog.name))

        event.range_changed.connect(_on_event_changed)
        event.range_changed.connect(_refresh_tooltip)
        event.meta_changed.connect(_refresh_tooltip)
        span.range_changed.connect(_on_span_changed)
        _on_selection = lambda selected, e=event: self._on_span_selected(selected, e)
        span.selection_changed.connect(_on_selection)
        _on_delete = lambda e=event: self.delete_event(e)
        span.delete_requested.connect(_on_delete)
        self._event_connections[event.uuid] = [
            (event.range_changed, _on_event_changed),
            (event.range_changed, _refresh_tooltip),
            (event.meta_changed, _refresh_tooltip),
            (span.range_changed, _on_span_changed),
            (span.selection_changed, _on_selection),
            (span.delete_requested, _on_delete),
        ]
        return span

    def _disconnect_event(self, uuid: str) -> None:
        _disconnect_pairs(self._event_connections.pop(uuid, []))

    def _on_span_range_changed(self, new_range: TimeRange, event: CatalogEvent) -> None:
        event.start = make_utc_datetime(new_range.datetime_start())
        event.stop = make_utc_datetime(new_range.datetime_stop())

    def _on_time_range_changed(self, *args) -> None:
        if self._lazy:
            self._debounce.start()

    def _refresh_visible(self) -> None:
        """Load events visible in the current panel time range (with 2x margin)."""
        try:
            tr = self._panel.time_range
            duration = tr.stop() - tr.start()
            margin = duration  # 1x margin on each side
            start = datetime.fromtimestamp(tr.start() - margin, tz=timezone.utc)
            stop = datetime.fromtimestamp(tr.stop() + margin, tz=timezone.utc)
        except Exception:
            log.debug("Could not get panel time range for lazy refresh", exc_info=True)
            return

        new_events = self._shown_events(start, stop)
        new_uuids = {e.uuid for e in new_events}
        current_uuids = set(self._event_by_span_id.keys())
        # Assign (don't update): keeps the dict bounded to the visible window
        # instead of accumulating colors for every event ever panned over.
        self._event_colors = self._mapper(new_events, self._color)

        # Remove out-of-range spans
        for uuid in current_uuids - new_uuids:
            self._disconnect_event(uuid)
            if self._span_collection.span(uuid) is not None:
                self._span_collection.delete_span(uuid)
            self._event_by_span_id.pop(uuid, None)

        # Add new visible spans
        for event in new_events:
            if event.uuid not in current_uuids:
                self._add_span(event)

    def _shown_events(self, start=None, stop=None) -> list[CatalogEvent]:
        events = self._catalog.provider.events(self._catalog, start, stop)
        return events if self._only is None else [e for e in events if e.uuid in self._only]

    def set_event_filter(self, uuids: set[str] | None) -> None:
        """Draw only these events of the catalogue (the browser's "Show only these on the plots");
        None draws them all."""
        self._only = None if uuids is None else set(uuids)
        self._resync()

    def _on_events_changed(self, changed_catalog: Catalog) -> None:
        if changed_catalog.uuid == self._catalog.uuid:
            self._resync()

    def _resync(self) -> None:
        if self._lazy:
            self._refresh_visible()
            return
        current_uuids = set(self._event_by_span_id.keys())
        new_events = self._shown_events()
        new_uuids = {e.uuid for e in new_events}
        self._event_colors = self._mapper(new_events, self._color)

        # Remove stale spans
        for uuid in current_uuids - new_uuids:
            self._disconnect_event(uuid)
            if self._span_collection.span(uuid) is not None:
                self._span_collection.delete_span(uuid)
            self._event_by_span_id.pop(uuid, None)

        # Add new spans
        for event in new_events:
            if event.uuid not in current_uuids:
                self._add_span(event)

    @property
    def can_delete_events(self) -> bool:
        """Spans are editable (the panel is in edit mode) and the catalog allows deleting."""
        return not self._read_only and Capability.DELETE_EVENTS in self._catalog.provider.capabilities(self._catalog)

    def delete_event(self, event: CatalogEvent) -> None:
        if self.can_delete_events:
            self._catalog.provider.remove_event(self._catalog, event)

    def events_at(self, plot, x: int) -> list[CatalogEvent]:
        """Events whose span covers pixel column *x* (plot coordinates) of *plot*. The crosshair's time
        is exact on every plot; SciQLopPlots only gives span pixels in another frame (see _covers_pixel)."""
        if not self._spans_visible:
            return []
        t = _cursor_time(plot)
        if t is not None:
            return _events_at_time(plot, self._event_by_span_id.values(), t)
        return [self._event_by_span_id[s.id] for s in self._span_collection.spans()
                if s.id in self._event_by_span_id and _covers_pixel(s, x)]

    def selected_event(self) -> CatalogEvent | None:
        return next((self._event_by_span_id[s.id] for s in self._span_collection.spans()
                     if s.selected and s.id in self._event_by_span_id), None)

    def span_center_pixel(self, event: CatalogEvent) -> float | None:
        """simplify: counted from the plot area's left edge, not the widget's (see _covers_pixel)."""
        span = self._span_collection.span(event.uuid)
        if span is None:
            return None
        r = span.pixel_key_range()
        return (r.start() + r.stop()) / 2

    def _on_span_selected(self, selected: bool, event: CatalogEvent) -> None:
        if selected:
            self.event_clicked.emit(event)
        self.selection_changed.emit()
