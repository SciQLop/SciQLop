"""One size of text in the chat, the application's, on every system; and symbols that can be seen."""
import re

import pytest
from PySide6.QtGui import QFont, QFontInfo
from PySide6.QtWidgets import QApplication, QToolButton

from .fixtures import qapp_cls, sciqlop_resources  # noqa: F401 — fixtures
from .test_agent_parallel_sessions import dock, loop  # noqa: F401 — fixtures


@pytest.fixture
def small_buttons(qapp):
    """What macOS does: the text of a tool button is smaller than the rest."""
    small = QFont(QApplication.font())
    small.setPointSizeF(QFontInfo(small).pointSizeF() * 0.8)
    QApplication.setFont(small, "QToolButton")
    plain = QToolButton()
    plain.ensurePolished()
    assert plain.font().pointSizeF() == pytest.approx(small.pointSizeF())
    yield
    QApplication.setFont(QApplication.font(), "QToolButton")


def _pixels(font) -> int:
    return QFontInfo(font).pixelSize()


@pytest.fixture
def chat(small_buttons, dock, qtbot):
    dock.show()
    qtbot.waitExposed(dock)
    return dock


def _symbol_buttons(chat):
    header, composer = chat._header, chat._composer
    return [header.list_button, header.new_button, header.menu_button,
            composer.attach_button, composer.send_button, composer.stop_button]


def test_buttons_have_the_text_size_of_the_application(chat):
    from SciQLop.components.agents.chat.conversation import Message
    chat._queue_view.set_queue([Message("later")], on_hold=True)
    bars = [chat._header, chat._composer, chat._queue_view]
    sizes = {button.accessibleName() or button.text(): _pixels(button.font())
             for bar in bars for button in bar.findChildren(QToolButton) if button.text()}
    assert len(sizes) == 6
    assert set(sizes.values()) == {_pixels(QApplication.font())}, sizes


def test_symbols_are_drawn_at_least_as_high_as_a_line_of_text(chat):
    line = QApplication.fontMetrics().height()
    for button in _symbol_buttons(chat):
        assert not button.text() and button.iconSize().height() >= line, button.accessibleName()
        drawn = button.icon().pixmap(button.iconSize()).toImage()
        assert any(drawn.pixelColor(x, y).alpha() for x in range(drawn.width()) for y in range(drawn.height())), \
            button.accessibleName()


def test_the_conversation_has_the_text_size_of_the_application(dock):
    page = dock._transcript._render_template()
    assert re.findall(r"font-size:\s*([\d.]+)px", page) == [str(_pixels(QApplication.font()))]
