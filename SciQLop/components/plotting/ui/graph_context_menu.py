"""'Copy Python code' submenu for the panel context menu.

  Copy Python code ▶
      Whole panel                             — SciQLop reproducer for the whole panel
      This plot (Bx, By)                      — SciQLop reproducer for the right-clicked plot
      This plot as a notebook (matplotlib)    — one notebook snippet for all its curves

The two "This plot" items only appear for a right-click on a plot. The notebook
item comes from each curve's provider ``python_notebook_snippet``; a plot whose
curves come from several providers gets one notebook item per provider. Items
only appear when a snippet exists; the submenu is absent when there is none.

A separate "Graphs" submenu holds the `graph` menu entries, one submenu per
graph that has some, whatever its provider.
"""
from __future__ import annotations

from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QMenu

from SciQLop.components.command_palette.menu_entries import add_menu_entries
from SciQLop.core.menus import GRAPH
from SciQLop.core.graph_context import context_of, graph_name, provider_for
from SciQLop.components.plotting.panel_introspection import ordered_plots, plot_graphs
from SciQLop.components.plotting.ui.graph_context_snippets import (
    live_plot_reproducer_snippet, panel_reproducer_snippet,
)

NOTEBOOK_LABEL = "This plot as a notebook (matplotlib)"


def _copy(text: str) -> None:
    QGuiApplication.clipboard().setText(text)


def _contexts_by_provider(graphs) -> dict:
    groups: dict = {}
    for ctx in filter(None, map(context_of, graphs)):
        provider = provider_for(ctx)
        if provider is not None:
            groups.setdefault(provider.name, (provider, []))[1].append(ctx)
    return groups


def _notebook_snippets(graphs) -> list[tuple[str, str]]:
    """(provider name, snippet) for each provider that can plot its curves of this plot in a notebook."""
    snippets = []
    for name, (provider, ctxs) in _contexts_by_provider(graphs).items():
        try:
            snippet = provider.python_notebook_snippet(ctxs, graph=graphs[0])
        except Exception:
            snippet = None
        if snippet:
            snippets.append((name, snippet))
    return snippets


def _plot_items(panel, plot) -> list[tuple[str, str]]:
    graphs = plot_graphs(plot)
    if not graphs:
        return []
    reproducer = live_plot_reproducer_snippet(panel, plot)
    names = ", ".join(graph_name(g) for g in graphs)
    notebooks = _notebook_snippets(graphs)
    return ([(f"This plot ({names})", reproducer)] if reproducer else []) + [
        (NOTEBOOK_LABEL if len(notebooks) == 1 else f"{NOTEBOOK_LABEL}: {name}", snippet)
        for name, snippet in notebooks]


def _add_copy_actions(menu, items) -> None:
    for label, snippet in items:
        a = menu.addAction(label)
        a.triggered.connect(lambda _checked=False, s=snippet: _copy(s))


def add_graph_context_actions(menu, panel, plot=None) -> None:
    """Append the 'Copy Python code ▶' and 'Graphs ▶' submenus to ``menu`` for ``panel``;
    ``plot`` is the right-clicked plot, if any."""
    _add_snippet_menu(menu, panel, plot)
    _add_graph_entries_menu(menu, panel)


def _add_graph_entries_menu(menu, panel) -> None:
    """A 'Graphs ▶' submenu with one submenu per graph that has menu entries; absent when none has."""
    graphs = QMenu("Graphs", menu)
    for plot in ordered_plots(panel):
        for g in plot_graphs(plot):
            sub = graphs.addMenu(graph_name(g))
            if not add_menu_entries(sub, GRAPH, {"panel": panel.objectName(), "graph": graph_name(g)}):
                graphs.removeAction(sub.menuAction())
    if graphs.actions():
        menu.addSeparator()
        menu.addMenu(graphs)


def _add_snippet_menu(menu, panel, plot) -> None:
    """Append a 'Copy Python code ▶' submenu; no-op if there is nothing to copy."""
    panel_snippet = panel_reproducer_snippet(panel)
    items = ([("Whole panel", panel_snippet)] if panel_snippet else []) + (
        _plot_items(panel, plot) if plot is not None else [])
    if not items:
        return
    menu.addSeparator()
    sub = menu.addMenu("Copy Python code")
    sub.setToolTipsVisible(True)
    sub.menuAction().setToolTip("Copy a paste-ready snippet that reproduces the panel or this plot.")
    _add_copy_actions(sub, items)
