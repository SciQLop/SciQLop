from .fixtures import *
import pytest
import numpy as np


VP_DEBUG_SCALAR = """
def debug_sine(start: float, stop: float) -> Scalar:
    import numpy as np
    x = np.linspace(start, stop, 100)
    return x, np.sin(x)
"""

VP_DEBUG_ERROR = """
def debug_broken(start: float, stop: float) -> Scalar:
    raise ValueError("intentional error")
"""


def test_debug_mode_opens_panel(qtbot, qapp, main_window):
    from SciQLop.user_api.virtual_products.magic import vp_magic, _registry

    vp_magic("--debug --start 0 --stop 10", VP_DEBUG_SCALAR)
    qtbot.waitUntil(lambda: getattr(_registry.get("debug_sine"), "panel", None) is not None,
                     timeout=1000)

    entry = _registry.get("debug_sine")
    assert entry is not None


def test_debug_mode_reuses_panel(qtbot, qapp, main_window):
    from SciQLop.user_api.virtual_products.magic import vp_magic, _registry

    vp_magic("--debug --start 0 --stop 10", VP_DEBUG_SCALAR)
    panel1 = _registry.get("debug_sine").panel

    vp_magic("--debug --start 0 --stop 10", VP_DEBUG_SCALAR)
    panel2 = _registry.get("debug_sine").panel

    assert panel1 is panel2


def test_debug_mode_shows_error_overlay(qtbot, qapp, main_window):
    from SciQLop.user_api.virtual_products.magic import vp_magic, _registry

    vp_magic("--debug --start 0 --stop 10", VP_DEBUG_ERROR)
    qtbot.waitUntil(lambda: getattr(_registry.get("debug_broken"), "panel", None) is not None,
                     timeout=1000)

    entry = _registry.get("debug_broken")
    assert entry is not None
    # The overlay should be visible with the error
    overlay = getattr(entry.panel, '_vp_overlay', None)
    assert overlay is not None
    assert overlay.isVisible()
    assert "ValueError" in overlay.text()


VP_ONE_POINT_PER_SECOND = """
def debug_counts(start: float, stop: float) -> Scalar:
    import numpy as np
    x = np.linspace(start, stop, int(stop - start) + 1)
    return x, np.sin(x)
"""


def test_the_debug_messages_are_about_the_debug_plot_only(qtbot, qapp, main_window):
    """The same product plotted in an ordinary panel wrote its own fetches in the debug plot."""
    from SciQLop.components.plotting.ui.time_sync_panel import plot_product
    from SciQLop.core import TimeRange
    from SciQLop.user_api.virtual_products.magic import vp_magic, _registry

    vp_magic("--debug --start 0 --stop 10", VP_ONE_POINT_PER_SECOND)
    debug = _registry.get("debug_counts").panel
    qtbot.wait(500)  # its own first fetches
    said, fetched = debug._vp_overlay.text(), []
    assert "points" in said

    panel = main_window.new_plot_panel()
    _, graph = plot_product(panel, ["debug_counts"])
    graph.data_changed.connect(lambda *_: fetched.append(True))
    panel.time_range = TimeRange(1000, 1700)
    qtbot.waitUntil(lambda: bool(fetched), timeout=5000)
    qtbot.wait(300)
    assert debug._vp_overlay.text() == said

    debug.time_range = TimeRange(5000, 5400)
    qtbot.waitUntil(lambda: debug._vp_overlay.text() != said, timeout=5000)
