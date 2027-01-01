"""Graphic primitives must work on plots obtained through ANY public path.

Fuzzing report 2026-06-12 issue #1: plots enumerated via ``panel.plots`` hold a
``SciQLopPlotInterfacePtr`` (Shiboken smart-pointer wrapper) as ``_impl``, and
the C++ item constructors only accept the dereferenced object — so every
primitive (Text, Ellipse, CurvedLine, Pixmap, HorizontalLine, add_hline)
failed with a NameError on those plots, while plots returned directly by
``plot_data`` (concrete impl) worked. Wrappers now dereference the Ptr at
construction so both paths behave identically.
"""
from .fixtures import *  # noqa: F401,F403 — qapp/main_window/plot_panel fixtures
import numpy as np
import pytest
from SciQLop.user_api.plot import VerticalLine, StraightLine, RectangularSpan, HorizontalSpan


@pytest.fixture
def direct_plot(plot_panel):
    from SciQLop.user_api.plot import PlotType

    x = np.linspace(0.0, 100.0, 50)
    plot, _graph = plot_panel.plot_data(x, np.sin(x), plot_type=PlotType.TimeSeries)
    return plot


@pytest.fixture
def enumerated_plot(plot_panel, direct_plot):
    return plot_panel.plots[0]


@pytest.fixture(params=["direct", "enumerated"])
def any_plot(request, direct_plot, enumerated_plot):
    return direct_plot if request.param == "direct" else enumerated_plot


def _png_bytes() -> bytes:
    from PySide6.QtCore import QBuffer
    from PySide6.QtGui import QImage

    image = QImage(4, 4, QImage.Format.Format_RGB32)
    image.fill(0xFF0000)
    buffer = QBuffer()
    buffer.open(QBuffer.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    return bytes(buffer.data())


def test_enumerated_plot_impl_is_concrete(enumerated_plot):
    from SciQLopPlots import SciQLopPlot

    assert isinstance(enumerated_plot._impl, SciQLopPlot)


def test_text(any_plot):
    from SciQLop.user_api.plot import Text

    item = Text(any_plot, "hello", 0.5, 0.5)
    assert item.text == "hello"


def test_ellipse(any_plot):
    from SciQLop.user_api.plot import Ellipse

    item = Ellipse(any_plot, 1.0, 1.0, 2.0, 2.0)
    assert item.position == (2.0, 2.0)  # position == bounding-box center


@pytest.mark.parametrize("tool_tip", ["", "a dip"])
def test_an_ellipse_in_data_coordinates_is_drawn(direct_plot, plot_panel, tmp_path, tool_tip):
    from PySide6.QtGui import QColor, QImage
    from SciQLop.user_api import TimeRange
    from SciQLop.user_api.plot import Ellipse

    plot_panel.time_range = TimeRange(0.0, 100.0)
    direct_plot.set_y_range(-1.0, 1.0)
    item = Ellipse(direct_plot, 20.0, -0.5, 40.0, 1.0, fill_color="#ff00ff", tool_tip=tool_tip)
    assert item._impl.tool_tip() == tool_tip
    plot_panel.save(str(tmp_path / "ellipse.png"), width=600, height=400)

    image = QImage(str(tmp_path / "ellipse.png"))
    colors = {image.pixelColor(x, y).name() for x in range(0, 600, 5) for y in range(0, 400, 5)}
    assert QColor("#ff00ff").name() in colors


def test_curved_line(any_plot):
    from SciQLop.user_api.plot import CurvedLine

    item = CurvedLine(any_plot, (0.0, 0.0), (10.0, 10.0))
    assert item.start == (0.0, 0.0)


def test_pixmap(any_plot):
    from SciQLop.user_api.plot import Pixmap

    item = Pixmap(any_plot, 0.0, 0.0, 4.0, 4.0, _png_bytes())
    assert item.position is not None


@pytest.mark.parametrize("name, arguments", [
    ("Text", dict(text="HELLO", x=60, y=60, color="#ff0000", font_size=40)),
    ("CurvedLine", dict(start=(60, 60), stop=(160, 160), color="#ff0000", line_width=9)),
    ("Ellipse", dict(x=60, y=60, width=90, height=90, fill_color="#ff0000")),
    ("Pixmap", dict(x=60, y=60, width=90, height=90, image=_png_bytes()))])
def test_a_drawing_appears_without_waiting_for_the_next_redraw(main_window, direct_plot, qtbot, name, arguments):
    from SciQLop.user_api import plot as api
    from SciQLop.user_api.plot.enums import CoordinateSystem

    def red():
        image = direct_plot._get_impl_or_raise().grab().toImage()
        return sum(image.pixelColor(x, y).name() == "#ff0000" for x in range(40, 220, 2) for y in range(40, 220, 2))

    main_window.resize(900, 600)
    main_window.show()
    qtbot.wait(500)
    assert red() == 0
    item = getattr(api, name)(direct_plot, coordinate_system=CoordinateSystem.Pixel, **arguments)  # noqa: F841
    qtbot.waitUntil(lambda: red() > 20, timeout=3000)


def test_horizontal_line(any_plot):
    from SciQLop.user_api.plot import HorizontalLine

    item = HorizontalLine(any_plot, 0.5)
    assert item.value == 0.5


def test_add_hline(any_plot):
    from SciQLop.user_api.plot._graphic_primitives import HorizontalLine

    assert isinstance(any_plot.add_hline(1.0), HorizontalLine)


def test_vertical_line_can_be_added_and_removed(any_plot):
    line = VerticalLine(any_plot, 5.0)
    assert line is not None
    line.remove()


def test_straight_line_can_be_added_and_removed(any_plot):
    line = StraightLine(any_plot, 0.0, 0.0, 9.0, 9.0)
    assert line is not None
    line.remove()


def test_rectangular_span_can_be_added_and_removed(any_plot):
    span = RectangularSpan(any_plot, 2.0, 2.0, 7.0, 7.0)
    assert span is not None
    span.remove()


def test_horizontal_span_can_be_added_and_removed(any_plot):
    span = HorizontalSpan(any_plot, 2.0, 7.0)
    assert span is not None
    span.remove()


@pytest.mark.parametrize("make", [
    lambda p, c: RectangularSpan(p, 2.0, 2.0, 7.0, 7.0, color=c),
    lambda p, c: HorizontalSpan(p, 2.0, 7.0, color=c),
], ids=["rectangular", "horizontal"])
def test_spans_accept_css_rgba(direct_plot, make):
    span = make(direct_plot, "rgba(200, 50, 50, 0.4)")
    assert (span.color.red(), span.color.green(), span.color.blue(), span.color.alpha()) == (200, 50, 50, 102)
    assert span.borders_color.red() == 200


def test_primitive_colour_setter_accepts_css_rgb(direct_plot):
    line = VerticalLine(direct_plot, 5.0)
    line.color = "rgb(10, 20, 30)"
    assert line.color.name() == "#0a141e"


def test_unparseable_primitive_colour_is_refused(direct_plot):
    line = VerticalLine(direct_plot, 5.0)
    with pytest.raises(ValueError, match="colour"):
        line.color = "not-a-colour"


def test_horizontal_line_has_visible_and_palette_default(direct_plot):
    from SciQLop.user_api.plot import HorizontalLine

    hline = HorizontalLine(direct_plot, 0.5)
    vline = VerticalLine(direct_plot, 5.0)
    assert hline.color == vline.color
    hline.visible = False
    assert hline.visible is False
