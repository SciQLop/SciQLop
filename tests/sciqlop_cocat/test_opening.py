"""Projects are opened in a thread: a big one takes a second, during which SciQLop was frozen. What the
person does meanwhile (sign out, leave, open it again, close SciQLop) must hold."""
import asyncio
import threading

import cocat_rs
import pytest

from SciQLop.plugins.sciqlop_cocat import provider as provider_module

from .test_provider_rooms import ROOMS, FakeSession, RecordingRoom, make_provider, project_actions, run  # noqa: F401

TIMEOUT_S = 5


class SlowDisk:
    """Opening waits for `gate`; says from which threads, and which projects are open now."""

    def __init__(self):
        self.gate, self.started = threading.Event(), threading.Event()
        self.threads, self.opened, self.open_now, self.most_at_once = [], [], [], {}

    def open(self, folder, room_id):
        self.threads.append(threading.current_thread())
        self.opened.append(room_id)
        self.open_now.append(room_id)
        self.most_at_once[room_id] = max(self.most_at_once.get(room_id, 0), self.open_now.count(room_id))
        self.started.set()
        assert self.gate.wait(TIMEOUT_S), "nobody let the project open: is the window's thread waiting for it?"
        return Tracked(cocat_rs.Project.open(folder, room_id), room_id, self)


class Tracked(RecordingRoom):
    def __init__(self, room, room_id, disk):
        super().__init__(room)
        self._id, self._disk = room_id, disk

    def close(self):
        self._room.close()
        if self._id in self._disk.open_now:
            self._disk.open_now.remove(self._id)


@pytest.fixture
def disk(monkeypatch):
    slow = SlowDisk()
    monkeypatch.setattr(provider_module, "open_room", slow.open)
    yield slow
    slow.gate.set()


async def until(condition):
    async with asyncio.timeout(TIMEOUT_S):
        while not condition():
            await asyncio.sleep(0.005)


async def opening(p, disk):
    """A connection stopped while its first project opens."""
    connecting = asyncio.ensure_future(p.connect())
    await until(disk.started.is_set)
    return connecting


def test_the_window_goes_on_while_a_project_opens(make_provider, disk):
    p = make_provider(FakeSession(rooms=ROOMS))

    async def scenario():
        connecting = await opening(p, disk)
        assert p.project_state("a") == "opening"
        assert "Opening" in p.node_tooltip("folder", ["a"])
        assert not {"Join", "Leave"} & {a.name for a in project_actions(p, ["a"])}
        disk.gate.set()
        await connecting
    run(scenario())
    assert threading.main_thread() not in disk.threads
    assert sorted(p._rooms) == ["a", "b"] and p.project_state("a") != "opening"


def test_a_project_asked_for_twice_is_opened_once(make_provider, disk):
    p = make_provider(FakeSession(rooms=ROOMS))

    async def scenario():
        connecting = await opening(p, disk)
        again = asyncio.ensure_future(p.join_room("a"))
        await asyncio.sleep(0.02)
        disk.gate.set()
        await asyncio.gather(connecting, again)
    run(scenario())
    assert sorted(disk.opened) == ["a", "b"]


def test_signing_out_while_a_project_opens_shows_none(make_provider, disk):
    p = make_provider(FakeSession(rooms=ROOMS))

    async def scenario():
        connecting = await opening(p, disk)
        p.disconnect()
        disk.gate.set()
        await connecting
    run(scenario())
    assert p._rooms == {} and disk.open_now == [] and p.catalogs() == []


def test_a_project_left_while_it_opens_stays_left(make_provider, disk):
    p = make_provider(FakeSession(rooms=ROOMS))

    async def scenario():
        connecting = await opening(p, disk)
        p.leave_room("a")
        disk.gate.set()
        await connecting
    run(scenario())
    assert sorted(p._rooms) == ["b"] and disk.open_now == ["b"]


def test_a_project_left_then_joined_while_it_opens_is_never_open_twice(make_provider, disk):
    """Two readers of one cache file would cut each other's records."""
    p = make_provider(FakeSession(rooms=ROOMS))

    async def scenario():
        connecting = await opening(p, disk)
        p.leave_room("a")
        again = asyncio.ensure_future(p.join_room("a"))
        await asyncio.sleep(0.02)
        disk.gate.set()
        await asyncio.gather(connecting, again)
    run(scenario())
    assert disk.most_at_once["a"] == 1 and sorted(p._rooms) == ["a", "b"]


def test_sciqlop_closing_while_a_project_opens_waits_for_it(make_provider, disk):
    """Its cache must not be given to another window while a thread still reads it."""
    p = make_provider(FakeSession(rooms=ROOMS))
    p._start_discussions = lambda: None

    async def scenario():
        p._starting = await opening(p, disk)
        closing = asyncio.ensure_future(p.close())
        await asyncio.sleep(0.02)
        assert not closing.done()
        disk.gate.set()
        await closing
    run(scenario())
    assert p._rooms == {} and disk.open_now == []
