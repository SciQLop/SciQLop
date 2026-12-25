"""Runs the code of an answer in the Python session, for the user: the agent isn't told."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional

import shiboken6
from PySide6.QtCore import QObject, Signal

from .code_blocks import shown_output


@dataclass
class Run:
    future: object = None
    started: bool = False  # before that, the kernel is busy with somebody else's cell
    stopped: bool = False
    running: bool = False
    failed: bool = False
    output: List[dict] = field(default_factory=list)

    def end(self, output: List[dict], failed: bool) -> None:
        self.running, self.failed, self.output = False, failed, output


class CodeRuns(QObject):
    changed = Signal()
    _ended = Signal(object)  # from the kernel's thread to ours

    def __init__(self, kernel: Callable[[], object], parent=None):
        super().__init__(parent)
        self._kernel = kernel
        self._runs: Dict[str, Run] = {}
        self._ended.connect(self._on_ended)

    def of(self, code_id: str) -> Optional[Run]:
        return self._runs.get(code_id)

    def toggle(self, code_id: str, code: str) -> None:
        run = self.of(code_id)
        if run is not None and run.running:
            self._stop(run)
        else:
            self._runs[code_id] = self._start(code)
            self.changed.emit()

    def _start(self, code: str) -> Run:
        run = Run(running=True)

        def on_start() -> None:
            run.started = True

        kernel = self._kernel()
        try:
            run.future = kernel.run_cell_capture(code, on_start=on_start) if kernel else None
        except RuntimeError:  # it is starting
            pass
        if run.future is None:
            run.end([{"type": "text", "text": "Can't run it: the Python session isn't running."}], True)
            return run
        run.future.add_done_callback(lambda _future: self._tell_ended(run))
        return run

    def _tell_ended(self, run: Run) -> None:
        if shiboken6.isValid(self):  # the chat may be gone
            self._ended.emit(run)

    def _on_ended(self, run: Run) -> None:
        if run.future.cancelled():
            run.end([{"type": "text", "text": "Stopped." if run.started else "Stopped before it ran."}], False)
        elif run.future.exception() is not None:
            run.end([{"type": "text", "text": f"{run.future.exception()}"}], True)
        else:
            captured = run.future.result()
            run.end(shown_output(captured, run.stopped), not (captured["success"] or run.stopped))
        self.changed.emit()

    def _stop(self, run: Run) -> None:
        run.stopped = True
        if run.started:
            self._kernel().interrupt(run.future)
        else:
            run.future.cancel()
