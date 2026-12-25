"""The themed icon engine must render at the requested device size (crisp on
HiDPI when the source is scalable) and tint to contrast the palette, preserving
anti-aliased alpha — without ever shrinking raster sources."""
from PySide6.QtCore import QSize
from PySide6.QtGui import QIcon, QPixmap

from .fixtures import qapp_cls, sciqlop_resources  # noqa: F401 — fixtures

_NORMAL = QIcon.Mode.Normal
_OFF = QIcon.State.Off
# A scalable theme icon shipped by SciQLopPlots (qrc registered on import).
_SVG = ":/icons/theme/my_location.svg"


def _logical_size(pm) -> QSize:
    dpr = pm.devicePixelRatio()
    return QSize(round(pm.width() / dpr), round(pm.height() / dpr))


def test_theme_icons_render(qapp, sciqlop_resources):
    from SciQLop.components.theming import theme_icon, theme_adapted_icon, get_icon

    for make in (theme_icon, theme_adapted_icon, get_icon):
        assert not make("delete").pixmap(QSize(24, 24)).isNull()


def test_scalable_source_renders_crisp_on_hidpi(qapp, sciqlop_resources):
    from SciQLop.components.theming import register_icon
    from SciQLop.components.theming.icons import _ThemeIconEngine

    register_icon("t_svg_icon", QIcon(_SVG))
    pm = _ThemeIconEngine("t_svg_icon").scaledPixmap(QSize(24, 24), _NORMAL, _OFF, 2.0)

    assert pm.width() == 48 and pm.height() == 48      # full device resolution
    assert pm.devicePixelRatio() == 2.0
    assert _logical_size(pm) == QSize(24, 24)          # occupies 24 logical px


def test_qicon_routes_hidpi_request_through_engine(qapp, sciqlop_resources):
    """QIcon.pixmap(size, dpr) must reach our scaledPixmap override, else HiDPI
    requests silently fall back to a 1x raster."""
    from SciQLop.components.theming import register_icon
    from SciQLop.components.theming.icons import _ThemeIconEngine

    register_icon("t_svg_icon2", QIcon(_SVG))
    pm = QIcon(_ThemeIconEngine("t_svg_icon2")).pixmap(QSize(24, 24), 2.0)

    assert pm.width() == 48 and pm.devicePixelRatio() == 2.0


def test_raster_source_keeps_logical_size(qapp, sciqlop_resources):
    """A 24x24 PNG can't upscale, but the engine must never *shrink* it: the
    result still occupies the requested logical size."""
    from SciQLop.components.theming.icons import _ThemeIconEngine

    pm = _ThemeIconEngine("delete").scaledPixmap(QSize(24, 24), _NORMAL, _OFF, 2.0)
    assert _logical_size(pm) == QSize(24, 24)


def test_qss_bake_is_extension_agnostic_and_writes_2x(qapp, sciqlop_resources):
    """The QSS bake must derive the name from the file stem (so an SVG source
    bakes ``name.png``, not ``name.svg.png``) and emit @1x + @2x for HiDPI."""
    from SciQLop.components.theming import register_icon
    from SciQLop.components.theming.icons import (
        build_icon_set_for_palette, per_palette_icon_dir,
    )

    register_icon(":/icons/theme/zzz_probe.svg", QIcon(_SVG))
    build_icon_set_for_palette("zzz_probe_palette", "#ffffff")
    out = per_palette_icon_dir("zzz_probe_palette")

    assert (out / "zzz_probe.png").exists()
    assert (out / "zzz_probe@2x.png").exists()
    assert not (out / "zzz_probe.svg.png").exists()   # the old `.png`-split bug
    assert QPixmap(str(out / "zzz_probe.png")).size() == QSize(24, 24)
    assert QPixmap(str(out / "zzz_probe@2x.png")).size() == QSize(48, 48)


def test_tint_recolors_to_palette_contrast(qapp, sciqlop_resources):
    from SciQLop.components.theming.icons import (
        _ThemeIconEngine, opposite_color, _app_base_color,
    )

    expected = opposite_color(_app_base_color())
    pm = _ThemeIconEngine("delete").scaledPixmap(QSize(24, 24), _NORMAL, _OFF, 1.0)
    img = pm.toImage()
    opaque = [
        img.pixelColor(x, y)
        for y in range(img.height()) for x in range(img.width())
        if img.pixelColor(x, y).alpha() > 200
    ]
    assert opaque, "tinted icon has no opaque pixels"
    assert all(c.rgb() == expected.rgb() for c in opaque)


def _is_drawn_in(path, colour: str) -> bool:
    """Every opaque pixel is `colour`, give or take the rounding of the tint."""
    from PySide6.QtGui import QColor
    img, wanted = QPixmap(str(path)).toImage(), QColor(colour).getRgb()[:3]
    opaque = [img.pixelColor(x, y).getRgb()[:3] for y in range(img.height()) for x in range(img.width())
              if img.pixelColor(x, y).alpha() > 200]
    return bool(opaque) and all(max(abs(a - b) for a, b in zip(px, wanted)) <= 2 for px in opaque)


def test_checkbox_and_radio_indicators_are_also_baked_in_the_accent_and_muted_colours(qapp, sciqlop_resources):
    """A ticked box is drawn in the theme's accent colour and an empty one in its muted colour;
    a stylesheet cannot tint an image, so those are baked next to the plain ones."""
    from SciQLop.components.theming.icons import build_icon_set_for_palette, per_palette_icon_dir

    build_icon_set_for_palette("zzz_variants_palette", "#ffffff", {"accent": "#123456", "muted": "#abcdef"})
    out = per_palette_icon_dir("zzz_variants_palette")

    for name in ("check_box_checked", "check_box_unchecked", "radio_button_checked", "radio_button_unchecked"):
        assert _is_drawn_in(out / f"{name}_accent.png", "#123456")
        assert _is_drawn_in(out / f"{name}_muted.png", "#abcdef")
        assert (out / f"{name}_accent@2x.png").exists()
    assert not (out / "delete_accent.png").exists()


def test_a_left_arrow_is_baked_as_the_mirror_of_the_right_one(qapp, sciqlop_resources):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage
    from SciQLop.components.theming.icons import build_icon_set_for_palette, per_palette_icon_dir

    build_icon_set_for_palette("zzz_mirror_palette", "#ffffff")
    out = per_palette_icon_dir("zzz_mirror_palette")

    right, left = QImage(str(out / "arrow_right.png")), QImage(str(out / "arrow_left.png"))
    assert not left.isNull() and left == right.flipped(Qt.Orientation.Horizontal) and left != right
    assert (out / "arrow_left@2x.png").exists()


def test_spin_arrows_are_baked_without_their_empty_margins(qapp, sciqlop_resources):
    """A spin box arrow has half the height of its field: the 24 px icon, mostly margin, came out as a speck."""
    from PySide6.QtGui import QImage
    from SciQLop.components.theming.icons import build_icon_set_for_palette, per_palette_icon_dir

    build_icon_set_for_palette("zzz_tight_palette", "#ffffff")
    out = per_palette_icon_dir("zzz_tight_palette")

    for name in ("arrow_drop_up", "arrow_drop_down"):
        full, tight = QImage(str(out / f"{name}.png")), QImage(str(out / f"{name}_tight.png"))
        assert tight.width() < full.width() and tight.height() < full.height()
        edges = [tight.pixelColor(x, y).alpha() for x in range(tight.width()) for y in (0, tight.height() - 1)]
        assert any(edges), "the drawing touches the top and bottom edges"
        assert (out / f"{name}_tight@2x.png").exists()


def _strongest(pixmap):
    image = pixmap.toImage()
    pixels = [image.pixelColor(x, y) for x in range(image.width()) for y in range(image.height())]
    return max(pixels, key=lambda color: color.alpha())


def test_an_icon_can_take_the_colour_of_a_palette_role(qapp, sciqlop_resources):
    from PySide6.QtGui import QPalette
    from PySide6.QtWidgets import QApplication
    from SciQLop.components.theming import theme_icon

    role = QPalette.ColorRole.Highlight
    drawn = _strongest(QIcon(theme_icon("delete", role)).pixmap(QSize(24, 24)))
    wanted = QApplication.palette().color(role)
    assert all(abs(a - b) <= 2 for a, b in zip(drawn.getRgb()[:3], wanted.getRgb()[:3]))


def test_the_icon_of_a_disabled_button_is_faint(qapp, sciqlop_resources):
    from SciQLop.components.theming import theme_icon

    icon = theme_icon("delete")
    normal, disabled = (_strongest(icon.pixmap(QSize(24, 24), mode)).alpha()
                        for mode in (_NORMAL, QIcon.Mode.Disabled))
    assert 0 < disabled < 0.6 * normal
