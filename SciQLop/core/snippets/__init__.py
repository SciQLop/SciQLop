"""Snippet rendering primitives for graph-context "Copy Python code" actions."""

from __future__ import annotations

from typing import Iterable, Optional

from pydantic import BaseModel

from ._renderer import comment_text, py_str, render_snippet

__all__ = ["format_product_path", "split_product_path", "render_snippet", "py_str", "comment_text",
           "NotebookPart", "merge_notebook_parts", "render_notebook"]


class NotebookPart(BaseModel):
    """What a provider adds to a notebook snippet for its curves of one plot: imports, and lines that draw on
    the matplotlib axes ``ax`` between the strings ``start`` and ``stop``."""
    imports: list[str] = []
    lines: list[str] = []


def merge_notebook_parts(parts: Iterable[Optional[NotebookPart]]) -> Optional[NotebookPart]:
    """One part drawing every given part on the same axes; None when no part draws anything."""
    parts = [p for p in parts if p is not None and p.lines]
    if not parts:
        return None
    return NotebookPart(imports=list(dict.fromkeys(i for p in parts for i in p.imports)),
                        lines=[line for p in parts for line in p.lines])


def render_notebook(slots: list[tuple[str, Optional[NotebookPart]]], start_iso: str, stop_iso: str,
                    event_zones: list = ()) -> str:
    """A matplotlib notebook snippet with one axes per (label, part) slot, stacked with a shared x axis;
    a slot without a part keeps its axes and gets a comment naming it. ``event_zones``: (catalogue name,
    [(start, stop, "#RRGGBBAA")]) drawn on every axes, as the panel shows its catalogue events."""
    parts = [part for _, part in slots if part is not None]
    return render_snippet(
        "notebook_figure.j2",
        start_iso=start_iso, stop_iso=stop_iso,
        imports=list(dict.fromkeys(i for p in parts for i in p.imports)),
        slots=[{"label": label, "lines": part.lines if part else []} for label, part in slots],
        event_zones=list(event_zones),
    )


def split_product_path(path: str | Iterable[str]) -> list[str]:
    """Split a user-supplied product path into segments.

    Leading/trailing ``/`` separators are stripped, so all of these
    are equivalent: ``"a//b"``, ``"//a//b"``, ``"/a//b"``, ``"a/b"``,
    ``"/a/b"``. Splits on ``//`` when present (segment names may
    themselves contain ``/``, e.g. AMDA's ``"final / prelim"``),
    otherwise on ``/``. Inner empty segments are preserved so callers
    can reject them (e.g. ``"a////b"``); fully blank paths return ``[]``.
    A list input passes through (also dropping a leading ``"root"``).
    """
    if path is None:
        return []
    if isinstance(path, str):
        s = path.strip().strip("/").strip()
        if not s:
            return []
        if "//" in s:
            return s.split("//")
        return s.split("/")
    segments = [str(s) for s in path]
    if segments and segments[0] == "root":
        segments = segments[1:]
    return segments


def format_product_path(path: Optional[Iterable[str]]) -> str:
    """Render a product-tree path as ``"a//b//c"``, dropping the implicit
    ``"root"`` prefix.

    Uses ``//`` rather than ``/`` because segment names can themselves
    contain ``/`` (e.g. AMDA's ``"final / prelim"``). ``to_product_path``
    (user_api) prefers ``//`` when present so the round-trip stays lossless;
    ``ProductsModel::node`` (SciQLopPlots) strips a leading ``"root"`` when
    looking up by name.
    """
    if not path:
        return ""
    segments = [str(s) for s in path]
    if segments and segments[0] == "root":
        segments = segments[1:]
    return "//".join(segments)
