import asyncio
import threading
from concurrent.futures import Future
from typing import Callable, Optional
from weakref import WeakKeyDictionary

from jupyqt import EmbeddedJupyter
from jupyqt.cells import CellResult
from PySide6.QtCore import QObject
from PySide6.QtGui import QColor
from SciQLop.user_api.magics import register_all_magics
from SciQLop.components.jupyter.kernel.lab_cells import add_cell_script
from SciQLop.components.jupyter.kernel.namespace import follow_jupyter_namespace, kernel_poster
from SciQLop.core import products_loading
from SciQLop.user_api.threading import init_invoker, invoke_on_main_thread  # noqa: F401 — re-export

_LOOP_ANSWERS_WITHIN_S = 0.1


def _is_dark_palette() -> bool:
    from SciQLop.components.theming.palette import SCIQLOP_PALETTE
    window_color = SCIQLOP_PALETTE.get("Window", "#ffffff")
    c = QColor(window_color)
    return (0.299 * c.redF() + 0.587 * c.greenF() + 0.114 * c.blueF()) < 0.5


def _lab_theme() -> str:
    return "JupyterLab Dark" if _is_dark_palette() else "JupyterLab Light"


def _wait_for_products(_info) -> None:
    """Products fill in after start-up (see products_loading): a cell naming one runs after them.
    Cells run on the kernel thread, so the GUI keeps loading meanwhile."""
    products_loading.wait()


class KernelManager(QObject):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._jupyter = EmbeddedJupyter()
        self._theme: Optional[str] = None
        self._tasks_of: WeakKeyDictionary[Future, list] = WeakKeyDictionary()
        init_invoker(self._jupyter.invoker)
        register_all_magics(self._jupyter.shell, kernel_poster(self._jupyter.kernel_thread))
        follow_jupyter_namespace(self._jupyter)
        self._jupyter.shell.events.register("pre_run_cell", _wait_for_products)

    @property
    def shell(self):
        return self._jupyter.shell

    @property
    def notebook_hooks(self):
        return self._jupyter.notebook_hooks

    def start(self, port=0, cwd=None):
        self._follow_theme()
        self._jupyter.start(port=port, cwd=cwd)

    def push_variables(self, variables: dict):
        self._jupyter.push(variables)

    def run_cell(self, code: str, on_start: Optional[Callable[[], None]] = None) -> Future[CellResult]:
        """Schedule ``code`` on the kernel thread, where cells run: the GUI stays responsive while the cell
        blocks. Await it via ``asyncio.wrap_future``. ``on_start`` is called on the kernel thread once the
        cells before it are done."""
        tasks = []

        def started() -> None:
            tasks.append(asyncio.current_task())
            if on_start is not None:
                on_start()

        cell = self._jupyter.run_cell(code, started)
        self._tasks_of[cell] = tasks
        return cell

    def interrupt(self, cell: Optional[Future] = None) -> None:
        """Stop the running cell; of those that await, only *cell* if given: jupyqt stops them all."""
        loop = self._jupyter.kernel_thread.loop
        if cell is None or loop is None:
            self._jupyter.interrupt()
            return
        loop_is_free, computes = threading.Event(), threading.Event()

        def stop_awaiting() -> None:
            loop_is_free.set()
            if not computes.is_set():
                for task in self._tasks_of.get(cell, ()):
                    task.cancel()  # not the future: what the cell printed so far would be lost

        loop.call_soon_threadsafe(stop_awaiting)
        if not loop_is_free.wait(_LOOP_ANSWERS_WITHIN_S):
            computes.set()
            self._jupyter.interrupt()

    def wrap_qt(self, obj):
        return self._jupyter.wrap_qt(obj)

    def widget(self):
        self._follow_theme()
        return self._jupyter.widget()

    def _follow_theme(self):
        """Only when it changes: a theme the user chose in Lab stays, and a running server is not asked each time."""
        theme = _lab_theme()
        if theme != self._theme:
            self._theme = theme
            self._jupyter.set_theme(theme)

    def open_in_lab(self, rel_path: str):
        """``rel_path`` is relative to the workspace, the Lab server's root."""
        self._follow_theme()
        return self._jupyter.open_file(rel_path)

    def add_cell_in_lab(self, rel_path: str, code: str, answer: Callable[[bool], None]) -> None:
        """Add a code cell at the end of a notebook open in the JupyterLab pane, with what isn't saved there.
        *answer* gets False when the notebook isn't open."""
        self._jupyter.run_in_lab(add_cell_script(rel_path, code), lambda added: answer(added is True))

    def open_in_browser(self):
        self._jupyter.open_in_browser()

    def shutdown(self):
        self._jupyter.shutdown()
