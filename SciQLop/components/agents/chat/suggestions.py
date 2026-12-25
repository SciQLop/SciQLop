"""What the `/`, `@` and `#` menus of the chat list."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, Iterable, List, NamedTuple, Optional, Tuple

from PySide6.QtCore import QObject, Signal

from SciQLop.components.products.search import ProductSearch, is_searchable

from ..workspace import current_workspace_dir
from .references import Token, one_line, quoted

_MOST_OF_A_KIND = 4  # so that products stay in sight
_MOST_FILES = 5000
_LONGEST_NAME = 50  # in the text; the agent gets the whole one
_SKIPPED_FOLDERS = {"__pycache__", "node_modules", "venv"}
HINT = "hint"  # a line that says something and can't be picked


class Suggestion(NamedTuple):
    mark: str      # what is put in the text: "@FGM b_gse"
    meaning: str   # what the agent is told; empty for a command, which speaks for itself
    kind: str
    detail: str = ""

    @property
    def label(self) -> str:
        return self.mark if self.mark.startswith("/") else self.mark[1:]


def _mark(trigger: str, name: str) -> str:
    name = one_line(name)
    return trigger + (name if len(name) <= _LONGEST_NAME else name[:_LONGEST_NAME - 1] + "…")


def matching(suggestions: Iterable[Suggestion], query: str) -> List[Suggestion]:
    """Those that hold every word of *query*, in any order."""
    words = query.lower().split()
    return [s for s in suggestions if all(word in f"{s.label} {s.detail}".lower() for word in words)]


# ------------------------------------------------------------------ files

def _relative_files(root: str) -> Iterable[str]:
    for folder, folders, names in os.walk(root):
        folders[:] = sorted(f for f in folders if not f.startswith(".") and f not in _SKIPPED_FOLDERS)
        yield from (os.path.relpath(os.path.join(folder, name), root).replace(os.sep, "/")
                    for name in sorted(names) if not name.startswith("."))


def dropped_file(path: str) -> Suggestion:
    root = os.path.realpath(current_workspace_dir())
    path = os.path.realpath(path)
    relative = os.path.relpath(path, root) if os.path.splitdrive(path)[0] == os.path.splitdrive(root)[0] else ".."
    if relative.split(os.sep)[0] != "..":
        return file_suggestion(relative.replace(os.sep, "/"))
    return Suggestion(_mark("@", os.path.basename(path)), f"the file {quoted(path)}, outside the workspace", "file",
                      os.path.dirname(path))


def file_suggestion(path: str) -> Suggestion:
    folder, _, name = path.rpartition("/")
    return Suggestion(_mark("@", name), f"the file {quoted(path)} of the workspace", "file", folder)


def workspace_files() -> List[Suggestion]:
    # simplify: stops at 5,000 files, in the order of their folders; index them in a worker if workspaces get larger.
    paths = [path for path, _ in zip(_relative_files(str(current_workspace_dir())), range(_MOST_FILES))]
    return [file_suggestion(path) for path in paths]


# ----------------------------------------------------- catalogues, products

def catalogue_paths() -> List[str]:
    from SciQLop.user_api.catalogs import catalogs
    return catalogs.list()


def catalogue_suggestion(path: str) -> Suggestion:
    *folders, name = path.split("//")
    return Suggestion(_mark("@", name), f"the catalogue {quoted(path)}: catalogs.get({quoted(path)})", "catalogue",
                      " / ".join(folders))


def product_suggestion(path: List[str]) -> Suggestion:
    from SciQLopPlots import ProductsModel, ProductsModelNodeType
    parts = path[1:] if path[0] == "root" else path
    node, name = ProductsModel.node(path), quoted("//".join(parts))
    is_folder = node is not None and node.node_type() != ProductsModelNodeType.PARAMETER
    return Suggestion(_mark("@", parts[-1]), f"the folder {name} of the products tree" if is_folder else f"the product {name}",
                      "product", " / ".join(parts[:-1]))


def _parameters(paths: Iterable[List[str]]) -> List[List[str]]:
    from SciQLopPlots import ProductsModel, ProductsModelNodeType
    nodes = [(path, ProductsModel.node(path)) for path in paths]
    return [path for path, node in nodes if node is None or node.node_type() == ProductsModelNodeType.PARAMETER]


# ------------------------------------------------------ the screen, the session

Interval = Tuple[datetime, datetime]


@dataclass
class Screen:
    panels: List[str] = field(default_factory=list)
    current: Optional[str] = None
    time_range: Optional[Interval] = None
    event: Optional[Tuple[datetime, datetime, str, str]] = None  # start, stop, catalogue, uuid
    variables: Dict[str, str] = field(default_factory=dict)


def _iso(time: datetime) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ")


def _short_interval(start: datetime, stop: datetime) -> str:
    same_day = start.date() == stop.date()
    return f"{start:%Y-%m-%d %H:%M:%S} – {stop:{'%H:%M:%S' if same_day else '%Y-%m-%d %H:%M:%S'}}"


def time_range_suggestion(start: datetime, stop: datetime, panel: str = "") -> Suggestion:
    where = f"the time range on screen in {quoted(panel)}" if panel else "the time range"
    return Suggestion(f"#{_short_interval(start, stop)}", f"{where}: {_iso(start)} to {_iso(stop)}", "time range",
                      f"on screen in {panel}" if panel else "")


def event_suggestion(start: datetime, stop: datetime, catalogue: str, uuid: str) -> Suggestion:
    return Suggestion(f"#event {start:%Y-%m-%d %H:%M:%S}",
                      f"the event from {_iso(start)} to {_iso(stop)} of the catalogue {quoted(catalogue)} "
                      f"(uuid {quoted(uuid)})", "event", f"selected, in {catalogue}")


def panel_suggestion(name: str, is_current: bool = False) -> Suggestion:
    return Suggestion(_mark("#", name), f"the plot panel named {quoted(name)}", "panel", "current panel" if is_current else "")


def plot_suggestion(panel: str, index: int, curves: List[str]) -> Suggestion:
    name = ", ".join(curves) or f"plot {index + 1}"
    shown = f", which shows {', '.join(map(quoted, curves))}" if curves else ""
    return Suggestion(f"{_mark('#', name)} in {one_line(panel)}",
                      f"the plot at index {index} of the plot panel named {quoted(panel)}{shown}", "plot", panel)


def screen_suggestions(on_screen: Screen) -> List[Suggestion]:
    current, found = on_screen.current, []
    if current:
        found.append(panel_suggestion(current, True))
    if current and on_screen.time_range:
        found.append(time_range_suggestion(*on_screen.time_range, current))
    if on_screen.event:
        found.append(event_suggestion(*on_screen.event))
    found += [panel_suggestion(name, False) for name in on_screen.panels if name != current]
    return found + [Suggestion(f"#{name}", f"the variable `{name}` of the Python session ({summary})", "variable", summary)
                    for name, summary in on_screen.variables.items()]


def _interval_of(panel) -> Optional[Interval]:
    from speasy.core import make_utc_datetime
    try:
        return make_utc_datetime(panel.time_range.start()), make_utc_datetime(panel.time_range.stop())
    except Exception:
        return None


def _selected_event(panel) -> Optional[Tuple[datetime, datetime, str, str]]:
    manager = getattr(getattr(panel, "_impl", None), "catalog_manager", None)
    selected = manager.selected_event() if manager is not None else None
    if selected is None:
        return None
    overlay, event = selected
    return event.start, event.stop, overlay.catalog.name, event.uuid


def screen(main_window) -> Screen:
    from ..tools import context, kernel
    from ..tools._builder import _kernel_manager
    name = context._active_panel_name(main_window)
    panel = context._panel(name) if name else None
    shell = getattr(_kernel_manager(), "shell", None)
    return Screen(panels=context._panel_names(), current=name,
                  time_range=_interval_of(panel) if panel is not None else None,
                  event=_selected_event(panel) if panel is not None else None,
                  variables={name: type(value).__name__ for name, value in kernel.variables(shell).items()}
                  if shell is not None else {})


# -------------------------------------------------------------- the menus

_PRODUCTS_HINT = Suggestion("@Go on typing to search the products", "", HINT)


class Suggestions(QObject):
    """Answers a token with what fits it, best first. Products follow later: their search runs aside."""

    ready = Signal(list)

    def __init__(self, main_window, parent=None):
        super().__init__(parent)
        self._main_window = main_window
        self._commands: List[Suggestion] = []
        self._listed: List[Suggestion] = []  # everything the open menu can show, products aside
        self._found: List[Suggestion] = []
        self._products_found: List[Suggestion] = []
        self.asked: Optional[Token] = None
        self._products = ProductSearch(self)
        self._products.found.connect(self._on_products)

    def set_commands(self, commands: Iterable[str]) -> None:
        self._commands = [Suggestion(c, "", "command", getattr(c, "description", "")) for c in sorted(set(commands))]

    def ask(self, token: Token) -> None:
        is_new = self.asked is None or (self.asked.trigger, self.asked.start) != (token.trigger, token.start)
        self.asked = token
        if is_new:
            self._listed = self._list(token.trigger)
        self._found = self._matches(token)
        if token.trigger != "@":
            self._products.stop()
            self.ready.emit(self._found)
        elif is_searchable(token.query):
            self._products.search(token.query)
            # The last answer's products stay while the new one is on its way, or the list would jump at each key.
            self.ready.emit([*self._found, *matching(self._products_found, token.query)])
        else:
            self._products.stop()
            self._products_found = []
            self.ready.emit([*self._found, _PRODUCTS_HINT] if self._found or not token.query else [])

    def stop(self) -> None:
        self.asked = None
        self._products_found = []
        self._products.stop()

    def _list(self, trigger: str) -> List[Suggestion]:
        if trigger == "/":
            return self._commands
        if trigger == "#":
            return screen_suggestions(screen(self._main_window))
        return [*map(catalogue_suggestion, catalogue_paths()), *workspace_files()]

    def _matches(self, token: Token) -> List[Suggestion]:
        if token.trigger == "/":
            found = [s for s in self._listed if s.mark.lower().startswith(f"/{token.query.lower()}")]
            return [] if [s.mark for s in found] == [f"/{token.query}"] else found
        found = matching(self._listed, token.query)
        if token.trigger == "#":
            return found
        return [s for kind in ("catalogue", "file") for s in [f for f in found if f.kind == kind][:_MOST_OF_A_KIND]]

    def _on_products(self, paths: List[List[str]]) -> None:
        if self.asked is not None and self.asked.trigger == "@":
            self._products_found = [product_suggestion(path) for path in _parameters(paths)]
            self.ready.emit([*self._found, *self._products_found])
