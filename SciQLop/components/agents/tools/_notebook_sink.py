"""Where run-cell outputs are written. Disk now; an RTC-backed sink can replace
DiskNotebookSink later without touching the run_cell tool."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional, Protocol


class NotebookSink(Protocol):
    def write_outputs(self, rel_path: str, index: int, ran: Dict[str, Any],
                      outputs: List[Dict[str, Any]], execution_count: int) -> bool:
        """*ran* is the cell as it was run, then at *index*. False when the notebook has it no more."""


def _place_of(ran: Dict[str, Any], cells: List[Dict[str, Any]], index: int) -> Optional[int]:
    """Cells can move, change or go while one runs. Twins are told apart by id, then by place."""
    same_code = [i for i, cell in enumerate(cells)
                 if cell["cell_type"] == "code" and cell["source"] == ran["source"]]
    same_id = [i for i in same_code if "id" in ran and cells[i].get("id") == ran["id"]]
    return min(same_id or same_code, key=lambda i: abs(i - index), default=None)


class DiskNotebookSink:
    """Write cell outputs + execution_count into the .ipynb on disk. JupyterLab's
    file-watcher reloads it."""

    def __init__(self, resolve: Any = None) -> None:
        # resolve(rel_path) -> absolute Path; defaults to notebooks._resolve_notebook
        self._resolve = resolve

    def _path(self, rel_path: str) -> Path:
        if self._resolve is not None:
            return Path(self._resolve(rel_path))
        from . import notebooks
        return notebooks._resolve_notebook(rel_path)

    def write_outputs(self, rel_path: str, index: int, ran: Dict[str, Any],
                      outputs: List[Dict[str, Any]], execution_count: int) -> bool:
        import nbformat
        path = self._path(rel_path)
        nb = nbformat.read(str(path), as_version=4)
        place = _place_of(ran, nb.cells, index)
        if place is None:
            return False
        cell = nb.cells[place]
        cell["outputs"] = [nbformat.from_dict(o) for o in outputs]
        cell["execution_count"] = execution_count
        nbformat.write(nb, str(path))
        return True
