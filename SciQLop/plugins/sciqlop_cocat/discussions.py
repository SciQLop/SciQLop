"""Messages under events, kept by the CoCat server outside the projects: their counts, polled, and
the person's unseen mentions.

Reading an event's messages marks the person's mentions there as seen, so they are read only when
the person opens that discussion, never ahead of time.
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable, Iterable

import cocat_rs
from PySide6.QtCore import QObject, QTimer, Signal

from SciQLop.components.sciqlop_logging import getLogger

log = getLogger(__name__)

POLL_MS = 45_000  # the web app refreshes an open discussion every 30 s
SOON_MS = 2_000
MAX_LISTED_MENTIONS = 1
QUOTE_LENGTH = 120


@dataclass(frozen=True)
class Message:
    id: str
    author: str
    when: datetime
    text: str
    deleted: bool


def message_of(row: dict) -> Message:
    return Message(id=row["id"], author=row["author"], text=row["text"], deleted=row["deleted"],
                   when=datetime.fromtimestamp(row["at_ms"] / 1000, tz=timezone.utc))


def _quote(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= QUOTE_LENGTH else text[:QUOTE_LENGTH - 1] + "…"


def mention_notice(mentions: list[dict]) -> str:
    if len(mentions) <= MAX_LISTED_MENTIONS:
        (m,) = mentions
        return (f"{m['author']} mentioned you in {m['room_name']}: “{_quote(m['text'])}” "
                "Right-click the event › Discussion… to answer.")
    projects = ", ".join(sorted({m["room_name"] for m in mentions}))
    return f"{len(mentions)} new mentions in CoCat, in {projects}. Their events show a message badge."


class Discussions(QObject):
    """*rooms* gives the projects that have discussions now: the joined server projects, while online."""
    counts_changed = Signal(str)  # room id
    mentioned = Signal(str)       # a notice for the person

    def __init__(self, session, rooms: Callable[[], Iterable[str]], parent: QObject | None = None):
        super().__init__(parent)
        self._session = session
        self._rooms = rooms
        self._counts: dict[str, dict[str, int]] = {}
        self._announced: set[str] = set()  # message ids of the mentions already told
        self._polling = False
        self._timer = QTimer(self)
        self._timer.setInterval(POLL_MS)
        self._timer.timeout.connect(self._poll_later)
        self._soon = QTimer(self)
        self._soon.setSingleShot(True)
        self._soon.setInterval(SOON_MS)
        self._soon.timeout.connect(self._poll_later)

    def start(self) -> None:
        self._timer.start()

    def stop(self) -> None:
        self._timer.stop()
        self._soon.stop()

    def poll_soon(self) -> None:
        """After a connection change: the counts, without waiting for the next round."""
        self._soon.start()

    def _poll_later(self) -> None:
        if self._counts or any(True for _ in self._rooms()):  # signed out or offline: nothing to ask
            asyncio.ensure_future(self.poll())

    def count(self, room_id: str, event: str) -> int:
        return self._counts.get(room_id, {}).get(event, 0)

    async def poll(self) -> None:
        if self._polling:
            return
        self._polling = True
        try:
            rooms = list(self._rooms())
            for room_id in [r for r in self._counts if r not in rooms]:
                del self._counts[room_id]
                self.counts_changed.emit(room_id)
            for room_id in rooms:
                await self._poll_counts(room_id)
            if rooms:
                await self._poll_mentions()
        finally:
            self._polling = False

    async def _poll_counts(self, room_id: str) -> None:
        try:
            counts = await self._session.call(cocat_rs.raw.message_counts, room_id)
        except Exception as error:
            log.info("No message counts for %s: %s", room_id, error)
            return
        if counts != self._counts.get(room_id, {}):
            self._counts[room_id] = dict(counts)
            self.counts_changed.emit(room_id)

    async def _poll_mentions(self) -> None:
        try:
            rows = await self._session.call(cocat_rs.raw.mentions)
        except Exception as error:
            log.info("No mentions: %s", error)
            return
        new = [m for m in rows if m["message"] not in self._announced]
        self._announced.update(m["message"] for m in new)
        if new:
            self.mentioned.emit(mention_notice(new))

    async def messages(self, room_id: str, event: str) -> list[Message]:
        rows = await self._session.call(cocat_rs.raw.event_messages, room_id, event)
        return [message_of(row) for row in rows]

    async def people(self, room_id: str) -> list[str]:
        return list(await self._session.call(cocat_rs.raw.room_people, room_id))

    async def post(self, room_id: str, event: str, text: str) -> None:
        await self._session.call(cocat_rs.raw.post_message, room_id, event, text)
        await self._poll_counts(room_id)

    async def delete(self, room_id: str, message: str) -> None:
        await self._session.call(cocat_rs.raw.delete_message, room_id, message)
        await self._poll_counts(room_id)


class Discussing:
    """Mixed into the provider: message badges on event rows, the discussion windows, mention notices."""

    def _start_discussions(self) -> None:
        self._discussions = Discussions(self._session, self._discussion_rooms, self) if self._session else None
        if self._discussions is None:
            return
        self._discussions.counts_changed.connect(lambda _room: self.event_badges_changed.emit(None))
        self._discussions.mentioned.connect(self.notice)

    def _poll_discussions(self) -> None:
        """From SciQLop's start, which runs the asyncio loop the polls need."""
        if self._discussions is not None:
            self.status_changed.connect(self._discussions.poll_soon)
            self._discussions.start()

    def _stop_discussions(self) -> None:
        """A start still under way changes the status after this, which must not poll again."""
        if self._discussions is None:
            return
        try:
            self.status_changed.disconnect(self._discussions.poll_soon)
        except (RuntimeError, TypeError):  # never started
            pass
        self._discussions.stop()

    def _discussion_rooms(self) -> list[str]:
        """The joined server projects, while online: kept on this computer, or a followed public
        catalogue, a project has no messages."""
        if not self._online():
            return []
        return [r for r in self._rooms if r not in self._local_ids and r not in self._public_ids]

    def can_discuss(self, catalog, event_uuid: str) -> bool:
        return (self._discussions is not None and bool(catalog.path)
                and catalog.path[0] in self._discussion_rooms())

    def event_badge(self, catalog, event):
        if self._discussions is None or not catalog.path:
            return None
        count = self._discussions.count(catalog.path[0], event.uuid)
        if not count:
            return None
        from SciQLop.components.catalogs.backend.provider import EventBadge
        from .icons import message_badge
        return EventBadge(message_badge(count), f"{count} message{'' if count == 1 else 's'}. "
                                                "Right-click › Discussion… to read them.")

    def show_discussion(self, catalog, event) -> None:
        from PySide6.QtWidgets import QApplication
        from SciQLop.components.catalogs.ui.event_table import format_event_time
        from .discussion_dialog import show_discussion
        label = event.meta.get("label")
        title = str(label) if label else f"{format_event_time(event.start)} UTC"
        room_id = catalog.path[0]
        self._show_window(("discussion", room_id, event.uuid), lambda: show_discussion(
            self._discussions, self._session, room_id, event.uuid, title, QApplication.activeWindow()))


COMMAND = "sciqlop_cocat.discussion"


def _picked(provider, context: dict):
    """The catalogue and the one event a menu was opened on, when the event can have a discussion."""
    events = context.get("events", "").split(",")
    name, _, uuid = context.get("catalog", "").partition("::")
    # This provider's own catalogues: another window's provider may carry the same name.
    catalog = next((c for c in provider.catalogs() if c.uuid == uuid), None) if name == provider.name else None
    if context.get("provider") != provider.name or len(events) != 1 or catalog is None:
        return None
    if not provider.can_discuss(catalog, events[0]):
        return None
    event = next((e for e in provider.events(catalog) if e.uuid == events[0]), None)
    return (catalog, event) if event is not None else None


def _open(provider, catalog: str = "", events: str = "") -> None:
    picked = _picked(provider, {"provider": provider.name, "catalog": catalog, "events": events})
    if picked is None:
        log.warning("Pick one event of a CoCat project, while signed in, to open its discussion.")
        return
    provider.show_discussion(*picked)


def register(provider) -> None:
    """The command, and its entry in an event's menu (the event table's and a plot's)."""
    from SciQLop.components.command_palette.arg_types import CatalogArg, EventsArg
    from SciQLop.components.command_palette.backend.registry import CommandRegistry, PaletteCommand
    from SciQLop.core.menus import CATALOG_EVENTS, MENUS, MenuEntry
    CommandRegistry().register(PaletteCommand(
        id=COMMAND, name="Event discussion",
        description="Read and write the messages under a CoCat event.",
        callback=lambda catalog="", events="": _open(provider, catalog, events), args=[CatalogArg(), EventsArg()],
        keywords=["cocat", "messages", "comments", "discussion", "mention"]))
    MENUS.contribute(MenuEntry(COMMAND, CATALOG_EVENTS, COMMAND, label="Discussion…",
                               when=lambda context: _picked(provider, context) is not None), replace=True)
