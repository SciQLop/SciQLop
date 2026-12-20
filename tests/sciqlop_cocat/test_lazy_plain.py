"""Opening a project reads none of its catalogues: a plain one is read when first used, in the
background, like a smart one. A project holding an 87 000-event catalogue froze SciQLop for 4 s at
every sign-in, before anybody looked at it."""
import threading

import pytest

from SciQLop.components.catalogs import Capability, CatalogEvent

from .conftest import HOUR, T0
from .test_lazy_smart import _CountingRoom, _read_of, _tagged


def _open_with_plain(provider, room, n=5):
    events = _tagged(room, n)
    plain = room.create_catalogue(name="plain", author="me", events=[e.uuid for e in events])
    reads = []
    provider.attach_room("r", _CountingRoom(room, reads))
    return next(c for c in provider.catalogs() if c.uuid == plain.uuid), reads


def test_opening_a_project_does_not_read_its_plain_catalogues(provider, room):
    catalog, reads = _open_with_plain(provider, room)
    assert _read_of(reads, catalog) == []
    assert Capability.CREATE_EVENTS in provider.capabilities(catalog)  # still a plain, editable catalogue


def test_first_use_reads_a_plain_catalogue_in_the_background(provider, room, qtbot):
    catalog, reads = _open_with_plain(provider, room)
    with qtbot.waitSignal(provider.loading_finished, timeout=5000):
        provider.events(catalog)
    assert len(provider.events(catalog)) == 5
    assert _read_of(reads, catalog) == [False]  # once, off the GUI thread


def test_a_remote_change_does_not_read_a_plain_catalogue_nobody_used(provider, room, qtbot):
    catalog, reads = _open_with_plain(provider, room)
    provider.reread(catalog)
    qtbot.wait(200)
    assert _read_of(reads, catalog) == []


def test_an_event_added_before_first_use_is_there_once_read(provider, room, qtbot):
    catalog, _ = _open_with_plain(provider, room)
    provider.add_event(catalog, CatalogEvent(uuid="new", start=T0 - HOUR, stop=T0))
    qtbot.waitUntil(lambda: not provider.is_loading(catalog), timeout=5000)
    provider.events(catalog)
    qtbot.waitUntil(lambda: not provider.is_loading(catalog), timeout=5000)
    uuids = [e.uuid for e in provider.events(catalog)]
    assert len(uuids) == 6 and uuids.count("new") == 1


def test_a_catalogue_made_here_is_used_at_once(provider, room):
    provider.attach_room("r", room)
    made = provider.create_catalog("mine", ["r"])
    provider.add_event(made, CatalogEvent(uuid="e1", start=T0, stop=T0 + HOUR))
    assert [e.uuid for e in provider.events(made)] == ["e1"]
    assert not provider.is_loading(made)


def test_a_catalogue_arriving_from_the_server_is_read_when_first_used(provider, room, qtbot):
    """Right after sign-in the server sends every catalogue of a project this way."""
    from SciQLop.plugins.sciqlop_cocat.remote import RoomListener
    reads = []
    provider.attach_room("r", _CountingRoom(room, reads))
    theirs = room.create_catalogue(name="theirs", author="them", events=[e.uuid for e in _tagged(room, 3)])
    RoomListener(provider, "r").catalogue_added(theirs.uuid)
    catalog = next(c for c in provider.catalogs() if c.uuid == theirs.uuid)
    assert _read_of(reads, catalog) == []
    with qtbot.waitSignal(provider.loading_finished, timeout=5000):
        provider.events(catalog)
    assert len(provider.events(catalog)) == 3


def test_events_arriving_from_the_server_wait_for_the_first_use(provider, room, qtbot):
    """Right after sign-in the server sends the events of every catalogue: 4.5 s of work on the GUI
    thread for catalogues nobody looked at."""
    from SciQLop.plugins.sciqlop_cocat.remote import RoomListener
    catalog, reads = _open_with_plain(provider, room)
    theirs = room.create_event(start=T0 - HOUR, stop=T0, author="them")
    room.catalogue(catalog.uuid).add_events([theirs.uuid])
    RoomListener(provider, "r").events_added(catalog.uuid, [theirs.uuid])
    assert provider._events.get(catalog.uuid, []) == [] and _read_of(reads, catalog) == []
    with qtbot.waitSignal(provider.loading_finished, timeout=5000):
        provider.events(catalog)
    uuids = [e.uuid for e in provider.events(catalog)]
    assert len(uuids) == 6 and uuids.count(theirs.uuid) == 1


class _PausedAfterRead:
    """A cocat-rs catalogue whose bulk read waits, once done, until the test lets it return."""

    def __init__(self, catalogue, read_taken, release):
        self._catalogue, self._read_taken, self._release = catalogue, read_taken, release

    def __getattr__(self, name):
        return getattr(self._catalogue, name)

    def event_arrays(self, **kw):
        rows = self._catalogue.event_arrays(**kw)
        self._read_taken.set()
        self._release.wait(10)
        return rows


class _PausingRoom:
    def __init__(self, room, read_taken, release):
        self._room, self._read_taken, self._release = room, read_taken, release

    def catalogue(self, uuid):
        return _PausedAfterRead(self._room.catalogue(uuid), self._read_taken, self._release)

    def catalogues(self):
        return [self.catalogue(c.uuid) for c in self._room.catalogues()]

    def __getattr__(self, name):
        return getattr(self._room, name)


@pytest.mark.parametrize("where", ["from the server", "here"])
def test_an_event_added_while_the_first_read_runs_is_kept(provider, room, qtbot, where):
    """The first read shows what the project held when the worker read it: an event added after
    that, before the read is shown, was dropped from view by it."""
    from SciQLop.plugins.sciqlop_cocat.remote import RoomListener
    events = _tagged(room, 3)
    plain = room.create_catalogue(name="plain", author="me", events=[e.uuid for e in events])
    read_taken, release = threading.Event(), threading.Event()
    provider.attach_room("r", _PausingRoom(room, read_taken, release))
    catalog = next(c for c in provider.catalogs() if c.uuid == plain.uuid)
    provider.events(catalog)
    assert read_taken.wait(10)
    if where == "here":
        provider.add_event(catalog, CatalogEvent(uuid="late", start=T0 - HOUR, stop=T0))
        late = "late"
    else:
        late = room.create_event(start=T0 - HOUR, stop=T0, author="them").uuid
        room.catalogue(plain.uuid).add_events([late])
        RoomListener(provider, "r").events_added(plain.uuid, [late])
    release.set()
    qtbot.waitUntil(lambda: not provider.is_loading(catalog), timeout=5000)
    qtbot.waitUntil(lambda: late in [e.uuid for e in provider.events(catalog)], timeout=5000)
    assert [e.uuid for e in provider.events(catalog)].count(late) == 1
