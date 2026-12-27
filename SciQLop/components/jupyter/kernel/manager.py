import asyncio
import base64
import concurrent.futures
import re as _re
import sys
import threading
import traceback as _traceback
from typing import Any, Awaitable, Callable, Dict, Optional

from jupyqt import EmbeddedJupyter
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


def _sync_theme_via_api(launcher):
    """Set JupyterLab theme via its REST settings API."""
    import urllib.request
    import json

    theme = "JupyterLab Dark" if _is_dark_palette() else "JupyterLab Light"
    url = f"http://localhost:{launcher.port}/lab/api/settings/@jupyterlab/apputils-extension:themes"
    data = json.dumps({"raw": json.dumps({"theme": theme})}).encode()
    req = urllib.request.Request(
        url, data=data, method="PUT",
        headers={
            "Authorization": f"token {launcher.token}",
            "Content-Type": "application/json",
        },
    )
    try:
        urllib.request.urlopen(req, timeout=5)
    except Exception:
        pass


async def _run_cell(shell, code: str):
    """Mirrors jupyqt's own execution path: run_cell_async for top-level await, run_cell otherwise."""
    transform_error = None
    try:
        transformed = shell.transform_cell(code)
    except Exception:
        transformed, transform_error = code, sys.exc_info()
    if not shell.should_run_async(code, transformed_cell=transformed):
        return shell.run_cell(code, store_history=False)
    # Since IPython 9.16 run_cell_async refuses a cell that isn't transformed.
    return await shell.run_cell_async(code, store_history=False, transformed_cell=transformed,
                                      preprocessing_exc_tuple=transform_error)


def _last_picture(outputs) -> Optional[bytes]:
    pictures = [o.data["image/png"] for o in outputs if "image/png" in (o.data or {})]
    if not pictures:
        return None
    return base64.b64decode(pictures[-1]) if isinstance(pictures[-1], str) else pictures[-1]


async def _run_and_capture(shell, code: str) -> Dict[str, Any]:
    """Run a cell on the kernel thread under output capture."""
    from IPython.utils.capture import capture_output

    with capture_output() as cap:
        result = await _run_cell(shell, code)
    error = None
    if not result.success:
        err = result.error_in_exec or result.error_before_exec
        error = f"{type(err).__name__}: {err}" if err is not None else "cell failed"
    return {
        "stdout": cap.stdout or "",
        "stderr": cap.stderr or "",
        "result": repr(result.result) if result.result is not None else None,
        "success": bool(result.success),
        "error": error,
        "figure": _last_picture(cap.outputs),
    }


async def _run_and_capture_rich(shell, code: str, execution_count: int) -> Dict[str, Any]:
    """Like _run_and_capture but also returns rich display outputs, a traceback,
    and the execution_count, for notebook-style write-back."""
    from IPython.utils.capture import capture_output

    with capture_output() as cap:
        result = await _run_cell(shell, code)
    error = None
    tb: list = []
    if not result.success:
        err = result.error_in_exec or result.error_before_exec
        error = f"{type(err).__name__}: {err}" if err is not None else "cell failed"
        if err is not None:
            tb = _traceback.format_exception(type(err), err, err.__traceback__)
    displays = [{"data": dict(o.data), "metadata": dict(o.metadata or {})}
                for o in cap.outputs]
    stdout = cap.stdout or ""
    if result.result is not None:
        # shell.run_cell's display_trap re-installs the shell displayhook, which
        # echoes "Out[N]: <repr>\n" to captured stdout. result.result already
        # carries the value, so strip only that exact trailing echo (anchored at
        # end, matching the actual repr) to avoid duplicating it as a stream.
        echo = _re.compile(r"Out\[\d+\]: " + _re.escape(repr(result.result)) + r"\n?\Z")
        stdout = echo.sub("", stdout)
    return {
        "stdout": stdout,
        "stderr": cap.stderr or "",
        "result": repr(result.result) if result.result is not None else None,
        "displays": displays,
        "success": bool(result.success),
        "error": error,
        "traceback": tb,
        "execution_count": execution_count,
    }


def _wait_for_products(_info) -> None:
    """Products fill in after start-up (see products_loading): a cell naming one runs after them.
    Cells run on the kernel thread, so the GUI keeps loading meanwhile."""
    products_loading.wait()


class KernelManager(QObject):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._jupyter = EmbeddedJupyter()
        self._exec_count = 0
        self._running_cells: Dict[asyncio.Task, list] = {}  # with its future; changed on the kernel's thread only
        init_invoker(self._jupyter._invoker)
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
        self._jupyter.start(port=port, cwd=cwd)

    def push_variables(self, variables: dict):
        self._jupyter.push(variables)

    def interrupt(self, cell: Optional[concurrent.futures.Future] = None) -> None:
        """Stop the running cell; of those that await, only *cell* if given. A KeyboardInterrupt reaches a cell that computes; while a cell awaits, or none
        runs, it would end the kernel's own event loop, and the session with it."""
        loop = self._jupyter.kernel_thread.loop
        if loop is None:
            return
        loop_is_free, computes = threading.Event(), threading.Event()

        def stop_awaiting() -> None:
            loop_is_free.set()
            if not computes.is_set():
                for task, future in self._running_cells.items():
                    if cell is None or cell in future:
                        task.cancel()  # not the future: what the cell printed so far would be lost

        loop.call_soon_threadsafe(stop_awaiting)
        if not loop_is_free.wait(_LOOP_ANSWERS_WITHIN_S):
            computes.set()
            self._jupyter.interrupt()

    def _schedule(self, cell: Awaitable[Dict[str, Any]], loop) -> concurrent.futures.Future:
        future: list = []

        async def tracked() -> Dict[str, Any]:
            task = asyncio.current_task()
            self._running_cells[task] = future
            try:
                return await cell
            finally:
                del self._running_cells[task]

        future.append(asyncio.run_coroutine_threadsafe(tracked(), loop))
        return future[0]

    def submit_cell(self, code: str) -> concurrent.futures.Future:
        """Schedule ``code`` on the kernel thread — where cells run — and return a
        Future resolving to a captured-output dict (stdout/stderr/result/success/
        error). It never executes on the calling thread, so the GUI event loop
        stays responsive even while the cell blocks (e.g. a slow data fetch).
        Await it from the GUI loop via ``asyncio.wrap_future``.
        """
        loop = self._jupyter.kernel_thread.loop
        if loop is None:
            raise RuntimeError("kernel thread is not running")
        return self._schedule(_run_and_capture(self.shell, code), loop)

    def run_cell_capture(self, code: str, on_start: Optional[Callable[[], None]] = None) -> concurrent.futures.Future:
        """Schedule ``code`` on the kernel thread and return a Future resolving to
        a rich captured-output dict (stdout/stderr/result/displays/success/error/
        traceback/execution_count). Await via ``asyncio.wrap_future``. ``on_start`` is
        called on the kernel thread once the cells before it are done."""
        loop = self._jupyter.kernel_thread.loop
        if loop is None:
            raise RuntimeError("kernel thread is not running")
        self._exec_count += 1
        execution_count = self._exec_count

        async def run():
            if on_start is not None:
                on_start()
            return await _run_and_capture_rich(self.shell, code, execution_count)

        return self._schedule(run(), loop)

    def wrap_qt(self, obj):
        return self._jupyter.wrap_qt(obj)

    def widget(self):
        w = self._jupyter.widget()
        self._push_theme()
        return w

    def _push_theme(self):
        if self._jupyter._launcher is not None:
            from concurrent.futures import ThreadPoolExecutor
            _pool = ThreadPoolExecutor(max_workers=1)
            _pool.submit(_sync_theme_via_api, self._jupyter._launcher)

    def open_in_lab(self, rel_path: str):
        """``rel_path`` is relative to the workspace, the Lab server's root."""
        w = self._jupyter.open_file(rel_path)
        self._push_theme()
        return w

    def add_cell_in_lab(self, rel_path: str, code: str, answer: Callable[[bool], None]) -> None:
        """Add a code cell at the end of a notebook open in the JupyterLab pane, with what isn't saved there.
        *answer* gets False when the notebook isn't open."""
        lab = self._jupyter._widget
        if lab is None:
            answer(False)
        else:
            lab._web_view.page().runJavaScript(add_cell_script(rel_path, code), 0, lambda added: answer(added is True))

    def open_in_browser(self):
        self._jupyter.open_in_browser()

    def shutdown(self):
        self._jupyter.shutdown()
