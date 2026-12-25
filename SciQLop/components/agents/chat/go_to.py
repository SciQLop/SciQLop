"""Follow the links of `places.py`, also when the agent wrote one itself."""
from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Dict, Optional, Tuple
from urllib.parse import parse_qs, urlsplit

NO_PANEL = "No plot panel to show it in. Open one, or click the one you want."


def product_path(path: str) -> list[str]:
    return ["root", *path.split("//")]


def is_product(path: str) -> bool:
    from SciQLopPlots import ProductsModel, ProductsModelNodeType
    node = ProductsModel.node(product_path(path))
    return node is not None and node.node_type() == ProductsModelNodeType.PARAMETER


def _timestamp(text: str) -> float:
    time = datetime.fromisoformat(text)
    return (time if time.tzinfo else time.replace(tzinfo=timezone.utc)).timestamp()


def _interval(query: Dict[str, str]) -> Tuple[float, Optional[float]]:
    start, stop = _timestamp(query["start"]), _timestamp(query["stop"]) if "stop" in query else None
    if stop is not None and stop <= start:
        raise ValueError("it ends before it starts")
    return start, stop


def _show_time(main_window, query: Dict[str, str]) -> Optional[str]:
    from ..tools import context
    start, stop = _interval(query)
    panel = context._active_panel(main_window)
    if panel is None:
        return NO_PANEL
    if stop is None:
        shown = panel.time_range.stop() - panel.time_range.start()
        half = (shown if math.isfinite(shown) and shown > 0 else 3600.0) / 2
        start, stop = start - half, start + half
    panel.time_range = (start, stop)
    return None


def _offer_plots(main_window, query: Dict[str, str]) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QCursor
    from SciQLop.components.products.product_context_menu import build_product_menu
    if not is_product(query["path"]):
        raise ValueError("no such product")
    menu = build_product_menu(main_window, product_path(query["path"]), main_window)
    menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
    menu.popup(QCursor.pos())


_GO = {"time": _show_time, "product": _offer_plots}


def go_to(href: str, main_window) -> Optional[str]:
    """Returns what to tell the user when it leads nowhere."""
    parts = urlsplit(href)
    try:
        return _GO[parts.path](main_window, {name: values[0] for name, values in parse_qs(parts.query).items()})
    except (KeyError, ValueError, OverflowError):
        return f"Can't open this link: {href!r}"
