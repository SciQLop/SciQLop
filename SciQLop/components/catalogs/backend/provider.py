from __future__ import annotations
import bisect
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from speasy.core import make_utc_datetime
from typing import TYPE_CHECKING, Any, Callable, ClassVar
from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QIcon

if TYPE_CHECKING:
    from SciQLop.core.knobs import KnobSpec  # noqa: F401  forward-ref target


_SENTINEL = object()


class CatalogEvent(QObject):
    """Minimal event: uuid + time interval + optional metadata."""
    range_changed = Signal()
    meta_changed = Signal(str)  # key

    def __init__(self, uuid: str, start: datetime, stop: datetime,
                 meta: dict[str, Any] | None = None, parent: QObject | None = None):
        super().__init__(parent)
        self._uuid = uuid
        self._start = make_utc_datetime(start)
        self._stop = make_utc_datetime(stop)
        self._meta = dict(meta or {})

    @property
    def uuid(self) -> str:
        return self._uuid

    @property
    def start(self) -> datetime:
        return self._start

    @start.setter
    def start(self, value: datetime) -> None:
        value = make_utc_datetime(value)
        if value != self._start:
            self._start = value
            self.range_changed.emit()

    @property
    def stop(self) -> datetime:
        return self._stop

    @stop.setter
    def stop(self, value: datetime) -> None:
        value = make_utc_datetime(value)
        if value != self._stop:
            self._stop = value
            self.range_changed.emit()

    @property
    def meta(self) -> dict[str, Any]:
        return self._meta

    def set_meta(self, key: str, value: Any) -> None:
        """Update one metadata key in place, emitting meta_changed if it changed."""
        if self._meta.get(key, _SENTINEL) == value:
            return
        self._meta[key] = value
        self.meta_changed.emit(key)

    def remove_meta(self, key: str) -> None:
        if key in self._meta:
            del self._meta[key]
            self.meta_changed.emit(key)


class Capability(str, Enum):
    EDIT_EVENTS = "edit_events"
    CREATE_EVENTS = "create_events"
    DELETE_EVENTS = "delete_events"
    CREATE_CATALOGS = "create_catalogs"
    DELETE_CATALOGS = "delete_catalogs"
    EXPORT_EVENTS = "export_events"
    IMPORT_EVENTS = "import_events"
    IMPORT_FILES = "import_files"
    SAVE = "save"
    SAVE_CATALOG = "save_catalog"
    RENAME_CATALOG = "rename_catalog"
    MOVE_CATALOG = "move_catalog"
    SEARCHES = "searches"  # smart catalogues: a search picks their events (create_smart_catalog...)


class Creation(str, Enum):
    """What the tree's "New" menu can make at a place; the menu lists them in this order."""
    CATALOG = "catalog"
    SMART_CATALOG = "smart_catalog"  # an empty catalogue, its search box opened to search all events
    FOLDER = "folder"
    PROJECT = "project"              # asked of the provider as a whole: new_project()


class NodeType(str, Enum):
    PROVIDER = "provider"
    FOLDER = "folder"
    CATALOG = "catalog"


class Section(str, Enum):
    """The catalogue tree's top level: what a catalogue is to the person, whoever provides it."""
    MINE = "mine"            # their own catalogues, where new ones go
    SHARED = "shared"        # projects shared with others, theirs or not
    REFERENCE = "reference"  # read-only lists from outside: public catalogues, AMDA, plugin lists


@dataclass(frozen=True)
class Placement:
    """Where a provider's catalogues, or one of its top folders, show in the tree."""
    section: Section
    inline: bool = False      # shown directly in the section, under no node of their own
    can_create: bool = True   # offers "New catalog…" (if the provider can create at all)


@dataclass
class Catalog:
    uuid: str
    name: str
    provider: CatalogProvider | None = None
    path: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class CatalogSearch:
    """A smart catalogue's search: ``query`` is its text (None when the rule has no text form),
    ``source`` the catalogue it looks in (None: all events), ``rule`` what is stored, ``public``
    whether it searches the public catalogues on the server instead."""
    query: str | None
    source: "Catalog | None"
    rule: dict
    public: bool = False


@dataclass(frozen=True)
class EventBadge:
    """A small icon on an event's row, with what it means as its tooltip."""
    icon: QIcon
    tooltip: str


@dataclass
class ProviderAction:
    name: str
    callback: Callable[[Catalog], None]
    icon: QIcon | None = None
    tooltip: str | None = None
    group: str | None = None  # the submenu it goes in: actions of one group are listed together
    enabled: bool = True  # False: shown greyed out, to say what is under way ("Connecting…")


class CatalogProvider(QObject):
    """Abstract base class for catalog data providers."""

    CATALOG_WORD: ClassVar[str] = "catalog"  # how its menus and rows spell it ("catalogue" for some)
    # Names of providers SciQLop no longer has, whose catalogues this one took in: an old notebook path
    # ("My Catalogs//X") still reaches them, in this provider's default folder.
    FORMER_NAMES: ClassVar[tuple[str, ...]] = ()

    catalog_added = Signal(object)
    catalog_removed = Signal(object)
    catalog_renamed = Signal(object)
    catalog_moved = Signal(object)
    events_changed = Signal(object)
    error_occurred = Signal(str)
    dirty_changed = Signal(object, bool)  # (catalog, is_dirty)
    event_meta_changed = Signal(object, object, str)  # (catalog, event, key)
    event_range_changed = Signal(object, object)  # (catalog, event): one signal, not a connection per event
    loading_started = Signal(object)   # catalog
    loading_finished = Signal(object)  # catalog
    folder_added = Signal(list)    # path segments for an explicit folder
    folder_removed = Signal(list)  # path segments for an explicit folder
    status_changed = Signal()      # provider-level state changed (e.g. connection)
    attribute_spec_changed = Signal(object, str)  # (catalog, key)
    capabilities_changed = Signal(object)  # a catalog, or None for all of this provider's (and the provider itself)
    notice = Signal(str)  # information for the user that is not an error
    open_requested = Signal(object)  # a catalogue to show now, its filter box focused (a search to edit)
    sections_changed = Signal()  # placement() answers differently: the tree places everything again
    event_badges_changed = Signal(object)  # a catalog, or None for all: event_badge() answers differently

    def __init__(self, name: str, parent: QObject | None = None, description: str = ""):
        super().__init__(parent)
        self._name = name
        self._description = description
        self._events: dict[str, list[CatalogEvent]] = {}
        self._dirty_catalogs: set[str] = set()
        self._provider_dirty: bool = False
        self._needs_sort: set[str] = set()
        self._suppress_events_changed: set[str] = set()
        self._catalogs_following: dict[CatalogEvent, dict[str, Catalog]] = {}
        self._attribute_specs: dict[str, dict[str, "KnobSpec"]] = {}  # catalog_uuid → {key: spec}
        from .registry import CatalogRegistry
        CatalogRegistry.instance().register(self)

    @property
    def name(self) -> str:
        return self._name

    @property
    def description(self) -> str:
        return self._description

    def catalogs(self) -> list[Catalog]:
        raise NotImplementedError

    def events(self, catalog: Catalog, start: datetime | None = None,
               stop: datetime | None = None) -> list[CatalogEvent]:
        """Events of *catalog*, optionally restricted to those overlapping
        the [start, stop] window (an event counts as soon as any part of it
        falls inside the window)."""
        self._ensure_sorted(catalog.uuid)
        event_list = self._events.get(catalog.uuid, [])
        if start is None and stop is None:
            return list(event_list)
        key = lambda e: e.start
        hi = len(event_list) if stop is None else bisect.bisect_right(
            event_list, make_utc_datetime(stop), key=key)
        if start is None:
            return event_list[:hi]
        start = make_utc_datetime(start)
        return [e for e in event_list[:hi] if e.stop >= start]

    def columns(self, catalog: Catalog) -> list[str]:
        """The catalogue's own order of its meta columns (a VOTable's FIELD order), or [] when it has none."""
        return []

    def _ensure_sorted(self, catalog_uuid: str) -> None:
        if catalog_uuid not in self._needs_sort:
            return
        event_list = self._events.get(catalog_uuid)
        if event_list is not None:
            event_list.sort(key=lambda e: e.start)
        self._needs_sort.discard(catalog_uuid)

    def capabilities(self, catalog: Catalog | None = None) -> set[str]:
        return set()

    def is_loading(self, catalog: Catalog) -> bool:
        """True while *catalog*'s events are still being fetched in the
        background; meanwhile `events()` returns only what has arrived."""
        return False

    def attribute_spec(self, catalog: Catalog, key: str):
        """Return the typed spec (`KnobSpec`) for an event metadata attribute,
        or ``None`` if the provider has no schema for *key* (free-form).

        Resolution order:
          1. User-declared specs (set via :meth:`set_attribute_spec`).
          2. Built-in defaults from :meth:`_default_attribute_spec` (e.g. rating,
             author, tags) shared across all providers.
          3. Subclass-specific overrides (when subclasses provide their own).

        Subclasses overriding this method SHOULD call
        ``super().attribute_spec(...)`` first and only fall back to their
        built-ins when it returns ``None``.

        Used by the editor delegate to pick a constrained widget (range-bound
        spinbox, combo, …) instead of inferring the type from current values.
        """
        if catalog is not None:
            user_spec = self._attribute_specs.get(catalog.uuid, {}).get(key)
            if user_spec is not None:
                return user_spec
        return self._default_attribute_spec(key)

    @staticmethod
    def _default_attribute_spec(key: str):
        """Built-in spec defaults shared across providers."""
        from SciQLop.core.knobs import IntKnob, StringKnob, StringListKnob
        if key == "rating":
            # tscat stores 1-10 and cocat any integer; a narrower editor
            # range would clamp events rated by other tools when edited.
            return IntKnob(name=key, min=1, max=10, default=3,
                           description="Event rating (1-10)")
        if key == "author":
            return StringKnob(name=key, default="",
                              description="Event author")
        if key == "tags":
            return StringListKnob(name=key, default=(),
                                  description="Free-form tags")
        return None

    def set_attribute_spec(self, catalog: Catalog, key: str, spec) -> None:
        """Declare a user-defined schema for an event metadata attribute.

        Stored in-memory by default; subclasses override
        :meth:`_persist_attribute_spec` to push to backend persistence.
        Emits ``attribute_spec_changed`` after a successful update.
        """
        self._attribute_specs.setdefault(catalog.uuid, {})[key] = spec
        self._persist_attribute_spec(catalog, key, spec)
        self.attribute_spec_changed.emit(catalog, key)

    def remove_attribute_spec(self, catalog: Catalog, key: str) -> None:
        """Drop a user-declared schema. Emits ``attribute_spec_changed``."""
        catalog_specs = self._attribute_specs.get(catalog.uuid, {})
        if key not in catalog_specs:
            return
        del catalog_specs[key]
        self._persist_attribute_spec_removal(catalog, key)
        self.attribute_spec_changed.emit(catalog, key)

    def _persist_attribute_spec(self, catalog: Catalog, key: str, spec) -> None:
        """Subclass hook: push the schema to backend persistence (e.g. catalog
        attribute, CRDT map). Default is no-op (in-memory only)."""
        pass

    def _persist_attribute_spec_removal(self, catalog: Catalog, key: str) -> None:
        """Subclass hook: drop the schema from backend persistence."""
        pass

    def event_badge(self, catalog: Catalog, event: CatalogEvent) -> EventBadge | None:
        """Called for every painted row: answer from memory, never from a file or the network."""
        return None

    def actions(self, catalog: Catalog | None = None) -> list[ProviderAction]:
        return []

    def folder_actions(self, path: list[str]) -> list[ProviderAction]:
        """Actions available on an explicit folder node (e.g. room join/leave)."""
        return []

    def handle_event_drop(
        self,
        target_catalog: Catalog,
        events: list[CatalogEvent],
        action: str = "link",
        source_catalog: Catalog | None = None,
    ) -> None:
        """Receive an event drop on a catalog of this provider.

        action ∈ {"link", "move", "duplicate"}:
        - "link":      add the same UUID to target (no-op for events already there)
        - "move":      add to target then remove from source
        - "duplicate": insert a fresh UUID copy into target
        """
        if not events:
            return
        caps = self.capabilities()
        if Capability.CREATE_EVENTS not in caps and action != "link":
            raise PermissionError(f"{self.name} does not allow CREATE_EVENTS")
        existing_uuids = {e.uuid for e in self._events.get(target_catalog.uuid, [])}
        for ev in events:
            if action == "duplicate":
                self.add_event(target_catalog, self._copy_event(ev))
            elif action == "link" and ev.uuid in existing_uuids:
                continue  # already in target — no-op per docstring
            else:
                self.add_event(target_catalog, ev)
        if action == "move" and source_catalog is not None:
            for ev in events:
                self.remove_event(source_catalog, ev)

    @staticmethod
    def _copy_event(ev: CatalogEvent) -> CatalogEvent:
        import uuid as _uuid
        return CatalogEvent(
            uuid=str(_uuid.uuid4()),
            start=ev.start, stop=ev.stop,
            meta=dict(ev.meta),
        )

    def folder_display_name(self, path: list[str]) -> str | None:
        """Custom display name for an explicit folder. Return None to use the default."""
        return None

    def creations(self, path: list[str] | None) -> frozenset[Creation]:
        """What the tree's "New" menu offers at ``path``; None asks for the provider as a whole (a new
        project). By default catalogues and folders where it can create catalogues, a smart catalogue
        too when it has searches. The placement can still refuse a place (Placement.can_create)."""
        caps = self.capabilities()
        if path is None or Capability.CREATE_CATALOGS not in caps:
            return frozenset()
        smart = {Creation.SMART_CATALOG} if Capability.SEARCHES in caps else set()
        return frozenset({Creation.CATALOG, Creation.FOLDER, *smart})

    def new_project(self) -> None:
        """Make a new project, asking what it needs (its name): offered when creations(None) has PROJECT."""
        raise NotImplementedError(f"{self.name} makes no projects")

    def placement(self, folder: str | None) -> Placement | None:
        """Where this provider shows in the catalogue tree.

        Asked with None for the provider as a whole: the default is one node named after it, in
        Reference. A provider that answers None there is asked for each of its top-level folders
        instead (cocat-rs places each project), and its catalogues at the root go to Reference."""
        return Placement(Section.REFERENCE) if folder is None else None

    def folders(self) -> list[list[str]]:
        """The folders announced with ``folder_added`` that still stand: a tree made later shows
        them too, even empty."""
        return []

    def section_note(self, section: Section) -> str | None:
        """A line of text the tree shows in *section*, e.g. why it is empty. Re-read on
        ``status_changed``."""
        return None

    def open_section_note(self, section: Section) -> None:
        """The person double-clicked the line of :meth:`section_note`: do what it says, if it says something to do."""

    def can_move_catalog(self, catalog: Catalog, path: list[str]) -> bool:
        """Whether :meth:`move_catalog` can take *catalog* to *path*; otherwise a drop copies it."""
        return Capability.MOVE_CATALOG in self.capabilities(catalog)

    def default_folder(self) -> list[str]:
        """The folder a notebook path naming none means (``"provider//name"``). The root by
        default; a provider that keeps every catalogue in a folder names its usual one."""
        return []

    def node_icon(self, node_type: NodeType, path: list[str] | None = None) -> QIcon | None:
        """Return a custom icon for a node type, or None for default."""
        return None

    def catalog_icon(self, catalog: Catalog) -> QIcon | None:
        """A catalogue's own tree icon, or None for its colour swatch."""
        return None

    # ---- the event table's filter ----

    def event_filter(self, catalog: "Catalog", parent) -> Any:
        """The filter shown above this catalogue's events (a ui.event_filter.EventFilter); None for
        the plain text one. Internal for now: not documented for plugins yet."""
        return None

    def filter_events(self, catalog: "Catalog", text: str) -> list[CatalogEvent]:
        """The catalogue's events a filter text keeps, in this provider's own filter language: by
        default a piece of text found in any column, as the event table shows it."""
        from .event_text import event_text, text_keeps
        events = self.events(catalog)
        kept = text_keeps([(e.uuid, event_text(e)) for e in events], text)
        return events if kept is None else [e for e in events if e.uuid in kept]

    # ---- smart catalogues: only for a provider with Capability.SEARCHES ----

    def create_smart_catalog(self, name: str, path: list[str] | None, query: str,
                             source: "Catalog | None" = None) -> "Catalog":
        """A catalogue whose events a search picks, among all events or those of ``source``."""
        raise PermissionError(f"{self.name} has no smart catalogues")

    def catalog_search(self, catalog: "Catalog") -> CatalogSearch | None:
        """None for a catalogue that has no search."""
        return None

    def set_catalog_search(self, catalog: "Catalog", query: str | None = None, source: "Catalog | None" = None,
                           rule: dict | None = None) -> None:
        """Give the catalogue a search, as text (``query``, ``source``) or as a rule; it becomes smart."""
        raise PermissionError(f"{self.name} has no smart catalogues")

    def remove_catalog_search(self, catalog: "Catalog") -> None:
        """It keeps the events it lists and stops adding events."""
        raise PermissionError(f"{self.name} has no smart catalogues")

    def freeze_catalog(self, catalog: "Catalog", name: str) -> "Catalog":
        """A plain catalogue holding the events this one holds now, beside it."""
        raise PermissionError(f"{self.name} has no smart catalogues")

    def node_tooltip(self, node_type: NodeType, path: list[str] | None = None,
                     catalog: Catalog | None = None) -> str | None:
        """Tooltip for a tree node: *path* is given for a folder, *catalog* for a catalog.
        None keeps the default (the provider's description on its own row, nothing elsewhere)."""
        return None

    @contextmanager
    def batch_events_update(self, catalog: Catalog):
        """Coalesce ``events_changed`` emissions for *catalog* into a single
        one fired on exit. Use around bulk add/remove loops so per-event UI
        refreshes (overlays, tables) don't turn a save into O(N²) work."""
        self._suppress_events_changed.add(catalog.uuid)
        try:
            yield
        finally:
            self._suppress_events_changed.discard(catalog.uuid)
            self.events_changed.emit(catalog)

    def _emit_events_changed(self, catalog: Catalog) -> None:
        if catalog.uuid not in self._suppress_events_changed:
            self.events_changed.emit(catalog)

    # One method slot for every event, found back with sender(): PySide scans all the connections to
    # closures each time a sender dies, so a closure per event made closing a big catalog quadratic.
    def _follow_range(self, catalog: Catalog, event: CatalogEvent) -> None:
        followers = self._catalogs_following.setdefault(event, {})
        if not followers:
            event.range_changed.connect(self._on_followed_range_changed)
        followers[catalog.uuid] = catalog

    def _unfollow_range(self, catalog_uuid: str, event: CatalogEvent) -> None:
        followers = self._catalogs_following.get(event)
        if followers is None:
            return
        followers.pop(catalog_uuid, None)
        if not followers:
            del self._catalogs_following[event]
            try:
                event.range_changed.disconnect(self._on_followed_range_changed)
            except RuntimeError:
                pass

    def _unfollow_ranges_of(self, catalog_uuid: str) -> None:
        for event in self._events.get(catalog_uuid, []):
            self._unfollow_range(catalog_uuid, event)

    def _on_followed_range_changed(self) -> None:
        event = self.sender()
        for catalog in list(self._catalogs_following.get(event, {}).values()):
            self._on_event_range_changed(event, catalog)
            self.event_range_changed.emit(catalog, event)

    def _set_events(self, catalog: Catalog, events: list[CatalogEvent]) -> None:
        self._unfollow_ranges_of(catalog.uuid)
        self._events[catalog.uuid] = sorted(events, key=lambda e: e.start)
        for event in events:
            self._follow_range(catalog, event)

    def _add_event(self, catalog: Catalog, event: CatalogEvent) -> None:
        if catalog.uuid not in self._events:
            self._events[catalog.uuid] = []
        self._ensure_sorted(catalog.uuid)
        bisect.insort(self._events[catalog.uuid], event, key=lambda e: e.start)
        self._follow_range(catalog, event)
        self._emit_events_changed(catalog)

    def _remove_event(self, catalog: Catalog, event: CatalogEvent) -> None:
        event_list = self._events.get(catalog.uuid, [])
        try:
            event_list.remove(event)
        except ValueError:
            pass
        if event not in event_list:
            self._unfollow_range(catalog.uuid, event)
        self._emit_events_changed(catalog)

    def add_event(self, catalog: Catalog, event: CatalogEvent) -> None:
        """Public API: add an event to a catalog. Override for backend persistence."""
        self._add_event(catalog, event)
        self.mark_dirty(catalog)

    def remove_event(self, catalog: Catalog, event: CatalogEvent) -> None:
        """Public API: remove an event from a catalog. Override for backend persistence."""
        self._remove_event(catalog, event)
        self.mark_dirty(catalog)

    def set_event_meta(self, catalog: Catalog, event: CatalogEvent, key: str, value: Any) -> None:
        """Public API: set one metadata key on an event. Override for backend persistence."""
        if event.meta.get(key, _SENTINEL) == value:
            return
        event.set_meta(key, value)
        self.event_meta_changed.emit(catalog, event, key)
        self.mark_dirty(catalog)

    def remove_event_meta(self, catalog: Catalog, event: CatalogEvent, key: str) -> None:
        """Public API: remove one metadata key from an event. Override for backend persistence."""
        if key not in event.meta:
            return
        event.remove_meta(key)
        self.event_meta_changed.emit(catalog, event, key)
        self.mark_dirty(catalog)

    def set_events_meta(self, catalog: Catalog, events: list[CatalogEvent],
                        key: str, value: Any) -> None:
        """Public API: bulk variant. Default delegates to ``set_event_meta`` per
        event so subclass overrides of ``set_event_meta`` apply automatically.
        Override directly when the backend supports a real batch primitive.
        """
        for event in events:
            self.set_event_meta(catalog, event, key, value)

    def create_catalog(self, name: str, path: list[str] | None = None) -> Catalog:
        """Public API: create a new catalog. Override for backend persistence."""
        raise NotImplementedError

    def rename_catalog(self, catalog: Catalog, new_name: str) -> None:
        """Public API: rename a catalog. Override for backend persistence."""
        pass

    def move_catalog(self, catalog: Catalog, new_path: list[str]) -> None:
        """Public API: relocate a catalog under *new_path*, preserving its uuid.

        Default updates ``catalog.path`` in memory and emits ``catalog_moved``.
        Subclasses with persistent backends must override to also persist the
        new path.
        """
        if list(catalog.path) == list(new_path):
            return
        catalog.path = list(new_path)
        self.catalog_moved.emit(catalog)
        self.mark_dirty(catalog)

    def remove_catalog(self, catalog: Catalog) -> None:
        """Public API: remove a catalog. Override for backend persistence."""
        self._unfollow_ranges_of(catalog.uuid)
        self._events.pop(catalog.uuid, None)
        self._dirty_catalogs.discard(catalog.uuid)
        self._needs_sort.discard(catalog.uuid)
        self.catalog_removed.emit(catalog)
        self.mark_provider_dirty()

    def _on_event_range_changed(self, event: CatalogEvent, catalog: Catalog) -> None:
        event_list = self._events.get(catalog.uuid, [])
        if event in event_list:
            self._needs_sort.add(catalog.uuid)
            self.mark_dirty(catalog)

    def mark_dirty(self, catalog: Catalog) -> None:
        if catalog.uuid not in self._dirty_catalogs:
            self._dirty_catalogs.add(catalog.uuid)
            self.dirty_changed.emit(catalog, True)

    def mark_provider_dirty(self) -> None:
        """Flag the provider as having pending changes that aren't tied to a
        single surviving catalog (e.g. a catalog deletion). The `*` indicator
        on the provider node tracks this in addition to per-catalog dirty.
        """
        if not self._provider_dirty:
            self._provider_dirty = True
            self.dirty_changed.emit(None, True)

    def is_dirty(self, catalog: Catalog | None = None) -> bool:
        if catalog is None:
            return self._provider_dirty or len(self._dirty_catalogs) > 0
        return catalog.uuid in self._dirty_catalogs

    def save(self) -> None:
        self._do_save()
        dirty_uuids = set(self._dirty_catalogs)
        self._dirty_catalogs.clear()
        was_provider_dirty = self._provider_dirty
        self._provider_dirty = False
        for cat in self.catalogs():
            if cat.uuid in dirty_uuids:
                self.dirty_changed.emit(cat, False)
        if was_provider_dirty:
            self.dirty_changed.emit(None, False)

    def save_catalog(self, catalog: Catalog) -> None:
        self._do_save_catalog(catalog)
        if catalog.uuid in self._dirty_catalogs:
            self._dirty_catalogs.discard(catalog.uuid)
            self.dirty_changed.emit(catalog, False)

    def _do_save(self) -> None:
        pass

    def _do_save_catalog(self, catalog: Catalog) -> None:
        pass
