"""Build a SciQLopPlots remote-backed graph bound to a worker channel."""
from __future__ import annotations

import itertools

from SciQLopPlots import SciQLopPlot, PlotType
from .channel import RemoteChannel
from .registry import remote_registry
from ..color_axis import apply_color_axis
from SciQLop.core.product_kinds import product_kind_of

_channel_ids = itertools.count(1)


def _new_plot(target, plot_type: PlotType):
    if isinstance(target, SciQLopPlot):
        return target
    return target.create_plot(plot_type=plot_type)


def plot_remote(target, node, provider, product: list, *, plot_type: PlotType = PlotType.TimeSeries,
                error_reporter=None):
    """Create a remote-backed graph for *product* on *target*.

    Returns (plot, graph).  The graph's destroyed signal disposes the channel
    so the worker is released when the graph is removed.  The channel object
    is captured in the lambda — not the graph — which is safe per the
    Qt lifetime rules: disposed never touches the dying widget.
    """
    reg = remote_registry()
    worker = reg.worker_for(product)  # first: if it cannot start, no empty plot is left behind
    plot = _new_plot(target, plot_type)
    kind = product_kind_of(node)
    if kind is not None and kind.arity == 3:
        graph = plot.add_remote_color_map(node.display_name())
    else:
        labels = list(provider.labels(node))
        graph = plot.add_remote_line_graph(labels=labels)
        graph.set_name(node.display_name())
    pipeline = graph.remote_channel()
    channel = RemoteChannel(pipeline=pipeline, channel_id=next(_channel_ids),
                            transport=worker, colored=reg.is_colored(product),
                            name="/".join(product), error_reporter=error_reporter)
    graph._remote_channel = channel
    worker.register_channel(channel)
    blob, arity = reg.spec_for(product)
    worker.install(channel.channel_id, blob, arity)
    pipeline.data_requested.connect(channel.on_data_requested)
    graph.destroyed.connect(lambda *_: channel.dispose())
    apply_color_axis(plot, graph, provider.color_axis(node))
    return plot, graph
