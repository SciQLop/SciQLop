"""Gesture guides: every guide plays in Qt's SVG renderer with the theme's colours, is reachable from
Help, the palette and a "?" button, and a plugin can add its own."""
from .fixtures import *
import html
import re
from pathlib import Path

import pytest
from PySide6.QtCore import QByteArray
from PySide6.QtSvg import QSvgRenderer

from SciQLop.components.guides.qt_svg import for_qt, palette_tokens
from SciQLop.components.guides.registry import CORE_GUIDES, GUIDES, Guide, get_guide, guide_for, register_guide


@pytest.fixture
def guides(qapp):
    from SciQLop.components.extension_points import prepare_extension_points
    prepare_extension_points()
    return GUIDES


@pytest.mark.parametrize("guide", CORE_GUIDES, ids=lambda g: g.id)
def test_a_core_guide_animates_in_qt(qapp, guide):
    """Qt drops an animation silently for a CSS variable or an @media block: this is the only alarm."""
    svg = for_qt(guide.path.read_text(encoding="utf-8"), palette_tokens(qapp.palette()))
    assert "var(" not in svg and "@media" not in svg
    renderer = QSvgRenderer(QByteArray(svg.encode()))
    assert renderer.isValid() and renderer.animated()
    assert 8000 <= renderer.animationDuration() <= 20000


def _sciqlop_code() -> str:
    import SciQLop
    root = Path(SciQLop.__file__).parent
    guides = root / "components" / "guides"
    return "\n".join(p.read_text(encoding="utf-8") for p in root.rglob("*.py") if guides not in p.parents)


def _labels_gone(svg: str, code: str) -> list[str]:
    """The interface words a guide draws (kit.ui) that no string in SciQLop's code starts with."""
    from SciQLop.components.guides.authoring.kit import ui_labels
    return [label for label in ui_labels(svg) if not re.search("[\"']" + re.escape(label), code)]


@pytest.fixture(scope="module")
def sciqlop_code():
    return _sciqlop_code()


DRAWS_NO_INTERFACE_WORDS = {"sciqlop.plot-keys-and-wheel"}  # only a plot, keys and the mouse


@pytest.mark.parametrize("guide", CORE_GUIDES, ids=lambda g: g.id)
def test_a_guide_draws_only_words_the_interface_still_has(guide, sciqlop_code):
    """A renamed menu entry or pane must not leave a guide showing the old name."""
    from SciQLop.components.guides.authoring.kit import ui_labels
    svg = guide.path.read_text(encoding="utf-8")
    if guide.id not in DRAWS_NO_INTERFACE_WORDS:
        assert ui_labels(svg), "mark the interface words with kit.ui so they are checked"
    assert _labels_gone(svg, sciqlop_code) == []


def test_the_label_check_sees_a_word_the_interface_lost(sciqlop_code):
    from SciQLop.components.guides.authoring.kit import ui
    svg = f"<text>{ui('Add to:')}</text><text>{ui('Frobnicate the catalog…')}</text>"
    assert _labels_gone(svg, sciqlop_code) == ["Frobnicate the catalog…"]


def test_the_guide_takes_the_theme_colours(qapp):
    tokens = palette_tokens(qapp.palette())
    svg = for_qt(CORE_GUIDES[0].path.read_text(encoding="utf-8"), tokens)
    assert f'fill="{tokens["--win"]}"' in svg and f'fill="{tokens["--accent"]}"' in svg


def test_translucent_colours_are_split_for_qt():
    svg = for_qt('<rect fill="var(--soft)" stroke="var(--line)"/>', {"--soft": "#3584e42e", "--line": "#d5d5da"})
    assert svg == '<rect fill="#3584e4" fill-opacity="0.180" stroke="#d5d5da"/>'


def test_core_guides_are_registered_with_their_context(guides):
    assert [g.id for g in guides.list()][:len(CORE_GUIDES)] == [g.id for g in CORE_GUIDES]
    assert guide_for("catalog.mode.edit").id == "sciqlop.create-an-event"
    assert guide_for("no.such.context") is None


def test_every_guide_is_a_palette_command(guides):
    from SciQLop.components.command_palette.backend.registry import COMMANDS
    command = COMMANDS.get("guides.sciqlop.create-an-event")
    assert command.name == "Guide: Create an event" and "event" in command.keywords


def test_a_plugin_guide_comes_and_goes_with_its_palette_command(guides, tmp_path):
    from SciQLop.components.command_palette.backend.registry import COMMANDS
    from SciQLop.core.extensions import owned_by
    path = tmp_path / "fit.svg"
    path.write_text(CORE_GUIDES[0].path.read_text(encoding="utf-8"), encoding="utf-8")
    with owned_by("guide_demo"):
        register_guide(Guide("guide_demo.fit", "Fit a distribution", "Drag a box, press F.", path, ("fit",), ("guide_demo.fit_tool",)))
    try:
        assert guide_for("guide_demo.fit_tool").title == "Fit a distribution"
        assert "guides.guide_demo.fit" in COMMANDS
    finally:
        GUIDES.remove_owner("guide_demo")
    assert get_guide("guide_demo.fit") is None and "guides.guide_demo.fit" not in COMMANDS


def test_the_guides_window_plays_the_picked_guide(guides, qtbot):
    from SciQLop.components.guides.ui import GuidesWindow
    window = GuidesWindow()
    qtbot.addWidget(window)
    assert window.list.count() == len(guides.list())
    window.show_guide("sciqlop.jump-to-an-event")
    assert window.title.text() == "Go from event to event"
    assert window.player.renderer().animated()


def test_the_guides_window_shows_the_titles_in_full(guides, qtbot):
    from SciQLop.components.guides.ui import GuidesWindow
    window = GuidesWindow()
    qtbot.addWidget(window)
    window.show()
    assert window.list.horizontalScrollBar().maximum() == 0


def test_help_guides_opens_the_window(main_window, guides):
    action = next(a for a in main_window.helpMenu.actions() if a.text() == "Guides")
    action.trigger()
    assert main_window._guides_window.isVisible()
    main_window._guides_window.close()


def test_a_guide_button_follows_its_context(guides, qtbot):
    from SciQLop.components.guides.ui import GuideButton
    button = GuideButton("catalog.mode.jump")
    qtbot.addWidget(button)
    assert not button.isHidden() and "Go from event to event" in button.toolTip()
    button.set_context("no.such.context")
    assert button.isHidden()


def test_the_catalog_mode_box_offers_the_guide_of_its_mode(guides, qtbot):
    from SciQLop.components.plotting.ui.catalog_chrome import CatalogChrome
    chrome = CatalogChrome()
    qtbot.addWidget(chrome)
    assert chrome._guide_button.context == "catalog.mode.view"
    chrome.mode = "edit"
    assert chrome._guide_button.context == "catalog.mode.edit"


def test_the_first_start_question_offers_the_guides(main_window, guides):
    from PySide6.QtWidgets import QPushButton
    main_window._onboarding_controller = None
    offer = main_window._offer_getting_started_tour()
    buttons = {b.text(): b for b in offer.findChildren(QPushButton)}
    assert set(buttons) == {"Take the tour", "Watch the guides", "Not now"}
    buttons["Watch the guides"].click()
    assert main_window._guides_window.isVisible()
    assert main_window._onboarding_controller is None
    main_window._guides_window.close()


def test_the_welcome_page_has_a_guides_card(main_window, qapp, guides):
    qapp.quickstart_shortcut("Watch the guides")["callback"]()
    assert main_window._guides_window.isVisible()
    main_window._guides_window.close()


def test_the_guides_have_their_own_icon(main_window, qapp, guides):
    from PySide6.QtCore import QSize
    icon = qapp.quickstart_shortcut("Watch the guides")["icon"]
    image = icon.pixmap(QSize(32, 32)).toImage()
    assert not image.isNull()
    assert any(image.pixelColor(x, 16).alpha() > 0 for x in range(32)), "the icon draws nothing"


def test_the_guides_and_the_tour_plot_the_same_product():
    """Paths as they are in the tree: a guide showed names the tree does not have."""
    from SciQLop.components.guides.authoring.kit import PRODUCT_TREE, PRODUCTS
    from SciQLop.components.onboarding.backend.targets import FIRST_PRODUCT_PATH
    assert [*PRODUCT_TREE] == FIRST_PRODUCT_PATH[:-1] and FIRST_PRODUCT_PATH[-1] in PRODUCTS
    for guide in ("plot-a-product", "drop-on-a-panel"):
        svg = get_guide_file(guide)
        assert all(f">{name}</text>" in svg for name in FIRST_PRODUCT_PATH), guide
    assert "/".join(FIRST_PRODUCT_PATH[1:]) in get_guide_file("search-and-plot")


def get_guide_file(name: str) -> str:
    return next(g for g in CORE_GUIDES if g.id == f"sciqlop.{name}").path.read_text(encoding="utf-8")


def test_an_empty_panel_answers_with_its_search_box(guides):
    assert guide_for("panel.empty").id == "sciqlop.search-and-plot"


def test_the_cell_a_guide_shows_can_be_run_and_draws_the_curve_shown():
    """The cell once drawn used numpy without importing it: copied from the guide, it plotted an error."""
    import numpy as np
    from SciQLop.components.guides.authoring.kit import VP_CELL, VP_CYCLES, VP_NAME
    from SciQLop.user_api.virtual_products.types import Scalar
    svg = get_guide_file("write-a-virtual-product")
    assert all(f">{html.escape(line.strip(), quote=False)}</text>" in svg for line in VP_CELL.splitlines() if line.strip())
    magic, code = VP_CELL.split("\n", 1)
    assert magic == "%%vp"
    namespace = {"Scalar": Scalar}
    exec(code, namespace)
    times, values = namespace[VP_NAME](0.0, 3 * 3600.0)
    assert int(np.sum(np.diff(np.signbit(values[1:])) != 0)) in (2 * VP_CYCLES - 1, 2 * VP_CYCLES)


@pytest.mark.parametrize("guide", CORE_GUIDES, ids=lambda g: g.id)
def test_a_pane_slides_over_the_panel_and_never_fills_a_blank(guide):
    """A closed pane leaves no empty column beside the panel: the panel starts at the icon strip."""
    svg = guide.path.read_text(encoding="utf-8")
    if 'class="pane a"' in svg:
        assert '<rect x="60" y="96" width="624"' in svg, "draw the panel with kit.panel_frame()"
