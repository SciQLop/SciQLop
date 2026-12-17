from __future__ import annotations

from typing import ClassVar, Literal

from pydantic import Field
from PySide6.QtGui import QColor

from SciQLop.components.settings.backend.entry import ConfigEntry, SettingsCategory

SolidEdges = Literal["Events without duration", "All events", "No events"]


class CatalogSpanSettings(ConfigEntry):
    """How catalogue events are drawn on plots."""
    category: ClassVar[str] = SettingsCategory.CATALOGS
    subcategory: ClassVar[str] = "Spans"
    solid_edges: SolidEdges = Field(
        default="Events without duration",
        description="Which events get edge lines at full opacity. The fill stays see-through; "
                    "an event without duration is only its edge line.")


def edge_color(fill: QColor, instant: bool, solid_edges: SolidEdges) -> QColor:
    color = QColor(fill)
    if solid_edges == "All events" or (instant and solid_edges == "Events without duration"):
        color.setAlpha(255)
    return color
