"""Undo of what the agent changed on the panels, and of nothing else."""
import asyncio

import numpy as np
import pytest

from .fixtures import *

X = np.arange(10, dtype=float)


@pytest.fixture
def product(main_window, qapp):
    """A product that needs no network."""
    from SciQLop.user_api.virtual_products import VirtualProductType, create_virtual_product

    def undo_probe(start: float, stop: float):
        t = np.linspace(start, stop, 20)
        return t, np.sin(t)

    create_virtual_product("undo//probe", undo_probe, VirtualProductType.Scalar, labels=["probe"])
    return "undo//probe"


@pytest.fixture
def panel(main_window, qtbot):
    from SciQLop.user_api.plot import create_plot_panel
    made = create_plot_panel()
    made.time_range = (1000.0, 2000.0)
    made.plot_data(X, X, name="mine")
    qtbot.waitUntil(lambda: len(made.plots) == 1, timeout=2000)
    yield made
    if made.name in main_window.plot_panels():
        made.close()


class _Answer:
    """The agent's tools for one answer, with what they changed."""

    def __init__(self, main_window):
        from SciQLop.components.agents.panel_changes import PanelChanges, recorded
        from SciQLop.components.agents.tools import build_sciqlop_tools
        self.changes = PanelChanges(main_window)
        self.tools = {t["name"]: t["handler"] for t in recorded(build_sciqlop_tools(main_window), lambda: self.changes)}

    def call(self, tool, /, **payload):
        result = self.tools[f"sciqlop_{tool}"](payload)
        return asyncio.run(result)


@pytest.fixture
def agent(main_window):
    return _Answer(main_window)


def _curves(panel):
    return [[g.objectName() for g in plot.plottables()] for plot in panel._impl.plots()]


def _range(panel):
    return panel.time_range.start(), panel.time_range.stop()


def test_reading_changes_nothing(agent, panel):
    agent.call("list_panels")
    agent.call("describe_panel", name=panel.name)
    assert agent.changes.summary() == ""


def test_the_time_range_goes_back(agent, panel):
    agent.call("set_time_range", name=panel.name, start=5000.0, stop=6000.0)
    agent.call("set_time_range", name=panel.name, start=7000.0, stop=8000.0)
    assert agent.changes.summary() == f"Changed {panel.name}"
    assert agent.changes.undo() == []
    assert _range(panel) == (1000.0, 2000.0)


def test_added_plots_and_curves_go_and_the_users_stay(agent, panel, product):
    agent.call("plot_product", name=panel.name, product=product)
    agent.call("plot_product", name=panel.name, product=product, plot_index=0)
    panel.plot_data(X, 2 * X, name="later")
    assert len(_curves(panel)) == 3 and len(_curves(panel)[0]) == 2
    assert agent.changes.undo() == []
    assert _curves(panel) == [["mine"], ["later"]]


def test_what_the_user_did_to_the_time_range_in_between_is_not_the_agents(agent, panel, product):
    agent.call("plot_product", name=panel.name, product=product)
    panel.time_range = (3000.0, 4000.0)
    agent.changes.undo()
    assert _range(panel) == (3000.0, 4000.0)


def test_a_removed_product_comes_back_at_its_place(agent, panel, product):
    panel.plot_product(product, plot_index=-1)
    panel.move_plot(1, 0)
    shown = _curves(panel)
    agent.call("remove_plot", name=panel.name, plot_index=0)
    assert _curves(panel) == [["mine"]]
    assert agent.changes.undo() == []
    assert _curves(panel) == shown


def test_a_removed_curve_comes_back_in_its_plot(agent, panel, product):
    panel.plot_product(product, plot_index=0)
    shown = _curves(panel)
    agent.call("remove_graph", name=panel.name, plot_index=0, graph_index=1)
    assert _curves(panel) == [["mine"]]
    assert agent.changes.undo() == []
    assert _curves(panel) == shown


def test_what_only_python_had_is_said_to_be_lost(agent, panel):
    agent.call("remove_plot", name=panel.name, plot_index=0)
    assert agent.changes.undo() == [f'"mine" of {panel.name} can\'t come back: its data came from Python']
    assert _curves(panel) == []


def test_moved_plots_go_back(agent, panel):
    for i in (2, 3):
        panel.plot_data(X, i * X, name=f"p{i}")
    agent.call("move_plot", name=panel.name, from_index=2, to_index=0)
    assert _curves(panel) == [["p3"], ["mine"], ["p2"]]
    agent.changes.undo()
    assert _curves(panel) == [["mine"], ["p2"], ["p3"]]


def test_added_then_removed_by_the_agent_leaves_nothing(agent, panel, product):
    agent.call("plot_product", name=panel.name, product=product)
    agent.call("remove_plot", name=panel.name, plot_index=1)
    assert agent.changes.undo() == []
    assert _curves(panel) == [["mine"]]


def test_a_log_axis_goes_back(agent, panel, main_window):
    from SciQLop.components.agents.panel_changes import recorded
    axis = panel._impl.plots()[0].y_axis()
    tool = {"name": "their_log", "gated": True, "handler": lambda _p: axis.set_log(True)}
    [wrapped] = recorded([tool], lambda: agent.changes)
    asyncio.run(wrapped["handler"]({}))
    assert axis.log() and agent.changes.summary() == f"Changed {panel.name}"
    agent.changes.undo()
    assert not axis.log()


def test_a_made_panel_closes_unless_the_user_added_to_it(agent, main_window, product, qtbot):
    before = set(main_window.plot_panels())
    for _ in range(2):
        agent.call("build_panel", plots=[{"products": [product]}])
    made = sorted(set(main_window.plot_panels()) - before)
    assert agent.changes.summary() == f"Made {made[0]} and {made[1]}"
    from SciQLop.user_api.plot import plot_panel
    plot_panel(made[1]).plot_data(X, X, name="mine")
    assert agent.changes.undo() == [f"{made[1]} stays open: it has plots you added"]
    assert set(main_window.plot_panels()) - before == {made[1]}
    assert _curves(plot_panel(made[1])) == [["mine"]]
    plot_panel(made[1]).close()


def test_a_panel_the_user_closed_is_left_closed(agent, main_window, panel):
    agent.call("set_time_range", name=panel.name, start=5000.0, stop=6000.0)
    name = panel.name
    panel.close()
    assert agent.changes.undo() == [f"{name} is closed"]


def test_a_call_that_fails_still_tells_what_it_changed(agent, panel):
    from SciQLop.components.agents.panel_changes import recorded

    async def half(_payload):
        panel.time_range = (5000.0, 6000.0)
        raise RuntimeError("then it broke")

    [wrapped] = recorded([{"name": "theirs", "gated": True, "handler": half}], lambda: agent.changes)
    with pytest.raises(RuntimeError):
        asyncio.run(wrapped["handler"]({}))
    assert agent.changes.summary() == f"Changed {panel.name}"


# ------------------------------------------------------- under the answer

from .test_agent_parallel_sessions import _run, _send, _shown, dock, loop  # noqa: E402,F401


def _open_gate(chat, loop):
    gate = _shown(chat).backend.gate
    gate.set()
    _run(loop)
    gate.clear()


@pytest.fixture
def chat(dock, main_window):
    dock._main_window = main_window
    return dock


def _call_tool(chat, loop, tool, **payload):
    handler = next(t["handler"] for t in _shown(chat).backend.ctx.tools if t["name"] == f"sciqlop_{tool}")
    loop.run_until_complete(handler(payload))


def _changes(chat):
    import json
    chat._transcript.flush_now()
    return [m["changes"] for m in json.loads(chat._transcript._model_json())["messages"] if m["role"] == "assistant"]


def _ask_to_move(chat, loop, panel, start):
    _send(chat, loop, "move it")
    _call_tool(chat, loop, "set_time_range", name=panel.name, start=start, stop=start + 100.0)
    during = _changes(chat)
    _open_gate(chat, loop)
    return during


def test_an_answer_says_what_it_changed_and_takes_it_back(chat, loop, panel):
    during = _ask_to_move(chat, loop, panel, 5000.0)
    assert during == [None], "not while the agent still works"
    assert _changes(chat) == [{"text": f"Changed {panel.name}", "undo": "possible"}]
    chat._transcript.backend.undo(1)
    assert _range(panel) == (1000.0, 2000.0)
    assert _changes(chat) == [{"text": f"Changed {panel.name}", "undo": "done"}]
    chat._transcript.backend.undo(1)
    assert _range(panel) == (1000.0, 2000.0)


def test_only_the_last_change_can_be_undone_then_the_one_before(chat, loop, panel):
    _ask_to_move(chat, loop, panel, 5000.0)
    _ask_to_move(chat, loop, panel, 7000.0)
    assert [c["undo"] for c in _changes(chat)] == ["", "possible"]
    chat._transcript.backend.undo(1)
    assert _range(panel) == (7000.0, 7100.0)
    chat._transcript.backend.undo(3)
    assert _range(panel) == (5000.0, 5100.0)
    assert [c["undo"] for c in _changes(chat)] == ["possible", "done"]


def test_what_cannot_come_back_is_said(chat, loop, panel):
    _send(chat, loop, "remove it")
    _call_tool(chat, loop, "remove_plot", name=panel.name, plot_index=0)
    _open_gate(chat, loop)
    chat._transcript.backend.undo(1)
    assert chat._status_label.text() == (
        f'Undone, except this: "mine" of {panel.name} can\'t come back: its data came from Python.')


def test_trying_again_keeps_what_the_failed_answer_changed(chat, loop, panel):
    backend = _shown(chat).backend

    async def fails(_prompt, image_paths=None):
        await backend.gate.wait()
        raise RuntimeError("no network")
        yield

    backend.ask = fails
    _ask_to_move(chat, loop, panel, 5000.0)
    del backend.ask
    assert [c["undo"] for c in _changes(chat)] == ["possible"]
    chat._on_try_again()
    _run(loop)
    _open_gate(chat, loop)
    assert _changes(chat) == [{"text": f"Changed {panel.name}", "undo": "possible"}]
