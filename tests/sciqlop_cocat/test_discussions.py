import asyncio
from types import SimpleNamespace

import cocat_rs
import pytest

from SciQLop.plugins.sciqlop_cocat.discussions import Discussions, Message, mention_notice

from .test_provider_rooms import make_provider, opened  # noqa: F401  fixtures


class FakeServer:
    """Answers the message calls as the server would, for the signed-in me@h."""

    def __init__(self):
        self.threads: dict[tuple[str, str], list[dict]] = {}
        self.unseen: list[dict] = []
        self.people = {"r": ["me@h", "sam@h"]}
        self.calls: list[tuple] = []
        self.fail: set[str] = set()

    def add(self, room, event, author, text, at_ms=1_700_000_000_000):
        thread = self.threads.setdefault((room, event), [])
        thread.append({"id": f"m{len(thread)}", "author": author, "at_ms": at_ms, "text": text, "deleted": False})

    async def email(self):
        return "me@h"

    async def call(self, function, *args):
        self.calls.append((function.__name__, *args))
        if args and args[0] in self.fail:
            raise cocat_rs.ServerError("down")
        if function is cocat_rs.raw.message_counts:
            return {event: sum(not m["deleted"] for m in thread)
                    for (room, event), thread in self.threads.items() if room == args[0]}
        if function is cocat_rs.raw.event_messages:
            return [dict(m) for m in self.threads.get(args, [])]
        if function is cocat_rs.raw.post_message:
            self.add(*args[:2], "me@h", args[2])
            return self.threads[args[:2]][-1]["id"]
        if function is cocat_rs.raw.delete_message:
            for thread in self.threads.values():
                for m in thread:
                    if m["id"] == args[1]:
                        m.update(text="", deleted=True)
            return None
        if function is cocat_rs.raw.room_people:
            return self.people[args[0]]
        if function is cocat_rs.raw.mentions:
            return list(self.unseen)
        raise AssertionError(function)


def run(coroutine):
    return asyncio.run(coroutine)


@pytest.fixture
def server():
    return FakeServer()


@pytest.fixture
def discussions(qapp, server):
    rooms = ["r"]
    d = Discussions(server, lambda: rooms)
    d.rooms = rooms
    yield d
    d.deleteLater()


def test_a_poll_counts_the_messages_of_each_event(discussions, server):
    server.add("r", "e1", "sam@h", "look")
    server.add("r", "e1", "me@h", "yes")

    run(discussions.poll())

    assert discussions.count("r", "e1") == 2
    assert discussions.count("r", "e2") == 0


def test_a_changed_count_is_announced_once_per_room(qtbot, discussions, server):
    run(discussions.poll())
    server.add("r", "e1", "sam@h", "look")

    with qtbot.waitSignal(discussions.counts_changed) as changed:
        run(discussions.poll())
    assert changed.args == ["r"]
    with qtbot.assertNotEmitted(discussions.counts_changed):
        run(discussions.poll())


def test_a_left_room_forgets_its_counts(qtbot, discussions, server):
    server.add("r", "e1", "sam@h", "look")
    run(discussions.poll())
    discussions.rooms.clear()

    with qtbot.waitSignal(discussions.counts_changed):
        run(discussions.poll())
    assert discussions.count("r", "e1") == 0


def test_a_room_that_fails_keeps_its_last_counts(discussions, server):
    server.add("r", "e1", "sam@h", "look")
    run(discussions.poll())
    server.fail.add("r")

    run(discussions.poll())

    assert discussions.count("r", "e1") == 1


def test_reading_a_discussion_gives_its_messages_oldest_first(discussions, server):
    server.add("r", "e1", "sam@h", "first", at_ms=1_000)
    server.add("r", "e1", "me@h", "second", at_ms=2_000)

    messages = run(discussions.messages("r", "e1"))

    assert [(m.author, m.text) for m in messages] == [("sam@h", "first"), ("me@h", "second")]
    assert isinstance(messages[0], Message) and messages[0].when.year == 1970


def test_posting_updates_the_count_at_once(discussions, server):
    run(discussions.post("r", "e1", "hello @sam@h"))

    assert server.threads[("r", "e1")][0]["text"] == "hello @sam@h"
    assert discussions.count("r", "e1") == 1


def test_deleting_updates_the_count_at_once(discussions, server):
    server.add("r", "e1", "me@h", "oops")
    run(discussions.poll())

    run(discussions.delete("r", "m0"))

    assert discussions.count("r", "e1") == 0


def test_a_poll_never_reads_a_discussion(discussions, server):
    """Reading one marks the person's mentions there as seen: only opening it may do that."""
    server.add("r", "e1", "sam@h", "@me@h look")
    run(discussions.poll())

    assert "event_messages" not in [call[0] for call in server.calls]


MENTION = {"room": "r", "room_name": "Team", "event": "e1", "message": "m0", "author": "sam@h",
           "text": "@me@h look at this shock", "at_ms": 1_700_000_000_000}


def test_a_new_mention_is_announced_once(qtbot, discussions, server):
    server.unseen = [MENTION]

    with qtbot.waitSignal(discussions.mentioned) as said:
        run(discussions.poll())
    assert "sam@h" in said.args[0] and "Team" in said.args[0]
    with qtbot.assertNotEmitted(discussions.mentioned):
        run(discussions.poll())


def test_many_mentions_make_one_notice(qtbot, discussions, server):
    server.unseen = [dict(MENTION, message=f"m{i}") for i in range(5)]

    with qtbot.waitSignal(discussions.mentioned) as said:
        run(discussions.poll())
    assert said.args[0].startswith("5 new mentions")


def test_a_mention_notice_says_who_where_and_what():
    text = mention_notice([dict(MENTION, text="x" * 300)])

    assert text.startswith("sam@h mentioned you in Team")
    assert len(text) < 250


@pytest.fixture
def window(qtbot, discussions, server):
    from SciQLop.plugins.sciqlop_cocat.discussion_dialog import DiscussionWindow
    w = DiscussionWindow(discussions, server, "r", "e1", "2020-01-01 00:00 UTC")
    qtbot.addWidget(w)
    return w


def test_the_window_shows_the_messages_and_deletes_only_ones_own(window, server):
    server.add("r", "e1", "sam@h", "a <b>shock</b>")
    server.add("r", "e1", "me@h", "agreed")

    run(window.open())

    html = window.thread.toHtml()
    assert "sam@h" in html and "a &lt;b&gt;shock&lt;/b&gt;" in html
    assert html.count("delete:") == 1 and "delete:m1" in html


def test_an_empty_discussion_invites_the_first_message(window):
    run(window.open())

    assert "No messages yet" in window.thread.toPlainText()


def test_the_mention_menu_lists_the_other_members(window):
    run(window.open())

    [sam] = window.mention.menu().actions()
    assert sam.text() == "sam@h"
    sam.trigger()
    assert window.editor.toPlainText() == "@sam@h "


def test_sending_posts_clears_the_box_and_shows_the_message(window, server):
    run(window.open())
    window.editor.setPlainText("  look at this  ")

    run(window.post())

    assert server.threads[("r", "e1")][0]["text"] == "look at this"
    assert window.editor.toPlainText() == ""
    assert "look at this" in window.thread.toPlainText()


def test_a_blank_message_is_not_sent(window, server):
    run(window.open())
    window.editor.setPlainText("   ")

    run(window.post())

    assert ("r", "e1") not in server.threads


def test_a_failed_send_keeps_the_text_and_says_why(window, server):
    run(window.open())
    server.fail.add("r")
    window.editor.setPlainText("look")

    run(window.post())

    assert window.editor.toPlainText() == "look"
    assert window.status.text().startswith("Not sent: down")
    assert window.send.isEnabled()


def test_deleting_shows_the_message_as_deleted(window, server):
    server.add("r", "e1", "me@h", "oops")
    run(window.open())

    run(window.delete("m0"))

    assert "Deleted." in window.thread.toPlainText() and "oops" not in window.thread.toPlainText()


@pytest.fixture
def connected(make_provider, server):
    """A provider signed in to two server projects, its discussions answered by *server*."""
    from SciQLop.components.catalogs import CatalogEvent
    from .conftest import HOUR, T0
    from .test_provider_rooms import ROOMS, FakeSession
    p = make_provider(FakeSession(rooms=ROOMS))
    run(p.connect())
    p._discussions._session = server
    catalog = p.create_catalog("n", ["a"])
    p.add_event(catalog, CatalogEvent(uuid="e1", start=T0, stop=T0 + HOUR, meta={}))
    server.people["a"] = ["me@h", "sam@h"]
    return p, catalog


def _event(p, catalog):
    return p.events(catalog)[0]


def test_an_event_with_messages_has_a_badge(qtbot, connected, server):
    p, catalog = connected
    server.add("a", "e1", "sam@h", "look")
    server.add("a", "e1", "me@h", "yes")

    with qtbot.waitSignal(p.event_badges_changed):
        run(p._discussions.poll())

    badge = p.event_badge(catalog, _event(p, catalog))
    assert badge is not None and badge.tooltip.startswith("2 messages.")


def test_an_event_without_messages_has_no_badge(connected, server):
    p, catalog = connected
    run(p._discussions.poll())

    assert p.event_badge(catalog, _event(p, catalog)) is None


def test_offline_projects_have_no_discussions(connected, server):
    p, catalog = connected
    p._offline = True

    assert p._discussion_rooms() == []
    assert not p.can_discuss(catalog, "e1")


def test_a_mention_becomes_a_notice(qtbot, connected, server):
    p, _ = connected
    server.unseen = [dict(MENTION, room="a")]

    with qtbot.waitSignal(p.notice) as said:
        run(p._discussions.poll())
    assert said.args[0].startswith("sam@h mentioned you in Team")


def test_the_event_menu_offers_the_discussion_for_one_event(connected):
    from SciQLop.components.command_palette.arg_types import catalog_arg_value
    from SciQLop.components.command_palette.backend.registry import COMMANDS
    from SciQLop.core.extensions import owned_by
    from SciQLop.core.menus import CATALOG_EVENTS, MENUS
    from SciQLop.plugins.sciqlop_cocat.discussions import register
    p, catalog = connected
    with owned_by("discussion_test"):
        register(p)
    try:
        entry = MENUS.get("sciqlop_cocat.discussion")
        assert entry.location == CATALOG_EVENTS
        context = {"provider": p.name, "catalog": catalog_arg_value(p.name, catalog.uuid), "events": "e1"}
        assert entry.when(context)
        assert not entry.when(dict(context, events="e1,e2"))
        p._offline = True
        assert not entry.when(context)
    finally:
        MENUS.remove_owner("discussion_test")
        COMMANDS.remove_owner("discussion_test")


def test_the_discussion_opens_once_per_event(qtbot, connected, monkeypatch):
    from SciQLop.plugins.sciqlop_cocat import discussion_dialog
    p, catalog = connected
    opened = []
    monkeypatch.setattr(discussion_dialog, "show_discussion", lambda *args: opened.append(args) or _Shown())

    p.show_discussion(catalog, _event(p, catalog))
    p.show_discussion(catalog, _event(p, catalog))

    assert len(opened) == 1 and opened[0][2:4] == ("a", "e1")


class _Shown:
    def isVisible(self):
        return True

    def raise_(self):
        pass

    def activateWindow(self):
        pass


def test_closing_leaves_no_poll_behind(connected):
    """A start still under way at close changes the status afterwards, which asked for one more poll."""
    p, _ = connected
    p._poll_discussions()

    run(p.close())
    p.status_changed.emit()

    assert not p._discussions._timer.isActive() and not p._discussions._soon.isActive()


def test_a_closed_discussion_opens_again(qtbot, connected, monkeypatch):
    """The window deletes itself on close: asking whether it was still visible raised, and nothing opened."""
    from PySide6.QtCore import QCoreApplication, QEvent
    from PySide6.QtWidgets import QWidget
    from SciQLop.plugins.sciqlop_cocat import discussion_dialog
    p, catalog = connected
    opened = []

    def show(*args):
        window = QWidget()
        window.setAttribute(discussion_dialog.Qt.WidgetAttribute.WA_DeleteOnClose)
        window.show()
        opened.append(window)
        return window
    monkeypatch.setattr(discussion_dialog, "show_discussion", show)

    p.show_discussion(catalog, _event(p, catalog))
    opened[0].close()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    p.show_discussion(catalog, _event(p, catalog))

    assert len(opened) == 2 and opened[1].isVisible()
    opened[1].close()


def test_saving_a_version_with_a_discussion_open_refreshes_the_histories(connected, monkeypatch):
    """The History refresh read every window key as (kind, id); a discussion's has three parts."""
    p, _ = connected
    refreshed = []
    history = SimpleNamespace(isVisible=lambda: True, refresh=lambda: refreshed.append(True))
    monkeypatch.setattr("shiboken6.isValid", lambda obj: True)
    p._windows[("discussion", "a", "e1")] = SimpleNamespace(isVisible=lambda: True)
    p._windows[("history", "a")] = history

    p._refresh_histories()

    assert refreshed == [True]
