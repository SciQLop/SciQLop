"""Workspace notebook inspection / editing helpers.

Paths are resolved relative to the active SciQLop workspace directory
and confined to it — no traversal outside.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from SciQLop.components.agents.cell_outputs import printed, value_text

_PRUNED_DIRS = {
    ".venv", ".venv-b", "venv", ".ipynb_checkpoints", "__pycache__", ".git",
    "node_modules", "site-packages", "archive", ".tox", ".mypy_cache",
}


def workspace_dir() -> Path:
    env = os.environ.get("SCIQLOP_WORKSPACE_DIR")
    if env:
        return Path(env).resolve()
    try:
        from SciQLop.components.workspaces import workspaces_manager_instance
        ws = workspaces_manager_instance().workspace
        return Path(ws.workspace_dir).resolve()
    except Exception as e:
        raise RuntimeError(f"cannot determine workspace dir: {e}")


def _resolve_notebook(rel_path: str) -> Path:
    base = workspace_dir()
    candidate = (base / rel_path).resolve()
    try:
        candidate.relative_to(base)
    except ValueError:
        raise ValueError(f"path escapes workspace: {rel_path!r}")
    if candidate.suffix != ".ipynb":
        raise ValueError(f"not a notebook path: {rel_path!r}")
    return candidate


def _walk_notebooks(base: Path) -> List[Path]:
    out: List[Path] = []
    for root, dirs, files in os.walk(base):
        dirs[:] = [d for d in dirs if d not in _PRUNED_DIRS and not d.startswith(".")]
        for name in files:
            if name.endswith(".ipynb"):
                out.append(Path(root) / name)
    out.sort()
    return out


def list_notebooks() -> str:
    base = workspace_dir()
    notebooks = _walk_notebooks(base)
    if not notebooks:
        return f"# Notebooks in `{base}`\n\n*(none found)*"
    lines = [f"# Notebooks in `{base}`", ""]
    for nb in notebooks:
        rel = nb.relative_to(base)
        size_kb = nb.stat().st_size / 1024
        lines.append(f"- `{rel}` — {_count_cells(nb)} cells, {size_kb:.1f} KiB")
    return "\n".join(lines)


def _count_cells(path: Path) -> int:
    try:
        with path.open("rb") as f:
            return len(json.load(f).get("cells", []))
    except Exception:
        return -1


def read_notebook(rel_path: str) -> str:
    import nbformat
    nb_path = _resolve_notebook(rel_path)
    nb = nbformat.read(str(nb_path), as_version=4)
    lines = [f"# `{rel_path}` — {len(nb.cells)} cells", ""]
    for i, cell in enumerate(nb.cells):
        lines += _render_cell(i, cell)
    return "\n".join(lines)


def _render_cell(index: int, cell) -> List[str]:
    kind = cell.get("cell_type", "?")
    src = cell.get("source", "")
    if isinstance(src, list):
        src = "".join(src)
    header = f"## Cell {index} — `{kind}`"
    if kind == "code":
        body = f"```python\n{src}\n```"
    elif kind == "markdown":
        body = f"````markdown\n{src}\n````"
    else:
        body = f"```\n{src}\n```"
    parts = [header, "", body]
    if kind == "code":
        parts += _render_outputs(cell.get("outputs", []))
    parts.append("")
    return parts


_MAX_OUTPUT_CHARS = 2000


def _render_outputs(outputs) -> List[str]:
    if not outputs:
        return []
    lines = ["", "**outputs:**"]
    for o in outputs:
        ot = o.get("output_type")
        if ot == "stream":
            lines.append(f"```\n{str(o.get('text', ''))[:_MAX_OUTPUT_CHARS]}\n```")
        elif ot in ("execute_result", "display_data"):
            data = o.get("data", {})
            if "text/plain" in data:
                lines.append(f"```\n{str(data['text/plain'])[:_MAX_OUTPUT_CHARS]}\n```")
            for mime in data:
                if mime.startswith("image/"):
                    lines.append(f"[image: {mime}]")
        elif ot == "error":
            tb = "\n".join(o.get("traceback", []))[:_MAX_OUTPUT_CHARS]
            lines.append(f"```\n{o.get('ename', '')}: {o.get('evalue', '')}\n{tb}\n```")
    return lines


APPROVED_CODE = "approved_code"  # SciQLop adds it to a call: the tool works on this code or not at all
_NOT_ALLOWED = "the user did not allow this cell as it is now: it may have changed. Ask again."
_CELL_BY_NUMBER = ("sciqlop_run_notebook_cell", "sciqlop_delete_notebook_cell")


def with_cell_code(tool: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
    """For the user who allows a call: a cell's number says nothing, its code does."""
    from ..chat.tool_words import bare_name
    if bare_name(tool) not in _CELL_BY_NUMBER:
        return arguments
    given = {name: value for name, value in arguments.items() if name != "code"}  # the agent's word on it is no proof
    import nbformat
    try:
        notebook = nbformat.read(str(_resolve_notebook(str(given["path"]))), as_version=4)
        index = int(given["index"])
        return {"code": notebook.cells[index]["source"], **given} if index >= 0 else given
    except Exception:  # the tool will say what is wrong
        return given


def _refuse_other_code(cell, approved: Optional[str]) -> None:
    """In the same read as the one it is used from: the file can change at any time."""
    if approved is not None and cell["source"] != approved:
        raise RuntimeError(_NOT_ALLOWED)


class ApprovedCells:
    """The user allows the code a question shows. A file can change before the tool reads it again."""

    def __init__(self, allowed_unseen: Callable[[str], bool]):
        """*allowed_unseen*: whether this tool may run without a question."""
        self._allowed_unseen = allowed_unseen
        self._shown: Dict[tuple, list] = {}

    @staticmethod
    def _key(tool: str, arguments: Dict[str, Any]) -> tuple:
        from ..chat.tool_words import bare_name
        return bare_name(tool), str(arguments.get("path")), str(arguments.get("index"))

    def add(self, tool: str, arguments: Dict[str, Any], shown: Dict[str, Any]) -> None:
        key = self._key(tool, arguments)
        if key[0] in _CELL_BY_NUMBER:
            self._shown.setdefault(key, []).append(shown.get("code"))

    def _approved(self, tool: str, arguments: Dict[str, Any]) -> str:
        shown = self._shown.get(self._key(tool, arguments), [])
        code = with_cell_code(tool, arguments).get("code")
        if code is None or code not in shown:
            raise RuntimeError(_NOT_ALLOWED)
        shown.remove(code)  # one approval, one run
        return code

    def guarded(self, tools: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        return [{**tool, "handler": self._guard(tool["name"], tool["handler"])}
                if tool["name"] in _CELL_BY_NUMBER else tool for tool in tools]

    def _guard(self, name: str, handler):
        def run(arguments: Dict[str, Any]):
            given = {key: value for key, value in arguments.items() if key != APPROVED_CODE}
            if self._allowed_unseen(name):
                return handler(given)
            return handler({**given, APPROVED_CODE: self._approved(name, arguments)})
        return run


def write_cell(rel_path: str, index: int, source: str, cell_type: Optional[str]) -> Dict[str, Any]:
    import nbformat
    nb_path = _resolve_notebook(rel_path)
    nb = nbformat.read(str(nb_path), as_version=4)
    if index < 0 or index >= len(nb.cells):
        return {"ok": False, "error": f"index {index} out of range (0..{len(nb.cells) - 1})"}
    cell = nb.cells[index]
    if cell_type and cell_type != cell.get("cell_type"):
        nb.cells[index] = _new_cell(cell_type, source)
    else:
        cell["source"] = source
        if cell.get("cell_type") == "code":
            cell["outputs"] = []
            cell["execution_count"] = None
    nbformat.write(nb, str(nb_path))
    return {"ok": True, "path": str(nb_path)}


def insert_cell(rel_path: str, index: int, source: str, cell_type: str) -> Dict[str, Any]:
    import nbformat
    nb_path = _resolve_notebook(rel_path)
    nb = nbformat.read(str(nb_path), as_version=4)
    index = max(0, min(index, len(nb.cells)))
    nb.cells.insert(index, _new_cell(cell_type, source))
    nbformat.write(nb, str(nb_path))
    return {"ok": True, "path": str(nb_path), "index": index}


def delete_cell(rel_path: str, index: int, approved: Optional[str] = None) -> Dict[str, Any]:
    import nbformat
    nb_path = _resolve_notebook(rel_path)
    nb = nbformat.read(str(nb_path), as_version=4)
    if index < 0 or index >= len(nb.cells):
        return {"ok": False, "error": f"index {index} out of range (0..{len(nb.cells) - 1})"}
    _refuse_other_code(nb.cells[index], approved)
    del nb.cells[index]
    nbformat.write(nb, str(nb_path))
    return {"ok": True, "path": str(nb_path)}


def create_notebook(rel_path: str) -> Dict[str, Any]:
    import nbformat
    base = workspace_dir()
    target = (base / rel_path).resolve()
    try:
        target.relative_to(base)
    except ValueError:
        return {"ok": False, "error": f"path escapes workspace: {rel_path!r}"}
    if target.suffix != ".ipynb":
        return {"ok": False, "error": "path must end in .ipynb"}
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        fd = os.open(str(target), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    except FileExistsError:
        return {"ok": False, "error": f"already exists: {rel_path}"}
    with os.fdopen(fd, "w") as f:
        nbformat.write(nbformat.v4.new_notebook(), f)
    return {"ok": True, "path": str(target)}


def _new_cell(cell_type: str, source: str):
    import nbformat
    if cell_type == "code":
        return nbformat.v4.new_code_cell(source)
    if cell_type == "markdown":
        return nbformat.v4.new_markdown_cell(source)
    if cell_type == "raw":
        return nbformat.v4.new_raw_cell(source)
    raise ValueError(f"unknown cell_type: {cell_type!r}")


_CELL_CHANGED = "\nThe cell was changed or deleted while it ran: its outputs were not written to the notebook."


def run_cell(km, rel_path: str, index: int, sink=None, approved: Optional[str] = None):
    """Run a code cell on the embedded kernel, write its outputs back via the
    sink, and return a concurrent.futures.Future[str] summary. ``km`` is the
    KernelManager; ``sink`` defaults to DiskNotebookSink."""
    import nbformat
    from concurrent.futures import Future
    from ._notebook_sink import DiskNotebookSink

    nb_path = _resolve_notebook(rel_path)
    nb = nbformat.read(str(nb_path), as_version=4)
    if index < 0 or index >= len(nb.cells):
        f: Future = Future()
        f.set_result(f"error: index {index} out of range (0..{len(nb.cells) - 1})")
        return f
    cell = nb.cells[index]
    if cell.get("cell_type") != "code":
        f = Future()
        f.set_result(f"error: cell {index} is {cell.get('cell_type')}, not code")
        return f
    source = cell.get("source", "")
    if isinstance(source, list):
        source = "".join(source)
    _refuse_other_code(cell, approved)
    the_sink = sink or DiskNotebookSink()

    cap_future = km.run_cell(source)
    out: Future = Future()

    def _done(cf):
        try:
            result = cf.result()
            written = the_sink.write_outputs(rel_path, index, cell, result.outputs, result.execution_count)
            out.set_result(_summarize(result) + ("" if written else _CELL_CHANGED))
        except Exception as e:  # noqa: BLE001
            out.set_result(f"error: {type(e).__name__}: {e}")

    cap_future.add_done_callback(_done)
    return out


def failed(summary: str) -> bool:
    """What `run_cell` answered, was it an error?"""
    head = summary.split("\n", 1)[0]
    return head.startswith("error:") or (head.startswith("[") and head.endswith("] error"))


def _summarize(result) -> str:
    parts = [f"[{result.execution_count}] " + ("ok" if result.success else "error")]
    stdout, value = printed(result.outputs, "stdout"), value_text(result.outputs)
    if stdout:
        parts.append("stdout: " + stdout.strip()[:500])
    if value is not None:
        parts.append("result: " + value[:500])
    if not result.success:
        parts.append(result.error)
    return "\n".join(parts)
