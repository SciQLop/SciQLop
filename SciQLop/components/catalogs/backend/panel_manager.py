from __future__ import annotations

from enum import Enum
from uuid import uuid4
from datetime import datetime, timezone

from PySide6.QtCore import QObject, Signal, Qt
from PySide6.QtWidgets import QMenu

from SciQLop.components.catalogs.backend.provider import Catalog, Capability, CatalogEvent, CatalogProvider
from SciQLop.components.catalogs.backend.overlay import CatalogOverlay
from SciQLop.components.catalogs.backend.registry import CatalogRegistry
from SciQLop.components.catalogs.backend.color_palette import (
    color_for_catalog, catalog_color_changed, catalog_swatch_icon,
)
from SciQLop.core.ui.tooltips import rich_tooltip
from SciQLop.components.shortcuts import shortcut_text


ZERO_LENGTH_EVENT_MARGIN_S = 3600.0  # each side of an event with no duration: there is nothing to scale from


class InteractionMode(Enum):
    VIEW = "view"
    JUMP = "jump"
    EDIT = "edit"


# Wording split from the chrome-row mode combo's own tooltip
# (catalog_chrome.py's _make_mode_combo), kept in sync with it.
_MODE_TOOLTIPS = {
    InteractionMode.VIEW: "Click an event to select it.",
    InteractionMode.JUMP: "Picking an event in the catalog list sets the panel range to it.",
    InteractionMode.EDIT: "Hold Shift and click to start a new event, move, then click "
                          "again to finish (Esc cancels).",
}


class PanelCatalogManager(QObject):
    """Manages catalog overlays and interaction mode for one TimeSyncPanel."""

    event_clicked = Signal(object)  # CatalogEvent
    catalog_event_clicked = Signal(object, object)  # Catalog, CatalogEvent
    catalog_added = Signal(object)  # Catalog, once its overlay exists
    event_selection_changed = Signal()

    def __init__(self, panel, parent: QObject | None = None):
        super().__init__(parent or panel)
        self._panel = panel
        self._overlays: dict[str, CatalogOverlay] = {}
        self._mode = InteractionMode.VIEW
        self._panel.span_created.connect(self._on_span_created)
        registry = CatalogRegistry.instance()
        for provider in registry.providers():
            self._bind_provider(provider)
        registry.provider_registered.connect(self._bind_provider)
        catalog_color_changed.connect(self._on_catalog_color_changed)
        from SciQLop.components.catalogs.backend.color_mapper_storage import color_mapper_changed
        color_mapper_changed.connect(self._on_color_mapper_changed)

    def _on_color_mapper_changed(self, uuid: str) -> None:
        from SciQLop.components.catalogs.backend.color_mapper_storage import get_color_mapper
        overlay = self._overlays.get(uuid)
        if overlay is not None:
            overlay.update_color_mapper(get_color_mapper(overlay.catalog))

    def _bind_provider(self, provider) -> None:
        provider.catalog_removed.connect(self.remove_catalog)
        provider.capabilities_changed.connect(self._on_capabilities_changed)

    def _on_capabilities_changed(self, catalog) -> None:
        """Re-applying the mode re-reads every overlay's EDIT_EVENTS and the creation targets."""
        self.mode = self._mode

    def _on_catalog_color_changed(self, uuid: str) -> None:
        overlay = self._overlays.get(uuid)
        if overlay is not None:
            overlay.color = color_for_catalog(uuid)
        self._apply_span_creation_state()

    @property
    def panel(self):
        return self._panel

    @property
    def catalog_uuids(self) -> set[str]:
        return set(self._overlays.keys())

    def overlays(self) -> list[CatalogOverlay]:
        """The panel's catalogue overlays, in the order they were added."""
        return list(self._overlays.values())

    @property
    def mode(self) -> InteractionMode:
        return self._mode

    @mode.setter
    def mode(self, value: InteractionMode) -> None:
        self._mode = value
        for uuid, overlay in self._overlays.items():
            if value == InteractionMode.EDIT:
                caps = overlay.catalog.provider.capabilities(overlay.catalog)
                overlay.read_only = Capability.EDIT_EVENTS not in caps
            else:
                overlay.read_only = True
        self._update_creation_target_choices()
        self._apply_span_creation_state()
        chrome = getattr(self._panel, '_catalog_chrome', None)
        if chrome is not None:
            chrome.mode = value.value

    def add_catalog(self, catalog: Catalog, show_spans: bool = True) -> None:
        if catalog.uuid in self._overlays:
            return
        overlay = CatalogOverlay(catalog=catalog, panel=self._panel, parent=self)
        overlay.spans_visible = show_spans
        overlay.event_clicked.connect(lambda event, c=catalog: self._on_event_clicked(event, c))
        overlay.selection_changed.connect(self.event_selection_changed)
        self._overlays[catalog.uuid] = overlay
        # Apply current mode
        if self._mode == InteractionMode.EDIT:
            caps = catalog.provider.capabilities(catalog)
            overlay.read_only = Capability.EDIT_EVENTS not in caps
        else:
            overlay.read_only = True
        self._update_creation_target_choices()
        self._apply_span_creation_state()
        self.catalog_added.emit(catalog)

    def remove_catalog(self, catalog: Catalog) -> None:
        overlay = self._overlays.pop(catalog.uuid, None)
        if overlay is not None:
            overlay.clear()
            overlay.deleteLater()
        self._update_creation_target_choices()
        self._apply_span_creation_state()

    def overlay(self, catalog_uuid: str) -> CatalogOverlay | None:
        return self._overlays.get(catalog_uuid)

    def event_at(self, plot, x: int) -> tuple[CatalogOverlay, CatalogEvent] | None:
        """The event whose span is under pixel column *x* of *plot*, with its overlay; the
        narrowest one when spans overlap, as it is the hardest to reach any other way."""
        hits = [(overlay, event) for overlay in self._overlays.values() for event in overlay.events_at(plot, x)]
        return min(hits, key=lambda hit: hit[1].stop - hit[1].start, default=None)

    def selected_event(self) -> tuple[CatalogOverlay, CatalogEvent] | None:
        """The event whose span is selected on this panel, with its overlay."""
        return next(((overlay, event) for overlay in self._overlays.values()
                     if (event := overlay.selected_event()) is not None), None)

    @property
    def jump_zoom_out_factor(self) -> float:
        """Visible range around a picked event as a multiple of its duration."""
        chrome = self._catalog_chrome()
        if chrome is not None:
            return chrome.zoom_out_factor
        from SciQLop.components.catalogs.backend.jump_settings import CatalogJumpSettings
        return CatalogJumpSettings().zoom_out_factor

    def _jump_to_event(self, event: CatalogEvent) -> None:
        from SciQLop.core import TimeRange
        duration = event.stop.timestamp() - event.start.timestamp()
        if duration <= 0:
            margin = ZERO_LENGTH_EVENT_MARGIN_S
        else:
            margin = duration * (self.jump_zoom_out_factor - 1) / 2
        self._panel.time_range = TimeRange(
            event.start.timestamp() - margin,
            event.stop.timestamp() + margin,
        )

    def select_event(self, event: CatalogEvent) -> None:
        for overlay in self._overlays.values():
            overlay.select_event(event)
        if self._mode == InteractionMode.JUMP:
            self._jump_to_event(event)

    def build_catalogs_menu(self, parent_menu: QMenu) -> QMenu:
        menu = parent_menu.addMenu("Catalogs")
        menu.setToolTipsVisible(True)
        menu.menuAction().setToolTip(rich_tooltip(
            "Catalogs",
            "Overlay catalog events on this panel."))
        self._add_loaded_catalog_entries(menu)
        registry = CatalogRegistry.instance()
        for provider in registry.providers():
            provider_menu = QMenu(provider.name, menu)
            provider_menu.setToolTipsVisible(True)
            menu.addMenu(provider_menu)
            for catalog in provider.catalogs():
                target_menu = self._get_or_create_submenu(provider_menu, provider, catalog.path)
                action = target_menu.addAction(catalog.name)
                action.setToolTip(rich_tooltip(
                    catalog.name,
                    "Show or hide this catalog's events on the panel."))
                action.setCheckable(True)
                action.setChecked(catalog.uuid in self._overlays)
                action.toggled.connect(
                    lambda checked, c=catalog: self.add_catalog(c) if checked else self.remove_catalog(c)
                )
        self._add_contributed_entries(menu)

        menu.addSeparator()
        mode_menu = QMenu("Mode\t" + shortcut_text("panel.cycle_catalog_mode"), menu)
        mode_menu.setToolTipsVisible(True)
        menu.addMenu(mode_menu)
        for m in InteractionMode:
            label = m.value.capitalize()
            action = mode_menu.addAction(label)
            action.setToolTip(rich_tooltip(label, _MODE_TOOLTIPS[m]))
            action.setCheckable(True)
            action.setChecked(m == self._mode)
            action.triggered.connect(lambda checked, mode=m: setattr(self, 'mode', mode))
        return menu

    def _add_contributed_entries(self, menu: QMenu) -> None:
        from SciQLop.components.command_palette.menu_entries import add_menu_entries
        from SciQLop.core.menus import PANEL_CATALOGS
        add_menu_entries(menu, PANEL_CATALOGS, {"panel": self._panel.objectName()})

    def _add_loaded_catalog_entries(self, menu: QMenu) -> None:
        """One submenu per catalog shown on this panel: remove it, or reach
        its color actions without a trip to the catalog tree."""
        if not self._overlays:
            return
        for overlay in self._overlays.values():
            self._add_loaded_catalog_submenu(menu, overlay.catalog)
        menu.addSeparator()

    def _add_loaded_catalog_submenu(self, menu: QMenu, catalog: Catalog) -> None:
        from SciQLop.components.catalogs.ui.color_menus import (
            add_catalog_color_actions, build_color_by_menu, sample_events,
        )
        sub = menu.addMenu(catalog_swatch_icon(catalog.uuid), catalog.name)
        sub.setObjectName(f"loaded_catalog_{catalog.uuid}")
        sub.setToolTipsVisible(True)
        remove_action = sub.addAction("Remove from panel")
        remove_action.setToolTip(rich_tooltip(
            "Remove from panel",
            "Stop showing this catalog's events on the panel."))
        remove_action.triggered.connect(lambda: self.remove_catalog(catalog))
        self._add_show_spans_action(sub, catalog)
        sub.addSeparator()
        add_catalog_color_actions(sub, catalog, dialog_parent=self._panel)
        build_color_by_menu(sub, catalog, sample_events(catalog), dialog_parent=self._panel)

    def _add_show_spans_action(self, menu: QMenu, catalog: Catalog) -> None:
        overlay = self._overlays[catalog.uuid]
        action = menu.addAction("Show spans")
        action.setToolTip(rich_tooltip(
            "Show spans",
            "Untick to keep only Jump mode: picking an event still moves the panel."))
        action.setCheckable(True)
        action.setChecked(overlay.spans_visible)
        action.toggled.connect(lambda visible: setattr(overlay, "spans_visible", visible))

    @staticmethod
    def _get_or_create_submenu(menu: QMenu, provider, path: list[str]) -> QMenu:
        current = menu
        for depth, segment in enumerate(path, start=1):
            existing = next((action.menu() for action in current.actions()
                             if action.menu() and action.data() == segment), None)
            if existing is None:
                existing = QMenu(provider.folder_display_name(path[:depth]) or segment, current)
                existing.setToolTipsVisible(True)
                existing.menuAction().setData(segment)
                current.addMenu(existing)
            current = existing
        return current

    def editable_catalogs(self) -> list[Catalog]:
        """The panel's catalogs that new events can be added to."""
        result = []
        for overlay in self._overlays.values():
            cat = overlay.catalog
            caps = cat.provider.capabilities(cat)
            if Capability.CREATE_EVENTS in caps:
                result.append(cat)
        return result

    def attach_chrome(self, chrome) -> None:
        """Wire the panel's chrome row as soon as its container adds it. Wiring
        it lazily on first use missed a mode picked in the chrome combo (or by
        Ctrl+Shift+M) before anything else touched the manager: the combo
        showed one mode while the panel and its right-click menu kept another."""
        chrome.target_changed.connect(lambda _: self._apply_span_creation_state())
        chrome.mode_changed.connect(self._on_chrome_mode_changed)
        chrome.zoom_out_changed.connect(self._on_zoom_out_changed)
        chrome.new_catalog_requested.connect(self._create_catalog_for_new_events)
        chrome.mode = self._mode.value

    def _create_catalog_for_new_events(self) -> None:
        """The chrome's "New catalog…": create it, show it on this panel, make it the creation target."""
        answer = _ask_new_catalog(self._panel)
        if answer is None:
            return
        provider, name = answer
        catalog = provider.create_catalog(name)
        self.add_catalog(catalog)
        self._catalog_chrome().select_target(catalog.uuid)
        self._apply_span_creation_state()

    def _catalog_chrome(self):
        return getattr(self._panel, '_catalog_chrome', None)

    @staticmethod
    def _on_zoom_out_changed(value: float) -> None:
        from SciQLop.components.catalogs.backend.jump_settings import CatalogJumpSettings
        with CatalogJumpSettings() as settings:
            settings.zoom_out_factor = value

    def _on_chrome_mode_changed(self, value: str) -> None:
        try:
            self.mode = InteractionMode(value)
        except ValueError:
            pass

    def _update_creation_target_choices(self) -> None:
        chrome = self._catalog_chrome()
        if chrome is None:
            return
        if self._mode != InteractionMode.EDIT:
            chrome.clear_targets()
            return
        editable = self.editable_catalogs()
        chrome.set_targets([(c.name, c.uuid) for c in editable])

    def _apply_span_creation_state(self) -> None:
        chrome = self._catalog_chrome()
        if chrome is None:
            return
        uuid = chrome.selected_target()
        enabled = self._mode == InteractionMode.EDIT and uuid is not None
        self._panel.set_span_creation_enabled(enabled)
        if enabled:
            if hasattr(self._panel, 'set_span_creation_modifier'):
                self._panel.set_span_creation_modifier(Qt.ShiftModifier)
            self._panel.set_span_creation_color(color_for_catalog(uuid))

    def _on_span_created(self, raw_span) -> None:
        chrome = self._catalog_chrome()
        if self._mode != InteractionMode.EDIT or chrome is None:
            raw_span.deleteLater()
            return
        target_uuid = chrome.selected_target()
        if target_uuid is None:
            raw_span.deleteLater()
            return
        tr = raw_span.range
        raw_span.deleteLater()
        overlay = self._overlays.get(target_uuid)
        if overlay is None:
            return
        cat = overlay.catalog
        start = datetime.fromtimestamp(tr.start(), tz=timezone.utc)
        stop = datetime.fromtimestamp(tr.stop(), tz=timezone.utc)
        event = CatalogEvent(uuid=str(uuid4()), start=start, stop=stop)
        cat.provider.add_event(cat, event)

    def _on_event_clicked(self, event: CatalogEvent, catalog: Catalog | None = None) -> None:
        self.event_clicked.emit(event)
        self.catalog_event_clicked.emit(catalog, event)


def _ask_new_catalog(parent) -> tuple[CatalogProvider, str] | None:
    """Ask where (when several sources can hold new catalogs) and under which name; None when cancelled."""
    from PySide6.QtWidgets import QInputDialog
    providers = [p for p in CatalogRegistry.instance().providers()
                 if Capability.CREATE_CATALOGS in p.capabilities()]
    if not providers:
        return None
    provider = providers[0]
    if len(providers) > 1:
        names = [p.name for p in providers]
        choice, ok = QInputDialog.getItem(parent, "New catalog", "Create it in:", names, 0, False)
        if not ok:
            return None
        provider = providers[names.index(choice)]
    name, ok = QInputDialog.getText(parent, "New catalog", "Catalog name:")
    return (provider, name.strip()) if ok and name.strip() else None


def _shows(manager: PanelCatalogManager, provider_name: str, catalog_uuid: str) -> bool:
    overlay = manager.overlay(catalog_uuid)
    provider = overlay.catalog.provider if overlay is not None else None
    return provider is not None and provider.name == provider_name


def panels_showing(main_window, provider_name: str, catalog_uuid: str) -> list:
    """The open time panels whose catalog manager shows that catalog."""
    panels = (main_window.plot_panel(name) for name in main_window.plot_panels())
    return [p for p in panels if p is not None and _shows(p.catalog_manager, provider_name, catalog_uuid)]
