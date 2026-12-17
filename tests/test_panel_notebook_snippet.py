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
    """Execute ``snippet`` with speasy.get_data mocked; returns (plot axes, {speasy_id: variable mock}, calls)."""
    import matplotlib.pyplot as plt
    import speasy
    variables = {}

    def get_data(speasy_id, start, stop, **kwargs):
        return variables.setdefault(speasy_id, MagicMock(name=speasy_id))

    monkeypatch.setattr(speasy, "get_data", MagicMock(side_effect=get_data))
    monkeypatch.setattr(plt, "show", lambda *a, **k: None)
    namespace = {}
    exec(snippet, namespace)
    plt.close(namespace["fig"])
    return list(namespace["axes"][:, 0]), variables, [c.args[0] for c in speasy.get_data.call_args_list]


def test_panel_notebook_has_one_shared_x_subplot_per_plot(panel, monkeypatch):
    from SciQLop.components.plotting.ui.graph_context_snippets import panel_notebook_snippet
    snippet = panel_notebook_snippet(panel)
    axes, variables, calls = _run(snippet, monkeypatch)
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
    axes, variables, calls = _run(plot_notebook_snippet(panel, ordered_plots(panel)[2]), monkeypatch)
    assert len(axes) == 1 and calls == ["amda/b", "amda/c"]


def test_no_panel_notebook_when_no_plot_has_a_notebook_version(qtbot):
    from SciQLop.components.plotting.ui.time_sync_panel import TimeSyncPanel, plot_static_data
    from SciQLop.components.plotting.ui.graph_context_snippets import panel_notebook_snippet
    panel = TimeSyncPanel("static", show_search_overlay=False)
    qtbot.addWidget(panel)
    plot_static_data(panel, np.array([0.0, 1.0]), np.array([0.0, 1.0]))
    assert panel_notebook_snippet(panel) is None


def _variables():
    from speasy.products.variable import SpeasyVariable, VariableTimeAxis, VariableAxis, DataContainer
    t = np.arange("2020-01-01T00:10", "2020-01-01T00:50", np.timedelta64(1, "m"), dtype="datetime64[ns]")
    spectrogram = SpeasyVariable(
        axes=[VariableTimeAxis(values=t), VariableAxis(values=np.logspace(1, 4, 8), name="energy", meta={"UNITS": "eV"})],
        values=DataContainer(np.random.rand(len(t), 8) * 1e3, meta={"DISPLAY_TYPE": "spectrogram", "UNITS": "flux"},
                             name="omni"), columns=[])
    line = SpeasyVariable(axes=[VariableTimeAxis(values=t)],
                          values=DataContainer(np.random.rand(len(t), 2), meta={"UNITS": "km/s"}, name="v"),
                          columns=["vx", "vy"])
    return {"amda/a": spectrogram, "amda/b": line, "amda/c": line}


def test_panel_notebook_aligns_spectrograms_and_lines_over_the_panel_range(panel, monkeypatch):
    import matplotlib.dates as mdates
    import speasy
    from SciQLop.components.plotting.ui import graph_context_snippets
    from SciQLop.components.plotting.ui.graph_context_snippets import panel_notebook_snippet, _iso_range
    from SciQLop.components.plotting.panel_template import PanelTemplate
    from datetime import datetime, timezone
    import matplotlib.pyplot as plt

    class _FrozenClock(datetime):
        """A panel with no range ends at now: the snippet and this test must read the same now."""
        @classmethod
        def now(cls, tz=None):
            return datetime(2024, 1, 2, 3, 4, 5, tzinfo=timezone.utc)

    monkeypatch.setattr(graph_context_snippets, "datetime", _FrozenClock)
    variables = _variables()
    monkeypatch.setattr(speasy, "get_data", lambda speasy_id, start, stop, **kw: variables[speasy_id])
    monkeypatch.setattr(plt, "show", lambda *a, **k: None)
    namespace = {}
    exec(panel_notebook_snippet(panel), namespace)
    fig = namespace["fig"]
    fig.canvas.draw()
    plots = [ax for ax in namespace["axes"][:, 0] if ax.has_data()]
    edges = {(round(ax.get_position().x0, 4), round(ax.get_position().x1, 4)) for ax in plots}
    start, stop = (datetime.fromisoformat(s) for s in _iso_range(PanelTemplate.from_panel(panel)))
    xlims = {tuple(mdates.num2date(x) for x in ax.get_xlim()) for ax in plots}
    plt.close(fig)
    assert len(plots) == 2
    assert len(edges) == 1
    assert xlims == {(start, stop)}


@pytest.fixture
def event_provider():
    """Unregistered after the test: a leftover "DummyProvider" shadows other tests' lookups by name."""
    from SciQLop.components.catalogs import CatalogRegistry
    from SciQLop.components.catalogs.backend.dummy_provider import DummyProvider
    provider = DummyProvider(num_catalogs=0)
    yield provider
    CatalogRegistry.instance()._forget_for_tests(provider)


def _with_events_shown(panel, provider, show_spans=True):
    """A catalogue with an event inside the panel's range, an instant inside it and an event outside it."""
    from datetime import datetime, timezone
    from SciQLop.components.catalogs.backend.provider import CatalogEvent
    from SciQLop.core import TimeRange
    at = lambda h: datetime(2020, 1, 1, h, tzinfo=timezone.utc)  # noqa: E731
    panel.time_range = TimeRange(at(0).timestamp(), at(12).timestamp())
    catalog = provider.import_events("Shocks", [CatalogEvent(uuid="in", start=at(2), stop=at(3)),
                                                CatalogEvent(uuid="instant", start=at(5), stop=at(5)),
                                                CatalogEvent(uuid="out", start=at(20), stop=at(21))])
    panel.catalog_manager.add_catalog(catalog, show_spans=show_spans)
    return panel.catalog_manager.overlay(catalog.uuid)


def _hour(x) -> int:
    """matplotlib keeps a position as the datetime it was given, or as a date number."""
    import matplotlib.dates as mdates
    return x.hour if hasattr(x, "hour") else mdates.num2date(x).hour


def test_the_notebook_draws_the_event_zones_the_panel_shows_on_every_plot(panel, event_provider, monkeypatch):
    from matplotlib.colors import to_rgba
    from SciQLop.components.plotting.ui.graph_context_snippets import panel_notebook_snippet
    overlay = _with_events_shown(panel, event_provider)
    axes, _, _ = _run(panel_notebook_snippet(panel), monkeypatch)
    colour = overlay.color
    expected = to_rgba(colour.name(), colour.alphaF())
    for ax in axes:
        [zone] = ax.patches
        assert _hour(zone.get_x()) == 2 and zone.get_facecolor() == pytest.approx(expected)
        [instant] = [line for line in ax.lines if _hour(line.get_xdata()[0]) == 5]
        assert to_rgba(instant.get_color()) == pytest.approx(expected[:3] + (1.0,))


def test_hidden_event_zones_stay_out_of_the_notebook(panel, event_provider):
    from SciQLop.components.plotting.ui.graph_context_snippets import panel_notebook_snippet
    _with_events_shown(panel, event_provider, show_spans=False)
    assert "event_zones" not in panel_notebook_snippet(panel)


def test_a_panel_without_catalogue_has_no_event_zones(panel):
    from SciQLop.components.plotting.ui.graph_context_snippets import panel_notebook_snippet
    assert "event_zones" not in panel_notebook_snippet(panel)
