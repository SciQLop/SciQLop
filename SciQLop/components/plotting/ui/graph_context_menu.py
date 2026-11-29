"""Hierarchical 'Copy Python code' submenu for the panel context menu.

  Copy Python code ▶
      Whole panel                  — one SciQLop reproducer for the whole panel
      ───
      Bt ▶                         — one submenu per plot, titled with its graph names
          SciQLop                  — the plot's reproducer
          Notebook (matplotlib)    — the graph's other variants, from its provider
      Bx, By ▶
          SciQLop
          Bx: Notebook (matplotlib)
          By: Notebook (matplotlib)

The plot's SciQLop reproducer replaces each graph's own "Reproduce in SciQLop"
variant; a graph keeps it only when the plot has no reproducer. Items only
appear when a snippet exists; the submenu is absent when there is none.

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

GRAPH_SCIQLOP_VARIANT = "Reproduce in SciQLop"


def _copy(text: str) -> None:
    QGuiApplication.clipboard().setText(text)


def _per_graph_variants(graph) -> dict:
    ctx = context_of(graph)
    if ctx is None:
        return {}
    provider = provider_for(ctx)
    if provider is None:
        return {}
    try:
        return provider.python_snippets(ctx, graph=graph) or {}
    except Exception:
        return {}


def _plot_label(graphs) -> str:
    return ", ".join(graph_name(g) for g in graphs)


def _graph_items(graphs, plot_has_reproducer: bool) -> list[tuple[str, str]]:
    prefix = len(graphs) > 1
    return [(f"{graph_name(g)}: {label}" if prefix else label, snippet)
            for g in graphs
            for label, snippet in _per_graph_variants(g).items()
            if snippet and not (plot_has_reproducer and label == GRAPH_SCIQLOP_VARIANT)]


def _plot_items(panel, plot) -> tuple[str, list[tuple[str, str]]]:
    """The plot's submenu title and its (label, snippet) items."""
    graphs = plot_graphs(plot)
    reproducer = live_plot_reproducer_snippet(panel, plot)
    items = [("SciQLop", reproducer)] if reproducer else []
    return _plot_label(graphs), items + _graph_items(graphs, bool(reproducer))


def _add_copy_actions(menu, items) -> None:
    for label, snippet in items:
        a = menu.addAction(label)
        a.triggered.connect(lambda _checked=False, s=snippet: _copy(s))


def add_graph_context_actions(menu, panel) -> None:
    """Append the 'Copy Python code ▶' and 'Graphs ▶' submenus to ``menu`` for ``panel``."""
    _add_snippet_menu(menu, panel)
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


def _add_snippet_menu(menu, panel) -> None:
    """Append a 'Copy Python code ▶' submenu; no-op if no graph is eligible for any snippet."""
    panel_snippet = panel_reproducer_snippet(panel)
    plots = [(title, items) for title, items in (_plot_items(panel, p) for p in ordered_plots(panel)) if items]
    if not (panel_snippet or plots):
        return

    menu.addSeparator()
    sub = menu.addMenu("Copy Python code")
    sub.setToolTipsVisible(True)
    sub.menuAction().setToolTip(
        "Copy a paste-ready snippet that reproduces the panel, a plot or a "
        "curve.")

    if panel_snippet:
        _add_copy_actions(sub, [("Whole panel", panel_snippet)])
        if plots:
            sub.addSeparator()

    for title, items in plots:
        _add_copy_actions(sub.addMenu(title), items)
