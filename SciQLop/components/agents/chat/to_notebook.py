"""Puts code of the chat at the end of a notebook of the workspace."""
from __future__ import annotations

import sys
from typing import Callable, List, Optional

from ..tools.notebooks import _walk_notebooks, insert_cell, workspace_dir


def _changed_at(path) -> float:
    try:
        return path.stat().st_mtime
    except OSError:  # deleted meanwhile
        return 0.0


def notebooks(last: Optional[str] = None) -> List[str]:
    """Paths in the workspace: the *last* used, then the others, newest first."""
    base = workspace_dir()
    found = [path.relative_to(base).as_posix() for path in sorted(_walk_notebooks(base), key=_changed_at, reverse=True)]
    return sorted(found, key=lambda path: path != last)


def add_code(kernel_manager, rel_path: str, code: str, done: Callable[[str], None]) -> None:
    """*done* gets what went wrong, or an empty text. A notebook open in JupyterLab may hold changes that aren't
    saved, and saving them would drop a cell written to the file: there, JupyterLab adds the cell."""
    code = code.rstrip("\n")

    def write_unless_added(is_added: bool) -> None:
        done("" if is_added else _write(rel_path, code))

    if kernel_manager is None:
        write_unless_added(False)
    else:
        kernel_manager.add_cell_in_lab(rel_path, code, write_unless_added)


def _write(rel_path: str, code: str) -> str:
    try:
        insert_cell(rel_path, sys.maxsize, code, "code")
    except Exception as error:  # nbformat has its own errors for each way a file can be broken
        return f"Can't add the code to {rel_path}: {error}"
    return ""
