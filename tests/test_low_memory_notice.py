"""When memory runs low, the window says so once, without blocking anything."""
from PySide6.QtWidgets import QMessageBox

from .fixtures import *  # noqa: F401,F403

from SciQLop.core import memory_watch
from SciQLop.core.memory_watch import MemoryState, MemoryWatch

GB = 1024 ** 3


def _notices(window):
    # By its text: macOS ignores the title of a message box.
    return [box for box in window.findChildren(QMessageBox)
            if "If memory runs out" in box.text() and box.isVisible()]


def test_the_window_tells_once_when_memory_runs_low(main_window, qtbot, monkeypatch):
    monkeypatch.setattr(memory_watch, "WATCH", MemoryWatch(namespace=lambda: {"spectra": [0] * 10}))
    monkeypatch.setattr(memory_watch, "memory_state",
                        lambda: MemoryState(process=9 * GB, available=GB // 2, total=16 * GB))
    try:
        main_window._update_mem_usage()
        main_window._update_mem_usage()
        notices = _notices(main_window)
        assert len(notices) == 1
        assert not notices[0].isModal()
        assert "spectra" in notices[0].text()
    finally:
        for box in _notices(main_window):
            box.close()
            box.deleteLater()
