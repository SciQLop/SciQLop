"""What the agents' tools do, in plain words. No Qt here."""
from __future__ import annotations

import difflib
import json
from typing import List, NamedTuple, Optional


class Words(NamedTuple):
    wants: str     # "Claude wants to …"
    did: str
    about: str = ""  # the argument that tells one call from another
    anything: str = ""  # what a lasting permission lets through: "code" = any code


TOOL_WORDS = {
    "sciqlop_active_panel": Words("look at the active panel", "Looked at the active panel"),
    "sciqlop_list_panels": Words("list the panels", "Listed the panels"),
    "sciqlop_window_state": Words("look at the window", "Looked at the window"),
    "sciqlop_describe_panel": Words("look at a panel", "Looked at a panel", "name"),
    "sciqlop_screenshot_panel": Words("take a picture of a panel", "Took a picture of a panel", "name"),
    "sciqlop_screenshot_plot": Words("take a picture of a plot", "Took a picture of a plot", "name"),
    "sciqlop_api_reference": Words("read SciQLop's Python reference", "Read SciQLop's Python reference", "module"),
    "sciqlop_speasy_inventory": Words("browse Speasy's products", "Browsed Speasy's products", "path"),
    "sciqlop_products_tree": Words("browse the products", "Browsed the products", "path"),
    "sciqlop_list_virtual_products": Words("list the virtual products", "Listed the virtual products"),
    "sciqlop_search_literature": Words("search for papers", "Searched for papers", "query"),
    "sciqlop_fetch_paper": Words("read a paper", "Read a paper", "id_or_url"),
    "sciqlop_wait_for_plot_data": Words("wait for the data of a panel", "Waited for the data of a panel", "name"),
    "sciqlop_list_notebooks": Words("list the notebooks", "Listed the notebooks"),
    "sciqlop_read_notebook": Words("read a notebook", "Read a notebook", "path"),
    "sciqlop_kernel_vars": Words("list your variables", "Listed your variables"),
    "sciqlop_memory": Words("check the memory", "Checked the memory"),
    "sciqlop_inspect": Words("look at a variable", "Looked at a variable", "name"),
    "sciqlop_describe_product": Words("read about a product", "Read about a product", "product"),
    "sciqlop_show_figure": Words("look at the figure", "Looked at the figure"),
    "sciqlop_job_status": Words("check a background job", "Checked a background job", "job_id"),
    "sciqlop_list_jobs": Words("list the background jobs", "Listed the background jobs"),
    "sciqlop_orbit_bodies_and_frames": Words("list the bodies and frames", "Listed the bodies and frames"),
    "sciqlop_read_crash_report": Words("read the last crash report", "Read the last crash report"),
    "sciqlop_open_bug_report": Words("prepare a bug report", "Prepared a bug report", "title"),
    "sciqlop_set_time_range": Words("change the time range of a panel", "Changed the time range of a panel", "name"),
    "sciqlop_create_panel": Words("create a panel", "Created a panel"),
    "sciqlop_build_panel": Words("build a panel", "Built a panel"),
    "sciqlop_plot_product": Words("plot a product", "Plotted a product", "product"),
    "sciqlop_remove_plot": Words("remove a plot from a panel", "Removed a plot from a panel", "name"),
    "sciqlop_remove_graph": Words("remove a graph from a plot", "Removed a graph from a plot", "name"),
    "sciqlop_move_plot": Words("move a plot in a panel", "Moved a plot in a panel", "name"),
    "sciqlop_exec_python": Words("run code in your session", "Ran code", "code", "code"),
    "sciqlop_fetch": Words("load data in your session", "Loaded data", "name"),
    "sciqlop_ephemeris": Words("load a trajectory in your session", "Loaded a trajectory", "body"),
    "sciqlop_transform": Words("load a frame transformation in your session", "Loaded a frame transformation", "name"),
    "sciqlop_submit_job": Words("run a command in the background", "Started a background job", "command", "command"),
    "sciqlop_cancel_job": Words("cancel a background job", "Cancelled a background job", "job_id"),
    "sciqlop_install_package": Words("install Python packages in this workspace", "Installed packages", "packages", "package"),
    "sciqlop_write_notebook_cell": Words("change a notebook cell", "Changed a notebook cell", "path"),
    "sciqlop_insert_notebook_cell": Words("add a notebook cell", "Added a notebook cell", "path"),
    "sciqlop_delete_notebook_cell": Words("delete a notebook cell", "Deleted a notebook cell", "path"),
    "sciqlop_create_notebook": Words("create a notebook", "Created a notebook", "path"),
    "sciqlop_run_notebook_cell": Words("run a notebook cell", "Ran a notebook cell", "path", "notebook cell"),
    "sciqlop_interrupt_kernel": Words("interrupt the running code", "Interrupted the running code"),
    "sciqlop_compare_events": Words("compare events", "Compared events"),
    "sciqlop_comparison_set_view": Words("change the comparison view", "Changed the comparison view"),
}

_SHELL = Words("run a shell command", "Ran a command", "command")
_EDIT = Words("change a file", "Changed a file", "file_path")
_WRITE = Words("write a file", "Wrote a file", "file_path")
_READ = Words("read a file", "Read a file", "file_path")
_SEARCH = Words("search in files", "Searched in files", "pattern")
_FETCH = Words("open a web page", "Opened a web page", "url")
_WEB = Words("search the web", "Searched the web", "query")
# The agents' own tools, by the name their program gives, in lower case.
_AGENT_WORDS = {
    "bash": _SHELL, "shell": _SHELL,
    "edit": _EDIT, "multiedit": _EDIT, "search_replace": _EDIT, "strreplacefile": _EDIT,
    "write": _WRITE, "write_file": _WRITE, "writefile": _WRITE,
    "read": _READ, "read_file": _READ, "readfile": _READ,
    "grep": _SEARCH, "glob": Words("look for files", "Looked for files", "pattern"),
    "webfetch": _FETCH, "web_fetch": _FETCH, "websearch": _WEB, "web_search": _WEB,
}

_MAIN = ("code", "command")
_CHANGES = (("old_string", "new_string"), ("oldString", "newString"))


def words_of(tool: str) -> Optional[Words]:
    return TOOL_WORDS.get(tool) or _AGENT_WORDS.get(tool.lower())


def wants(tool: str) -> Optional[str]:
    words = words_of(tool)
    return words.wants if words else None


def _line(name: str, value) -> str:
    if not isinstance(value, str):
        return f"{name}: {json.dumps(value, default=str, ensure_ascii=False)}"
    if "\n" not in value:
        return f"{name}: {value}"
    return "\n".join([f"{name}:", *(f"    {line}" for line in value.splitlines())])


def _difference(old: str, new: str) -> str:
    return "\n".join(line.rstrip("\n") for line in difflib.ndiff(old.splitlines(), new.splitlines())
                     if not line.startswith("?"))


def arguments_text(arguments: dict) -> str:
    """Everything a call was given: the code or the change as such, the rest as `name: value`."""
    rest = dict(arguments)
    main = next((rest.pop(key) for key in _MAIN if isinstance(rest.get(key), str)), None)
    change = next((_difference(rest.pop(old), rest.pop(new)) for old, new in _CHANGES
                   if isinstance(rest.get(old), str) and isinstance(rest.get(new), str)), None)
    others = "\n".join(_line(name, value) for name, value in rest.items())
    parts: List[Optional[str]] = [main, others, change]
    return "\n\n".join(part for part in parts if part)
