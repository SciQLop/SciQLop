"""Public catalogues here: the public catalogues holding events in a panel's time range.

Found as the web app's public index finds the catalogues with events on a date (cocat-rs 0.13.22):
the server's search of every public catalogue for the events touching the range, counted by the
catalogue each comes from. The server sends at most SEARCH_CAP events: past it, a catalogue whose
events all come later is missing, and the window says so.
"""
from __future__ import annotations

import asyncio
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from tempfile import TemporaryDirectory
from typing import Callable

import cocat_rs
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QLabel, QListWidget, QListWidgetItem, QVBoxLayout

import shiboken6

from . import tips
from .public import VIEW_PREFIX
from .sharing_dialog import describe

COMMAND = "sciqlop_cocat.public_here"
SEARCH_CAP = 10_000  # the most public events the server sends for one search


@dataclass(frozen=True)
class Found:
    counts: dict[str, int]  # public catalogue id -> how many of the events sent it holds
    total: int              # every event touching the range
    capped: bool            # the server sent only the first SEARCH_CAP of them


def _utc(when: datetime) -> str:
    """The search reads a time without a zone as UTC."""
    return when.astimezone(timezone.utc).replace(tzinfo=None).isoformat(timespec="seconds")


def touching(start: datetime, stop: datetime) -> str:
    return f"start:<{_utc(stop)} stop:>{_utc(start)}"


def found(answer: dict) -> Found:
    return Found(dict(Counter(c for c in answer["catalogue"] if c)), answer["count"], bool(answer.get("capped")))


def search(url: str, cookie: str, start: datetime, stop: datetime) -> Found:
    """Blocks on the server: run it off the GUI thread. cocat-rs searches only through a project: an
    empty one, thrown away, so that none of the account's needs to be open."""
    with TemporaryDirectory(prefix="sciqlop-public-search-") as folder:
        project = cocat_rs.Project.open(folder, "public-search")
        try:
            project.use_server(url, cookie)
            return found(project.preview(touching(start, stop), public=True))
        finally:
            project.close()


def show_on(panel, provider, row: dict, on: bool) -> None:
    """Shows the listed public catalogue of ``row`` on ``panel``, or takes it off; showing it loads it."""
    view = provider.public_view(row["id"])
    if view is None:
        return
    manager = panel.catalog_manager
    manager.add_catalog(view) if on else manager.remove_catalog(view)


def _label(name: str, count: int) -> str:
    return f"{name} · {count} event{'' if count == 1 else 's'} here"


class PublicHereDialog(QDialog):
    """The catalogues found, most events here first; ticking one shows it on the panel."""

    def __init__(self, on_toggled: Callable[[dict, bool], None], shown_ids: set[str], parent=None):
        super().__init__(parent)
        self.setWindowTitle("Public catalogues here")
        self._on_toggled, self._shown_ids, self._rows = on_toggled, shown_ids, {}
        self.note = QLabel("Searching the public catalogues…", self)
        self.note.setWordWrap(True)
        self.list = QListWidget(self)
        self.list.itemChanged.connect(self._toggled)
        layout = QVBoxLayout(self)
        layout.addWidget(self.note)
        layout.addWidget(self.list)

    def show_found(self, result: Found, listed: list[dict]) -> None:
        by_id = {row["id"]: row for row in listed}
        here = sorted(((by_id[i], n) for i, n in result.counts.items() if i in by_id),
                      key=lambda rn: (-rn[1], rn[0]["name"].lower()))
        self.list.blockSignals(True)
        for row, count in here:
            self._add(row, count)
        self.list.blockSignals(False)
        self.note.setText(self._note(result, len(here)))

    def show_failure(self, why: str) -> None:
        self.note.setText(why)

    def _add(self, row: dict, count: int) -> None:
        item = QListWidgetItem(_label(row["name"], count), self.list)
        item.setToolTip(tips.public_tip(row, state=None, events=[]))
        item.setCheckState(Qt.CheckState.Checked if row["id"] in self._shown_ids else Qt.CheckState.Unchecked)
        item.setData(Qt.ItemDataRole.UserRole, row["id"])
        self._rows[row["id"]] = row

    @staticmethod
    def _note(result: Found, shown: int) -> str:
        if not shown:
            return "No public catalogue has events in this time range."
        tick = "Tick one to show its events on the panel."
        if result.capped:
            return (f"Counted from the first {SEARCH_CAP:,} of {result.total:,} events in this range: "
                    f"some catalogues may be missing. {tick}")
        return tick

    def _toggled(self, item: QListWidgetItem) -> None:
        row = self._rows[item.data(Qt.ItemDataRole.UserRole)]
        self._on_toggled(row, item.checkState() == Qt.CheckState.Checked)


def _shown_ids(panel) -> set[str]:
    return {uuid[len(VIEW_PREFIX):] for uuid in panel.catalog_manager.catalog_uuids if uuid.startswith(VIEW_PREFIX)}


def open_for(provider, panel) -> PublicHereDialog:
    """Opens the window over ``panel`` and starts the search of its time range."""
    span = panel.time_range
    start, stop = (datetime.fromtimestamp(t, tz=timezone.utc) for t in (span.start(), span.stop()))
    dialog = PublicHereDialog(lambda row, on: show_on(panel, provider, row, on), _shown_ids(panel), parent=panel)
    dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
    dialog.show()
    asyncio.ensure_future(_fill(dialog, provider, start, stop))
    return dialog


async def _fill(dialog: PublicHereDialog, provider, start: datetime, stop: datetime) -> None:
    try:
        result = await provider.public_here(start, stop)
    except Exception as error:
        if shiboken6.isValid(dialog):
            dialog.show_failure(f"Cannot search the public catalogues: {describe(error)}")
        return
    if shiboken6.isValid(dialog):  # closed while the server answered
        dialog.show_found(result, provider.listed_public())


def _open_named(provider, panel: str = "") -> None:
    from SciQLop.components.command_palette.commands import _get_win
    target = _get_win().plot_panel(panel)
    if target is not None:
        open_for(provider, target)


def register(provider) -> None:
    """The command, and its entry in a panel's Catalogs menu while the public catalogues can be searched."""
    from SciQLop.components.command_palette.arg_types import PanelArg
    from SciQLop.components.command_palette.backend.registry import CommandRegistry, PaletteCommand
    from SciQLop.core.menus import MENUS, PANEL_CATALOGS, MenuEntry
    CommandRegistry().register(PaletteCommand(
        id=COMMAND, name="Public catalogues here",
        description="List the public catalogues with events in a panel's time range, and show them on it.",
        callback=lambda panel="": _open_named(provider, panel), args=[PanelArg(name="panel")],
        keywords=["cocat", "public", "catalogue", "events", "time range"]))
    MENUS.contribute(MenuEntry(COMMAND, PANEL_CATALOGS, COMMAND, label="Public catalogues here…",
                               when=lambda context: provider.can_search_public()), replace=True)
