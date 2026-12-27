"""Return the current matplotlib figure from the embedded kernel as PNG.

The kernel's inline backend closes the figures at the end of each cell, so the picture a cell
displayed is remembered: it is what the tool returns when no figure is open.

The embedded kernel shares this process, so pyplot's global figure registry is
the same module singleton — no need to round-trip through the kernel. The
`sciqlop_show_figure` tool runs this off the GUI thread (`thread=True`), so it
reads/renders pyplot's global state from an I/O-pool worker thread rather than
the GUI thread; benign under the GIL since matplotlib's Agg backend used here
does no Qt calls, but this module must stay Qt-free.
"""
from __future__ import annotations

from typing import Optional


_last_drawn: Optional[bytes] = None


def remember(png: bytes) -> None:
    global _last_drawn
    _last_drawn = png


def current_figure_png() -> Optional[bytes]:
    import io
    import matplotlib.pyplot as plt
    if not plt.get_fignums():
        return _last_drawn
    buf = io.BytesIO()
    plt.gcf().savefig(buf, format="png", bbox_inches="tight")
    return buf.getvalue()
