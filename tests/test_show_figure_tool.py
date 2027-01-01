import asyncio
import base64
from concurrent.futures import Future
from types import SimpleNamespace
from unittest.mock import MagicMock


def test_current_figure_png_none_when_no_figure(qtbot, monkeypatch):
    import matplotlib.pyplot as plt
    from SciQLop.components.agents.tools import figure
    from SciQLop.components.agents.tools.figure import current_figure_png
    plt.close("all")
    monkeypatch.setattr(figure, "_last_drawn", None)
    assert current_figure_png() is None


def test_current_figure_png_returns_bytes_when_present(qtbot):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from SciQLop.components.agents.tools.figure import current_figure_png
    plt.close("all")
    plt.figure(); plt.plot([0, 1, 2], [3, 1, 2])
    png = current_figure_png()
    plt.close("all")
    assert isinstance(png, (bytes, bytearray)) and png[:8] == b"\x89PNG\r\n\x1a\n"


def test_show_figure_tool_registered_ungated(qtbot):
    import SciQLop.components.agents.tools._builder as builder
    t = next(x for x in builder.build_sciqlop_tools(MagicMock()) if x["name"] == "sciqlop_show_figure")
    assert t.get("gated", False) is False


def test_show_figure_handler_reports_when_no_figure(qtbot, monkeypatch):
    import matplotlib.pyplot as plt
    plt.close("all")
    import SciQLop.components.agents.tools._builder as builder
    from SciQLop.components.agents.tools import figure
    monkeypatch.setattr(figure, "_last_drawn", None)
    t = next(x for x in builder.build_sciqlop_tools(MagicMock()) if x["name"] == "sciqlop_show_figure")
    out = asyncio.run(t["handler"]({}))
    assert "no active matplotlib figure" in out["content"][0]["text"].lower()


def test_the_figure_of_the_agent_s_last_cell_is_found(qtbot, monkeypatch):
    """The kernel closes the figures at the end of each cell: the tool always came too late.
    That the kernel hands the picture over is checked with a real one in _kernel_subproc_checks.py."""
    import matplotlib.pyplot as plt
    from SciQLop.components.agents.tools import _builder as builder, figure
    from .cell_results import cell_result, display
    plt.close("all")
    monkeypatch.setattr(figure, "_last_drawn", None)
    answer = Future()
    answer.set_result(cell_result(display(image_png=base64.b64encode(b"the picture").decode())))
    monkeypatch.setattr(builder, "_kernel_manager", lambda: SimpleNamespace(run_cell=lambda _code: answer))
    tools = {t["name"]: t["handler"] for t in builder.build_sciqlop_tools(MagicMock())}
    ran = asyncio.run(tools["sciqlop_exec_python"]({"code": "plt.plot([1, 3, 2])"}))
    assert "sciqlop_show_figure" in ran["content"][0]["text"]
    shown = asyncio.run(tools["sciqlop_show_figure"]({}))["content"][0]
    assert base64.b64decode(shown["data"]) == b"the picture"
