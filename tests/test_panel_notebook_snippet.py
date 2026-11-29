"""'Whole panel as a notebook (matplotlib)': one figure, one subplot per panel plot."""
from unittest.mock import MagicMock

import numpy as np
import pytest

SPEASY = "SpeasyNotebookTest"


@pytest.fixture
def speasy_provider():
    from SciQLop.components.plotting.backend.data_provider import providers
    from SciQLop.plugins.speasy_provider.speasy_provider import SpeasyPlugin
    p = SpeasyPlugin.__new__(SpeasyPlugin)
    p._name = SPEASY
    providers[SPEASY] = p
    yield p
    providers.pop(SPEASY, None)


def _speasy_graph(panel, speasy_id, index=None):
    from SciQLop.components.plotting.ui.time_sync_panel import plot_static_data
    from SciQLop.core.graph_context import build_speasy_ctx, attach_context
    x = np.array([0.0, 1.0])
    _, graph = plot_static_data(panel, x, x, **({} if index is None else {"index": index}))
    graph.set_name(speasy_id)
    ctx = build_speasy_ctx(graph, panel_name=panel.objectName(), plot_index=0, speasy_id=speasy_id,
                           graph_type="Line", product_path=speasy_id.split("/"))
    ctx.provider_name = SPEASY
    attach_context(graph, ctx)


@pytest.fixture
def panel(qtbot, speasy_provider):
    """Plot 0: amda/a. Plot 1: static data only. Plot 2: amda/b and amda/c."""
    from SciQLop.components.plotting.ui.time_sync_panel import TimeSyncPanel, plot_static_data
    panel = TimeSyncPanel("nb", show_search_overlay=False)
    qtbot.addWidget(panel)
    _speasy_graph(panel, "amda/a")
    plot_static_data(panel, np.array([0.0, 1.0]), np.array([0.0, 1.0]))
    _speasy_graph(panel, "amda/b")
    _speasy_graph(panel, "amda/c", index=2)
    return panel


def _run(snippet, monkeypatch):
    """Execute ``snippet`` with speasy.get_data mocked; returns (figure, {speasy_id: variable mock}, calls)."""
    import matplotlib.pyplot as plt
    import speasy
    variables = {}

    def get_data(speasy_id, start, stop, **kwargs):
        return variables.setdefault(speasy_id, MagicMock(name=speasy_id))

    monkeypatch.setattr(speasy, "get_data", MagicMock(side_effect=get_data))
    monkeypatch.setattr(plt, "show", lambda *a, **k: None)
    namespace = {}
    exec(snippet, namespace)
    fig = namespace["fig"]
    plt.close(fig)
    return fig, variables, [c.args[0] for c in speasy.get_data.call_args_list]


def test_panel_notebook_has_one_shared_x_subplot_per_plot(panel, monkeypatch):
    from SciQLop.components.plotting.ui.graph_context_snippets import panel_notebook_snippet
    snippet = panel_notebook_snippet(panel)
    fig, variables, calls = _run(snippet, monkeypatch)
    axes = fig.axes
    assert len(axes) == 3
    assert calls == ["amda/a", "amda/b", "amda/c"]
    assert variables["amda/a"].plot.call_args.kwargs["ax"] is axes[0]
    assert variables["amda/b"].plot.call_args.kwargs["ax"] is axes[2]
    assert variables["amda/c"].plot.call_args.kwargs["ax"] is axes[2]
    assert axes[0].get_shared_x_axes().joined(axes[0], axes[2])
    assert snippet.count("import speasy as spz") == 1


def test_panel_notebook_keeps_a_commented_slot_for_a_plot_without_notebook_version(panel):
    from SciQLop.components.plotting.ui.graph_context_snippets import panel_notebook_snippet
    assert "no notebook version" in panel_notebook_snippet(panel)


def test_plot_notebook_uses_the_same_path_with_one_axes(panel, monkeypatch):
    from SciQLop.components.plotting.panel_introspection import ordered_plots
    from SciQLop.components.plotting.ui.graph_context_snippets import plot_notebook_snippet
    fig, variables, calls = _run(plot_notebook_snippet(panel, ordered_plots(panel)[2]), monkeypatch)
    assert len(fig.axes) == 1 and calls == ["amda/b", "amda/c"]


def test_no_panel_notebook_when_no_plot_has_a_notebook_version(qtbot):
    from SciQLop.components.plotting.ui.time_sync_panel import TimeSyncPanel, plot_static_data
    from SciQLop.components.plotting.ui.graph_context_snippets import panel_notebook_snippet
    panel = TimeSyncPanel("static", show_search_overlay=False)
    qtbot.addWidget(panel)
    plot_static_data(panel, np.array([0.0, 1.0]), np.array([0.0, 1.0]))
    assert panel_notebook_snippet(panel) is None
