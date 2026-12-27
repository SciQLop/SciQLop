"""Open plots follow their virtual product: they take its new version, and say when it is gone.

simplify: products that run in another process keep the version they were plotted with; follow them in
backend/remote when one is redefined often enough to matter."""
from __future__ import annotations

from typing import Iterator

from SciQLopPlots import ProductsModel

from SciQLop.components.plotting.backend.easy_provider import VIRTUAL_PRODUCTS, EasyProvider
from SciQLop.components.plotting.ui import time_sync_panel as panels
from SciQLop.core.graph_context import GraphRichRefs, attach_context, build_vp_ctx, context_of, rich_of
from SciQLop.core.source_kinds import VP


def follow_virtual_product_updates() -> None:
    """Main thread only. Marks the signals object it connected, so it is idempotent."""
    signals = VIRTUAL_PRODUCTS.signals
    if not getattr(signals, "_plots_follow", False):
        signals.added.connect(_show_new_version)
        signals.removed.connect(_say_removed)
        signals._plots_follow = True


def _graphs_of(provider: EasyProvider) -> Iterator[tuple]:
    """(plot, graph, fetch callback) of each open graph of the product at this provider's path."""
    from SciQLop.user_api.gui import get_main_window
    window = get_main_window()
    path = "/".join(provider.path)
    for plot in [plot for name in (window.plot_panels() if window else ())
                 for plot in getattr(window.plot_panel(name), "plots", list)()]:
        for graph in plot.plottables():
            ctx, rich = context_of(graph), rich_of(graph)
            if ctx is not None and ctx.kind == VP and ctx.vp_path == path and rich is not None:
                yield plot, graph, getattr(rich.fetch_callback, "_inner", rich.fetch_callback)


def _say_removed(provider: EasyProvider) -> None:
    for _plot, _graph, callback in _graphs_of(provider):
        callback.stop(f"{callback.error_reporter.name} was removed: this plot keeps the data it has.")


def _show_new_version(provider: EasyProvider) -> None:
    for plot, graph, callback in _graphs_of(provider):
        if callback.provider is provider:
            continue
        node = ProductsModel.node(provider.path)
        if _drawn_alike(callback.provider, provider):
            _switch(plot, graph, callback, provider, node)
        else:
            callback.stop(f"{callback.error_reporter.name} is now another type of product: plot it again to see it.")


def _drawn_alike(old: EasyProvider, new: EasyProvider) -> bool:
    return old.drawn_as() == new.drawn_as()


def _switch(plot, graph, callback, provider: EasyProvider, node) -> None:
    callback.follow(provider, node)
    if hasattr(graph, "set_labels") and callback is rich_of(graph).fetch_callback:  # a projection's name its curve
        graph.set_labels(provider.labels(node))
    callback._post_fetch = panels._register_graph_hints(provider, node, (plot, graph), plot)
    _describe(graph, provider)
    if hasattr(graph, "set_prefetch_margin"):
        graph.set_prefetch_margin(0.0)
    panels._apply_prefetch_margin(graph, provider)
    _give_inputs(plot, graph, callback, provider, node)
    panels._trigger_refetch(graph)


def _describe(graph, provider: EasyProvider) -> None:
    old, rich = context_of(graph), rich_of(graph)
    new = build_vp_ctx(graph, panel_name=old.panel_name, plot_index=old.plot_index, vp_path=provider.path,
                       provider_name=provider.name, callback=provider._callback, graph_type=old.graph_type,
                       product_path=old.product_path, knobs=old.knobs)
    attach_context(graph, new.model_copy(update={"reduce": old.reduce}),
                   GraphRichRefs(callback=provider._callback, knobs_model=provider._knobs_model,
                                 fetch_callback=rich.fetch_callback))


def _give_inputs(plot, graph, callback, provider: EasyProvider, node) -> None:
    specs = provider.get_knobs(node)
    state = callback.knob_state
    if state is None:
        panels._attach_knob_state(provider, node, callback, (plot, graph))
    elif state.specs != specs:
        panels._remove_knob_ui(graph)
        state.replace_specs(specs)
        if specs:
            panels._install_knob_ui(graph, plot, state)
