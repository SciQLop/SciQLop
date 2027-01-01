from tests.fixtures import *


def test_delegate_instantiates(qtbot, qapp):
    from SciQLop.components.command_palette.ui.delegate import PaletteItemDelegate
    delegate = PaletteItemDelegate()
    assert delegate is not None


def test_rows_fit_beside_the_scrollbar(qtbot, qapp, tmp_path):
    """Rows kept the width the list had before its scrollbar showed up: the category at
    their right end was cut."""
    from PySide6.QtWidgets import QWidget
    from SciQLop.components.command_palette.backend.history import LRUHistory
    from SciQLop.components.command_palette.backend.registry import CommandRegistry, PaletteCommand
    from SciQLop.components.command_palette.ui.palette_widget import CommandPalette

    parent = QWidget()
    qtbot.addWidget(parent)
    parent.resize(1000, 600)
    parent.show()
    registry = CommandRegistry()
    for i in range(40):
        registry.register(PaletteCommand(id=f"c{i}", name=f"Command {i}", description="", callback=lambda: None))
    palette = CommandPalette(parent, registry, LRUHistory(str(tmp_path / "history.json")))
    palette.toggle()

    view = palette._list
    qtbot.waitUntil(lambda: view.verticalScrollBar().isVisible())
    assert view.horizontalScrollBar().maximum() == 0
    assert view.visualRect(palette._model.index(0, 0)).width() <= view.viewport().width()
