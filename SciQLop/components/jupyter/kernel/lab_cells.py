"""Adds a cell to a notebook open in the embedded JupyterLab."""
import json

_SCRIPT = """
(function (path, source) {
    const app = window.jupyterapp;
    if (!app) return false;
    const open = Array.from(app.shell.widgets("main")).find(function (widget) {
        return widget.context && widget.context.path === path && widget.content && widget.content.model
            && widget.content.model.sharedModel && widget.content.model.sharedModel.cells;
    });
    if (!open || !open.context.isReady) return false;
    const cells = open.content.model.sharedModel;
    cells.insertCell(cells.cells.length, { cell_type: "code", source: source, metadata: {} });
    open.content.activeCellIndex = open.content.widgets.length - 1;
    return true;
})(%s, %s)
"""


def add_cell_script(rel_path: str, code: str) -> str:
    """Evaluates to true once the cell is there, to false when that notebook isn't open."""
    return _SCRIPT % (json.dumps(rel_path), json.dumps(code))
