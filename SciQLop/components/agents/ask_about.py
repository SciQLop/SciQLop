"""Ask the assistant about what the user points at: a plot, events, a product. Nothing is sent, only named."""
from __future__ import annotations

from dataclasses import dataclass
from typing import List

from SciQLop.components.command_palette.arg_types import (CatalogArg, EventsArg, PanelArg, ProductArg, resolve_catalog_arg)
from SciQLop.components.command_palette.backend.registry import CommandArg, Completion, PaletteCommand
from SciQLop.core.graph_context import graph_name
from SciQLop.core.menus import CATALOG_EVENTS, CATALOG_TREE, MENUS, PANEL, PRODUCT_TREE, MenuEntry

from .chat.dropped import catalogues, events_of
from .chat.suggestions import Suggestion, panel_suggestion, plot_suggestion, product_suggestion
from .chat_dock import NO_ASSISTANT_NOTICE, current_agent_backend, name_in_chat

_LABEL = "Ask the assistant…"
_WHOLE_PANEL = ""
_MOST_EVENTS = 20


def _main_window():
    from SciQLop.core.sciqlop_application import sciqlop_app
    return sciqlop_app().main_window


def _curves(plot) -> List[str]:
    return [graph_name(graph) for graph in plot.plottables()]


@dataclass
class _OpenPanelArg(PanelArg):
    def completions(self, context: dict) -> list[Completion]:
        return [c for c in super().completions(context) if c.value != "__new__"]


@dataclass
class _PlotArg(CommandArg):
    """A plot of the panel picked before, by its place."""
    name: str = "plot"

    def completions(self, context: dict) -> list[Completion]:
        panel = _main_window().plot_panel(context.get("panel", ""))
        plots = panel.plots() if panel is not None else []
        return [Completion(value=_WHOLE_PANEL, display="The whole panel"),
                *(Completion(value=str(i), display=", ".join(_curves(plot)) or f"Plot {i + 1}")
                  for i, plot in enumerate(plots))]


def _ask_about(things: List[Suggestion]) -> None:
    window = _main_window()
    if things and not name_in_chat(window, things):
        window.statusBar().showMessage(NO_ASSISTANT_NOTICE)


def ask_about_plot(panel: str = "", plot: str = _WHOLE_PANEL) -> None:
    widget = _main_window().plot_panel(panel)
    plots = widget.plots() if widget is not None else []
    if plot.isdigit() and int(plot) < len(plots):
        _ask_about([plot_suggestion(panel, int(plot), _curves(plots[int(plot)]))])
    elif widget is not None:
        _ask_about([panel_suggestion(panel)])


def ask_about_events(catalog: str = "", events: str = "") -> None:
    """Of a few events, each is named; of many, or of none, their catalogue is."""
    found = resolve_catalog_arg(catalog)
    if found is None:
        return
    named = events_of(found, events.split(",")) if events and events.count(",") < _MOST_EVENTS else []
    _ask_about(named or catalogues([found]))


def ask_about_product(product: str = "") -> None:
    if product:
        _ask_about([product_suggestion(product.split("//"))])


def _assistant_there(_context: dict) -> bool:
    return current_agent_backend(_main_window()) is not None


_COMMANDS = (
    PaletteCommand("sciqlop.agents.ask_plot", "Ask the assistant about a plot",
                   "Name a plot or a panel in the chat, to ask something about it.", ask_about_plot,
                   [_OpenPanelArg(), _PlotArg()], keywords=["agent", "AI", "chat"]),
    PaletteCommand("sciqlop.agents.ask_events", "Ask the assistant about events",
                   "Name events of a catalogue in the chat, to ask something about them.", ask_about_events,
                   [CatalogArg(), EventsArg()], keywords=["agent", "AI", "chat"]),
    PaletteCommand("sciqlop.agents.ask_product", "Ask the assistant about a product",
                   "Name a product in the chat, to ask something about it.", ask_about_product,
                   [ProductArg()], keywords=["agent", "AI", "chat"]),
)
_ENTRIES = ((PANEL, "ask_plot"), (CATALOG_EVENTS, "ask_events"), (CATALOG_TREE, "ask_events"), (PRODUCT_TREE, "ask_product"))


def _entry(location: str, command: str) -> MenuEntry:
    def when(context: dict) -> bool:
        return _assistant_there(context) and (command != "ask_events" or "catalog" in context)

    return MenuEntry(f"sciqlop.agents.{command}.{location}", location, f"sciqlop.agents.{command}", _LABEL, when, order=-1)


def register_ask_commands(registry) -> None:
    for command in _COMMANDS:
        registry.register(command)
    for location, command in _ENTRIES:
        MENUS.contribute(_entry(location, command), owner="sciqlop", replace=True)
