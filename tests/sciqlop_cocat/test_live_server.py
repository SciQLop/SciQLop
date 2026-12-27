"""Two providers sync through a real local cocat-server.

Run with: COCAT_SERVER=<path to a cocat-server binary> uv run pytest -m live tests/sciqlop_cocat
"""
import asyncio
import json
import os
import socket
import subprocess
import threading
import time
import urllib.parse
import urllib.request
import uuid

import cocat_rs
import pytest
from PySide6.QtCore import QCoreApplication

from SciQLop.components.catalogs import CatalogEvent, CatalogRegistry
from SciQLop.plugins.sciqlop_cocat.provider import CocatRsProvider
from SciQLop.plugins.sciqlop_cocat.session import Session
from .conftest import HOUR, T0
from SciQLop.plugins.sciqlop_cocat.merging import Choice, Decision, Kind
from .test_tscat_first_start import Tscat

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(not os.environ.get("COCAT_SERVER"), reason="COCAT_SERVER is not set"),
]

EMAIL = "scientist@example.org"
COLLEAGUE = "colleague@example.org"  # an editor of the owner's project
PASSWORD = "quartz-magnetopause-1987"  # the server refuses guessable passwords


def _signed_in(url: str, email: str = EMAIL) -> Session:
    """A password sign-in: it lasts while Python runs, and nothing goes to the keyring."""
    client = cocat_rs.Client(url)
    client.login(email, PASSWORD)
    return Session(url, client)


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _wait_for_port(port: int, timeout: float = 15.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                return
        except OSError:
            time.sleep(0.02)
    raise TimeoutError(f"cocat-server did not listen on {port}")


@pytest.fixture
def server(tmp_path):
    binary = os.environ["COCAT_SERVER"]
    database = str(tmp_path / "cocat.db")
    updates = tmp_path / "updates"
    updates.mkdir()
    room_id = str(uuid.uuid4())

    def run(*arguments):
        subprocess.run([binary, *arguments, "--db_path", database], check=True, capture_output=True)

    run("create-user", "--email", EMAIL, "--password", PASSWORD)
    run("create-room", "--owner", EMAIL, "--room-id", room_id, "--name", "Personal")
    run("create-user", "--email", COLLEAGUE, "--password", PASSWORD)
    run("add-user-to-room", "--email", COLLEAGUE, "--room_id", room_id, "--role", "editor")
    run("set-curator", "--email", EMAIL)
    port = _free_port()
    process = subprocess.Popen(
        [binary, "serve", "--host", "127.0.0.1", "--port", str(port),
         "--update_dir", str(updates), "--db_path", database],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        _wait_for_port(port)
        yield f"http://127.0.0.1:{port}", room_id
    finally:
        process.terminate()
        process.wait(timeout=15)


async def _until(condition, timeout: float = 10.0) -> None:
    deadline = time.monotonic() + timeout
    while not condition():
        if time.monotonic() > deadline:
            raise TimeoutError("condition not met in time")
        QCoreApplication.processEvents()  # events read in a worker arrive through Qt
        await asyncio.sleep(0.05)


def _named(provider, name):
    return next((c for c in provider.catalogs() if c.name == name), None)


def test_two_providers_see_each_other(qapp, server, tmp_path):
    url, room_id = server
    providers = [CocatRsProvider(author=EMAIL, session=_signed_in(url),
                                 cache_dir=tmp_path / name) for name in ("a", "b")]
    a, b = providers

    async def scenario():
        for p in providers:
            assert await p.connect()
            await p.join_room(room_id)
        await _until(lambda: all(p.room_status(room_id) == "synced" for p in providers))

        mine = a.create_catalog("shared", [room_id])
        a.add_event(mine, CatalogEvent(uuid=str(uuid.uuid4()), start=T0, stop=T0 + HOUR))
        await _until(lambda: _named(b, "shared") is not None and len(b.events(_named(b, "shared"))) == 1)

        a.events(mine)[0].stop = T0 + 3 * HOUR
        a.flush_ranges()
        await _until(lambda: b.events(_named(b, "shared"))[0].stop == T0 + 3 * HOUR)

        b.rename_catalog(_named(b, "shared"), "renamed")
        await _until(lambda: mine.name == "renamed")

        for p in providers:
            await p.close()

    try:
        asyncio.run(scenario())
    finally:
        for p in providers:
            CatalogRegistry.instance()._forget_for_tests(p)


def test_joining_a_room_shows_what_the_server_already_holds(qapp, server, tmp_path):
    url, room_id = server
    seed = CocatRsProvider(author=EMAIL, session=_signed_in(url),
                           cache_dir=tmp_path / "seed")
    late = CocatRsProvider(author=EMAIL, session=_signed_in(url),
                           cache_dir=tmp_path / "late")

    async def scenario():
        assert await seed.connect()
        await seed.join_room(room_id)
        await _until(lambda: seed.room_status(room_id) == "synced")
        catalog = seed.create_catalog("already there", [room_id])
        seed.add_event(catalog, CatalogEvent(uuid=str(uuid.uuid4()), start=T0, stop=T0 + HOUR))
        await asyncio.sleep(0.5)
        await seed.close()

        assert await late.connect()
        await late.join_room(room_id)
        await _until(lambda: _named(late, "already there") is not None
                     and len(late.events(_named(late, "already there"))) == 1)
        await late.close()

    try:
        asyncio.run(scenario())
    finally:
        for p in (seed, late):
            CatalogRegistry.instance()._forget_for_tests(p)


def test_a_new_project_can_be_shared_by_link(qapp, server, tmp_path):
    from SciQLop.plugins.sciqlop_cocat.sharing import ProjectSharing
    url, _ = server
    session = _signed_in(url)
    provider = CocatRsProvider(author=EMAIL, session=session, cache_dir=tmp_path / "cache")

    async def scenario():
        assert await provider.connect()
        info = await provider.create_project("Shared from SciQLop")
        assert info is not None and info.role == "owner"
        await _until(lambda: provider.room_status(info.id) == "synced")
        sharing = ProjectSharing(session, info.id)
        state = await sharing.load()
        assert state.can_manage and [(m["email"], m["role"]) for m in state.members] == [(EMAIL, "owner")]
        created = await sharing.invite("viewer", "")
        assert "/ui/invitation#" in created["link"]
        [invitation] = (await sharing.load()).invitations
        await sharing.revoke(invitation["id"])
        assert (await sharing.load()).invitations == []
        assert state.editors_can_share is True
        await sharing.set_editors_can_share(False)
        assert (await sharing.load()).editors_can_share is False
        await provider.close()

    asyncio.run(scenario())


@pytest.fixture
def no_keyring():
    """cocat-rs then keeps the browser sign-in in memory, away from the real keyring."""
    import keyring
    import keyring.backends.fail
    previous = keyring.get_keyring()
    keyring.set_keyring(keyring.backends.fail.Keyring())
    yield
    keyring.set_keyring(previous)


def _allow_in_browser(url: str, code: str) -> None:
    cookie = cocat_rs.raw.login(url, EMAIL, PASSWORD)
    form = urllib.parse.urlencode({"code": code, "decision": "allow"}).encode()
    request = urllib.request.Request(f"{url}/ui/connect", data=form,
                                     headers={"Cookie": f"fastapiusersauth={cookie}"})
    with urllib.request.urlopen(request) as response:
        assert b"is signed in" in response.read()


def test_signing_in_through_the_browser_connects_as_the_account(qapp, server, tmp_path, no_keyring,
                                                                monkeypatch):
    from SciQLop.plugins.sciqlop_cocat import provider as provider_module
    url, room_id = server
    session = Session(url)
    provider = CocatRsProvider(session=session, cache_dir=tmp_path / "cache")
    monkeypatch.setattr(provider_module, "open_url",
                        lambda link: _allow_in_browser(url, urllib.parse.parse_qs(
                            urllib.parse.urlparse(link).query)["code"][0]))

    async def scenario():
        assert not session.signed_in
        assert await provider.sign_in()
        assert room_id in provider._room_infos
        assert provider._author == EMAIL
        await provider.sign_out()
        assert not session.signed_in

    try:
        with pytest.warns(UserWarning, match="no keyring"):
            asyncio.run(scenario())
    finally:
        CatalogRegistry.instance()._forget_for_tests(provider)


def test_an_editor_demoted_while_joined_can_no_longer_edit(qapp, server, tmp_path):
    from SciQLop.components.catalogs import Capability
    url, room_id = server
    owner = _signed_in(url)
    colleague = CocatRsProvider(session=_signed_in(url, COLLEAGUE), cache_dir=tmp_path / "colleague")

    async def scenario():
        assert await colleague.connect()
        await colleague.join_room(room_id)
        await _until(lambda: colleague.room_status(room_id) == "synced")
        catalog = colleague.create_catalog("shared", [room_id])
        assert Capability.EDIT_EVENTS in colleague.capabilities(catalog)

        members = await owner.call(cocat_rs.raw.members, room_id)
        [colleague_id] = [m["user_id"] for m in members if m["email"] == COLLEAGUE]
        await owner.call(cocat_rs.raw.set_role, room_id, colleague_id, "viewer")

        await _until(lambda: colleague._roles.get(room_id) == "viewer")
        [catalog] = [c for c in colleague.catalogs() if c.name == "shared"]
        assert colleague.capabilities(catalog) == set()
        [all_events] = [c for c in colleague.catalogs() if c.uuid == "all-events:" + room_id]
        assert colleague.capabilities(all_events) == set()
        assert colleague._session.signed_in
        assert colleague.project_state(room_id) == "read-only"
        await colleague.close()

    try:
        asyncio.run(scenario())
    finally:
        CatalogRegistry.instance()._forget_for_tests(colleague)


def test_a_member_removed_while_joined_loses_the_project_but_stays_signed_in(qapp, server, tmp_path):
    url, room_id = server
    owner = _signed_in(url)
    colleague = CocatRsProvider(session=_signed_in(url, COLLEAGUE), cache_dir=tmp_path / "colleague")
    notices = []
    colleague.notice.connect(notices.append)

    async def scenario():
        assert await colleague.connect()
        await colleague.join_room(room_id)
        await _until(lambda: colleague.room_status(room_id) == "synced")

        members = await owner.call(cocat_rs.raw.members, room_id)
        [colleague_id] = [m["user_id"] for m in members if m["email"] == COLLEAGUE]
        await owner.call(cocat_rs.raw.remove_member, room_id, colleague_id)

        await _until(lambda: room_id not in colleague._room_infos)
        assert colleague._session.signed_in
        assert [c for c in colleague.catalogs() if c.path and c.path[0] == room_id] == []
        assert any("no longer" in e for e in notices)
        await colleague.close()

    try:
        asyncio.run(scenario())
    finally:
        CatalogRegistry.instance()._forget_for_tests(colleague)


def test_a_saved_version_can_be_restored(qapp, server, tmp_path):
    from SciQLop.plugins.sciqlop_cocat.history import ProjectHistory
    url, room_id = server
    session = _signed_in(url)
    provider = CocatRsProvider(session=session, cache_dir=tmp_path / "cache")

    async def scenario():
        assert await provider.connect()
        await _until(lambda: provider.room_status(room_id) == "synced")
        catalog = provider.create_catalog("before", [room_id])
        assert await provider.save_version(room_id, "first draft")
        provider.rename_catalog(catalog, "after")
        await asyncio.to_thread(provider._rooms[room_id].save, 10)

        history = ProjectHistory(session, room_id)
        versions = await history.load()
        [saved] = [v for v in versions if v.name == "first draft"]
        assert saved.who == EMAIL
        await history.restore(saved.id)
        await _until(lambda: catalog.name == "before")
        await provider.close()

    try:
        asyncio.run(scenario())
    finally:
        CatalogRegistry.instance()._forget_for_tests(provider)


def _listed(provider, public_id: str) -> dict:
    return next(row for row in provider._public_views.values() if row["id"] == public_id)


@pytest.mark.parametrize("into_new_project", [True, False])
def test_a_public_catalogue_is_copied(qapp, server, tmp_path, monkeypatch, into_new_project):
    from SciQLop.plugins.sciqlop_cocat import questions
    url, room_id = server
    session = _signed_in(url)
    public_id = cocat_rs.raw.create_public_catalogue(url, session.cookie, "Bow shocks", folder="MMS", key="bow")
    public = cocat_rs.Project.open(str(tmp_path / "curator"), public_id)
    public.connect(url, session.cookie)
    public.wait_synced(10)
    shocks = public.create_catalogue(name="Bow shocks", author=EMAIL)
    shocks.add_events([public.create_event(start="2020-01-01T00:00:00Z", stop="2020-01-01T01:00:00Z",
                                           author=EMAIL)])
    public.save(10)
    public.close()
    provider = CocatRsProvider(session=session, cache_dir=tmp_path / "cache")
    monkeypatch.setattr(questions, "ask_choice",
                        lambda title, label, items: items.index("A new project" if into_new_project else "Personal"))

    async def scenario():
        assert await provider.connect()
        await _until(lambda: provider.room_status(room_id) == "synced")
        await provider.copy_public_catalogue(_listed(provider, public_id))
        copied = lambda: next((c for c in provider.catalogs() if c.name == "Bow shocks" and c.path[0] != "public"), None)
        await _until(lambda: copied() is not None and len(provider.events(copied())) == 1)
        copied = copied()
        assert (copied.path[0] != room_id) == into_new_project
        await provider.close()

    try:
        asyncio.run(scenario())
    finally:
        CatalogRegistry.instance()._forget_for_tests(provider)


def test_a_version_is_viewed_as_it_was(qapp, server, tmp_path):
    from SciQLop.plugins.sciqlop_cocat.history import ProjectHistory
    url, room_id = server
    session = _signed_in(url)
    provider = CocatRsProvider(session=session, cache_dir=tmp_path / "cache")

    async def scenario():
        assert await provider.connect()
        await _until(lambda: provider.room_status(room_id) == "synced")
        catalog = provider.create_catalog("before", [room_id])
        provider.add_event(catalog, CatalogEvent(uuid=str(uuid.uuid4()), start=T0, stop=T0 + HOUR))
        assert await provider.save_version(room_id, "first draft")
        provider.rename_catalog(catalog, "after")
        [saved] = [v for v in await ProjectHistory(session, room_id).load() if v.name == "first draft"]
        await provider.view_version(room_id, saved)
        [past] = provider._versions_provider.catalogs()
        assert past.name == "before" and len(provider._versions_provider.events(past)) == 1
        assert catalog.name == "after"
        await provider.close()

    try:
        asyncio.run(scenario())
    finally:
        CatalogRegistry.instance()._forget_for_tests(provider)
        if provider._versions_provider is not None:
            CatalogRegistry.instance()._forget_for_tests(provider._versions_provider)


def test_local_catalogues_move_into_the_account_at_the_first_sign_in(qapp, server, tmp_path, monkeypatch):
    from SciQLop.plugins.sciqlop_cocat import provider as provider_module
    monkeypatch.setattr(provider_module.questions, "ask_move", lambda names, target: True)
    url, _ = server
    here = CocatRsProvider(author=EMAIL, session=_signed_in(url), cache_dir=tmp_path / "here",
                           local_dir=tmp_path / "local")
    elsewhere = CocatRsProvider(author=EMAIL, session=_signed_in(url), cache_dir=tmp_path / "elsewhere")
    providers = [here, elsewhere]

    async def scenario():
        await here.show_signed_out()
        [local_id] = here._room_infos
        made = here.create_catalog("before sign-in", [local_id, "MMS"])
        here.add_event(made, CatalogEvent(uuid=str(uuid.uuid4()), start=T0, stop=T0 + HOUR))
        assert await here.connect()
        own = here._default_room_id
        assert here._room_infos[own].personal and local_id not in here._room_infos
        assert await elsewhere.connect()
        await _until(lambda: (c := _named(elsewhere, "before sign-in")) is not None and len(elsewhere.events(c)) == 1)
        assert _named(elsewhere, "before sign-in").path == [own, "MMS"]
        for p in providers:
            await p.close()

    try:
        asyncio.run(scenario())
    finally:
        for p in providers:
            CatalogRegistry.instance()._forget_for_tests(p)


def test_a_followed_public_catalogue_follows_the_curator_live(qapp, server, tmp_path):
    url, _ = server
    curator = cocat_rs.Client(url)
    curator.login(EMAIL, PASSWORD)
    public_id = curator.create_public_catalogue("Shocks", "MMS")
    published = curator.open(public_id, cache=tmp_path / "curator")
    shocks = published.create_catalogue(name="Shocks", author=EMAIL)
    published.save(10)
    reader = CocatRsProvider(author=COLLEAGUE, session=_signed_in(url, COLLEAGUE), cache_dir=tmp_path / "reader")

    async def scenario():
        assert await reader.connect()
        catalog = next(c for c in reader.catalogs() if reader._public_room_id(c) == public_id)
        assert reader.events(catalog) == [] and reader.is_loading(catalog)  # opening it starts the download
        await _until(lambda: not reader.is_loading(catalog))
        assert reader.capabilities(catalog) == set()
        event = published.create_event(start=T0, stop=T0 + HOUR, author=EMAIL)
        shocks.add_events([event.uuid])
        published.save(10)
        await _until(lambda: len(reader.events(catalog)) == 1)
        await reader.close()

    try:
        asyncio.run(scenario())
    finally:
        published.close()
        CatalogRegistry.instance()._forget_for_tests(reader)


def test_a_link_into_my_catalogues_reaches_my_other_computer(qapp, server, tmp_path):
    url, room_id = server
    here, there = (CocatRsProvider(author=EMAIL, session=_signed_in(url), cache_dir=tmp_path / name)
                   for name in ("here", "there"))
    providers = [here, there]

    async def scenario():
        assert await here.connect()
        await _until(lambda: here.room_status(room_id) == "synced")
        original = here.create_catalog("shocks", [room_id])
        here.add_event(original, CatalogEvent(uuid=str(uuid.uuid4()), start=T0, stop=T0 + HOUR))
        here.link_into_personal(original)
        assert _named(here, "shocks (from Personal)") is not None
        await asyncio.to_thread(here._rooms[here._links_home()].save, 10)
        assert await there.connect()
        await _until(lambda: (v := _named(there, "shocks (from Personal)")) is not None and len(there.events(v)) == 1,
                     timeout=15)
        for p in providers:
            await p.close()

    try:
        asyncio.run(scenario())
    finally:
        for p in providers:
            CatalogRegistry.instance()._forget_for_tests(p)


LIVE_PUBLIC = ["DONKI CMEs", "jet candidates", 'Bow "shocks" ☀']   # one named like a project catalogue
LIVE_PROJECT = ["jet candidates", "Événements 😀"]


@pytest.mark.parametrize("scope", ["This catalogue", "All events", "Public catalogues"])
def test_every_name_completion_offers_reads_in_its_scope(qapp, qtbot, server, tmp_path, scope):
    """Alexis's case: in Public catalogues, catalogue: offered the project's names, which the server's
    search then refused ("No catalogue is named “jet candidates”"). Each scope completes and checks with
    its own names, the public ones read from the server."""
    from .test_search_in import _scopes
    from .test_search_scopes import _accepted, _answered, _offered
    url, room_id = server
    curator = cocat_rs.Client(url)
    curator.login(EMAIL, PASSWORD)
    for name in LIVE_PUBLIC:
        public_id = curator.create_public_catalogue(name, "MMS")
        published = curator.open(public_id, cache=tmp_path / f"curator-{public_id}")
        listed = published.create_catalogue(name=name, author=EMAIL)
        listed.add_events([published.create_event(start=T0, stop=T0 + HOUR, author=EMAIL)])
        published.save(10)
        published.close()
    provider = CocatRsProvider(author=EMAIL, session=_signed_in(url), cache_dir=tmp_path / "reader")

    async def scenario():  # the Qt waits block the loop: the checks ask the server from worker threads
        assert await provider.connect()
        await _until(lambda: provider.room_status(room_id) == "synced")
        made = [provider.create_catalog(name, [room_id]) for name in LIVE_PROJECT]  # empty: names are enough
        box = provider.event_filter(made[0], None)
        qtbot.addWidget(box.widget())
        box.set_events(provider.events(made[0]))
        if scope != "This catalogue":
            _scopes(box)[scope].click()
        public = scope == "Public catalogues"
        suggestions = _offered(qtbot, box, public, LIVE_PUBLIC if public else LIVE_PROJECT)
        for suggestion in suggestions:
            box.line.setPlainText("catalogue:")
            box.line.moveCursor(box.line.textCursor().MoveOperation.End)
            box.line.complete_now()
            _answered(qtbot, box, _accepted(box, suggestion))
            assert box.line.extraSelections() == [], (scope, suggestion, box.problem.text())
            assert "No catalogue is named" not in box.problem.text(), (scope, suggestion)
            if scope != "This catalogue":
                assert box.count.isVisibleTo(box.widget()), (scope, suggestion, box.problem.text())
        box.dispose()
        await provider.close()

    try:
        asyncio.run(scenario())
    finally:
        CatalogRegistry.instance()._forget_for_tests(provider)


# ---- the server out of reach ----

class _Silent:
    """An address that takes connections and never answers: a server switched off behind a
    proxy, or stuck. Closing it ends the calls still waiting on it."""

    def __init__(self):
        self._listener = socket.create_server(("127.0.0.1", 0))
        self.url = f"http://127.0.0.1:{self._listener.getsockname()[1]}"
        self._held = []
        threading.Thread(target=self._hold, daemon=True).start()

    def _hold(self):
        while True:
            try:
                self._held.append(self._listener.accept()[0])
            except OSError:
                return

    def close(self):
        self._listener.close()
        for connection in self._held:
            connection.close()


@pytest.mark.skipif(not hasattr(cocat_rs, "ServerUnavailable"),
                    reason="this cocat-rs waits for ever on a silent server: no time limit on its calls")
def test_a_start_with_the_server_silent_shows_the_last_session_s_projects(qapp, server, tmp_path):
    url, room_id = server
    session = _signed_in(url)
    silent = _Silent()

    async def scenario():
        before = CocatRsProvider(author=EMAIL, session=session, cache_dir=tmp_path / "cache")
        try:
            assert await before.connect()
            await _until(lambda: before.room_status(room_id) == "synced")
            before.create_catalog("kept", [room_id])
            await asyncio.to_thread(before._rooms[room_id].save, 10)
        finally:
            await before.close()
            CatalogRegistry.instance()._forget_for_tests(before)
        later = CocatRsProvider(author=EMAIL, session=Session(silent.url, session._client),
                                cache_dir=tmp_path / "cache")
        try:
            await asyncio.wait_for(later._start(), 60)
            return later._offline, sorted(c.name for c in later.catalogs() if c.path[:1] == [room_id])
        finally:
            await later.close()
            CatalogRegistry.instance()._forget_for_tests(later)

    try:
        assert asyncio.run(scenario()) == (True, ["All events", "kept"])
    finally:
        silent.close()


# ---- online first, tscat imported signed out, then the sign-in (two projects, one person) ----

def _tscat_text(catalogue: str, event: str, also: str | None = None) -> str:
    """A tscat "Shocks" holding `event` (ends at 01:00), and `also` (ends at 02:00) when given."""
    stops = {event: "2021-03-01T01:00:00", **({also: "2021-03-01T02:00:00"} if also else {})}
    return json.dumps({
        "events": [{"start": "2021-03-01T00:00:00", "stop": stop, "author": "me", "uuid": uuid_,
                    "tags": [], "products": [], "rating": None} for uuid_, stop in stops.items()],
        "catalogues": [{"name": "Shocks", "author": "me", "uuid": catalogue, "tags": [], "predicate": None,
                        "events": list(stops)}],
        "removed": [], "members": {catalogue: list(stops)}})


def _as_the_server_has_it(url, tmp_path, name):
    """What another computer sees: every catalogue of the account's own project, with its event stops."""
    async def read():
        p = CocatRsProvider(author=EMAIL, session=_signed_in(url), cache_dir=tmp_path / name)
        try:
            assert await p.connect()
            own = p._default_room_id
            await _until(lambda: p.room_status(own) == "synced")

            def listed():
                return [c for c in p.catalogs() if c.path[:1] == [own] and c.name != "All events"]

            await _until(listed)
            held = listed()
            for catalog in held:
                p.events(catalog)  # the first call starts the read
            await _until(lambda: not any(p.is_loading(c) for c in held))
            return sorted((c.name, sorted(e.stop.hour for e in p.events(c))) for c in held)
        finally:
            await p.close()
            CatalogRegistry.instance()._forget_for_tests(p)
    return read()


async def _sent(provider) -> None:
    """The account's own project as the server has it: what another computer reads next."""
    await asyncio.to_thread(provider._rooms[provider._default_room_id].save, 10)


def _first_start_signed_out(url, tmp_path, tscat):
    client = cocat_rs.Client(url)
    here = CocatRsProvider(author=EMAIL, session=Session(url, client), cache_dir=tmp_path / "here",
                           local_dir=tmp_path / "local", read_tscat=Tscat(tscat))
    here.errors = []
    here.error_occurred.connect(here.errors.append)
    return here, client


@pytest.fixture
def move_accepted(monkeypatch):
    from SciQLop.plugins.sciqlop_cocat import provider as provider_module
    asked = []
    monkeypatch.setattr(provider_module.questions, "ask_move", lambda names, target: asked.append(target) or True)
    return asked


@pytest.fixture
def conflicts_answer(monkeypatch):
    """Stands for the person in the conflicts window: `choice` for every conflict (None: each one's
    default), or `cancel`. `shown` keeps what each window listed."""
    from SciQLop.plugins.sciqlop_cocat import provider as provider_module

    class Answer:
        choice, name, cancel, shown = None, None, False, []

    def ask(conflicts, here, there, label, parent):
        Answer.shown.append(conflicts)
        if Answer.cancel:
            return None
        return {} if Answer.choice is None else {c.key: Decision(Answer.choice, Answer.name) for c in conflicts}

    Answer.shown = []
    monkeypatch.setattr(provider_module, "ask_conflicts", ask)
    return Answer


def _made_online(url, tmp_path, *names):
    """Catalogues made by hand in the account's own project, one event ending at 02:00 each."""
    async def make():
        online = CocatRsProvider(author=EMAIL, session=_signed_in(url), cache_dir=tmp_path / "online")
        try:
            assert await online.connect()
            own = online._default_room_id
            await _until(lambda: online.room_status(own) == "synced")
            for name in names:
                online.add_event(online.create_catalog(name, [own]),
                                 CatalogEvent(uuid=str(uuid.uuid4()), start=T0, stop=T0 + 2 * HOUR))
            await _sent(online)
        finally:
            await online.close()
            CatalogRegistry.instance()._forget_for_tests(online)
    return make()


def test_tscat_imported_signed_out_joins_the_catalogues_made_online(qapp, server, tmp_path, move_accepted,
                                                                    conflicts_answer):
    url, _ = server
    here, client = _first_start_signed_out(url, tmp_path, _tscat_text(str(uuid.uuid4()), str(uuid.uuid4())))

    async def scenario():
        await _made_online(url, tmp_path, "Online work", "Shocks")
        await here._start()
        client.login(EMAIL, PASSWORD)
        assert await here.connect()
        assert move_accepted == ["My catalogues"] and here.errors == []
        await _sent(here)
        assert [c.name for c in here.catalogs() if c.path == [here._default_room_id]].count("All events") == 1
        await here.close()
        assert await _as_the_server_has_it(url, tmp_path, "elsewhere") == [
            ("Online work", [2]), ("Shocks", [2]), ("Shocks (from this computer)", [1])]

    try:
        asyncio.run(scenario())
    finally:
        CatalogRegistry.instance()._forget_for_tests(here)


def _uploaded_then_changed_online(url, tmp_path, tscat):
    """The tscat catalogues imported into the account earlier, then worked on online."""

    async def upload():
        online = CocatRsProvider(author=EMAIL, session=_signed_in(url), cache_dir=tmp_path / "online",
                                 read_tscat=Tscat(tscat))
        try:
            assert await online.connect()
            own = online._default_room_id
            await _until(lambda: online.room_status(own) == "synced")
            await online.import_tscat_into(own)
            shocks = _named(online, "Shocks")
            online.add_event(shocks, CatalogEvent(uuid=str(uuid.uuid4()), start=T0, stop=T0 + 5 * HOUR))
            online.rename_catalog(shocks, "Shocks, checked")
            online.flush_ranges()
            await _sent(online)
        finally:
            await online.close()
            CatalogRegistry.instance()._forget_for_tests(online)
    return upload()


def test_tscat_uploaded_and_changed_online_is_not_reverted_by_the_move(qapp, server, tmp_path, move_accepted,
                                                                       conflicts_answer):
    url, _ = server
    tscat = _tscat_text(str(uuid.uuid4()), str(uuid.uuid4()))
    here, client = _first_start_signed_out(url, tmp_path, tscat)

    async def scenario():
        await _uploaded_then_changed_online(url, tmp_path, tscat)
        await here._start()
        client.login(EMAIL, PASSWORD)
        assert await here.connect()
        assert move_accepted == ["My catalogues"] and here.errors == []
        await _sent(here)
        await here.close()
        assert await _as_the_server_has_it(url, tmp_path, "elsewhere") == [("Shocks, checked", [1, 5])]

    try:
        asyncio.run(scenario())
    finally:
        CatalogRegistry.instance()._forget_for_tests(here)


def test_tscat_imported_signed_in_on_another_computer_keeps_the_online_changes(qapp, server, tmp_path,
                                                                                conflicts_answer):
    url, _ = server
    tscat = _tscat_text(str(uuid.uuid4()), str(uuid.uuid4()))
    here = CocatRsProvider(author=EMAIL, session=_signed_in(url), cache_dir=tmp_path / "here",
                           local_dir=tmp_path / "local", read_tscat=Tscat(tscat))

    async def scenario():
        await _uploaded_then_changed_online(url, tmp_path, tscat)
        await here._start()
        await _sent(here)
        await here.close()
        assert [c.kind for c in conflicts_answer.shown[0]] == [Kind.SAME_UUID]  # asked, the default kept
        assert await _as_the_server_has_it(url, tmp_path, "elsewhere") == [("Shocks, checked", [1, 5])]

    try:
        asyncio.run(scenario())
    finally:
        CatalogRegistry.instance()._forget_for_tests(here)


def test_the_move_question_is_the_only_window_and_sits_on_the_main_window(qapp, qtbot, server, tmp_path):
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QMainWindow, QMessageBox
    from tests.helpers import windows_shown_while
    url, _ = server
    main = QMainWindow()
    qtbot.addWidget(main)
    main.show()
    main.activateWindow()
    qtbot.waitUntil(lambda: qapp.activeWindow() is main)
    here, client = _first_start_signed_out(url, tmp_path, _tscat_text(str(uuid.uuid4()), str(uuid.uuid4())))
    asked = []

    def answer():
        box = qapp.activeModalWidget()
        if not isinstance(box, QMessageBox):
            return QTimer.singleShot(20, answer)
        asked.append(box.parentWidget())
        next(b for b in box.buttons() if b.text() == "Move").click()

    async def scenario():
        await here._start()
        client.login(EMAIL, PASSWORD)
        QTimer.singleShot(20, answer)
        assert await here.connect()
        await here.close()

    try:
        shown = windows_shown_while(qapp, lambda: asyncio.run(scenario()))
    finally:
        CatalogRegistry.instance()._forget_for_tests(here)
    assert asked == [main] and shown == ["QMessageBox"]
    assert here.errors == []


# ---- the person settles the catalogues both sides hold ----

def _moved_at_sign_in(url, tmp_path, tscat, before):
    """`before` happens online; then a first start signed out imports `tscat`, and the sign-in moves it."""
    here, client = _first_start_signed_out(url, tmp_path, tscat)

    async def scenario():
        try:
            await before
            await here._start()
            client.login(EMAIL, PASSWORD)
            assert await here.connect()
            await _sent(here)
            await here.close()
            return here
        finally:
            CatalogRegistry.instance()._forget_for_tests(here)
    return asyncio.run(scenario())


@pytest.mark.parametrize("choice, expected", [
    (Choice.TARGET, [("Shocks, checked", [1, 5])]),
    (Choice.SOURCE, [("Shocks", [1, 2])]),
    (Choice.BOTH, [("Shocks (from this computer)", [1, 2]), ("Shocks, checked", [1, 5])]),
])
def test_a_catalogue_changed_on_both_sides_ends_as_chosen(qapp, server, tmp_path, move_accepted, conflicts_answer,
                                                         choice, expected):
    url, _ = server
    catalogue, event = str(uuid.uuid4()), str(uuid.uuid4())
    conflicts_answer.choice = choice
    here = _moved_at_sign_in(url, tmp_path, _tscat_text(catalogue, event, also=str(uuid.uuid4())),
                             _uploaded_then_changed_online(url, tmp_path, _tscat_text(catalogue, event)))
    [[conflict]] = conflicts_answer.shown
    assert (conflict.kind, conflict.source.name, conflict.target.name) == (Kind.SAME_UUID, "Shocks", "Shocks, checked")
    assert (conflict.source.only_here, conflict.target.only_here, conflict.target.changed_exact) == (1, 1, True)
    assert here.errors == []
    assert asyncio.run(_as_the_server_has_it(url, tmp_path, "elsewhere")) == expected


@pytest.mark.parametrize("choice, expected", [
    (Choice.TARGET, [("Shocks", [2])]),
    (Choice.SOURCE, [("Shocks", [1])]),  # the account's went to its trash
    (Choice.BOTH, [("Shocks", [2]), ("Shocks (from this computer)", [1])]),
])
def test_two_catalogues_of_one_name_end_as_chosen(qapp, server, tmp_path, move_accepted, conflicts_answer,
                                                  choice, expected):
    url, _ = server
    conflicts_answer.choice = choice
    here = _moved_at_sign_in(url, tmp_path, _tscat_text(str(uuid.uuid4()), str(uuid.uuid4())),
                             _made_online(url, tmp_path, "Shocks"))
    assert [c.kind for c in conflicts_answer.shown[0]] == [Kind.SAME_NAME] and here.errors == []
    assert asyncio.run(_as_the_server_has_it(url, tmp_path, "elsewhere")) == expected


def test_both_kept_under_the_name_typed(qapp, server, tmp_path, move_accepted, conflicts_answer):
    url, _ = server
    conflicts_answer.choice, conflicts_answer.name = Choice.BOTH, "Shocks, laptop"
    here = _moved_at_sign_in(url, tmp_path, _tscat_text(str(uuid.uuid4()), str(uuid.uuid4())),
                             _made_online(url, tmp_path, "Shocks"))
    assert here.errors == []
    assert asyncio.run(_as_the_server_has_it(url, tmp_path, "elsewhere")) == [("Shocks", [2]), ("Shocks, laptop", [1])]


def test_cancelling_the_choice_moves_nothing_and_asks_again_later(qapp, server, tmp_path, move_accepted,
                                                                  conflicts_answer):
    url, _ = server
    catalogue, event = str(uuid.uuid4()), str(uuid.uuid4())
    conflicts_answer.cancel = True
    here = _moved_at_sign_in(url, tmp_path, _tscat_text(catalogue, event, also=str(uuid.uuid4())),
                             _uploaded_then_changed_online(url, tmp_path, _tscat_text(catalogue, event)))
    assert asyncio.run(_as_the_server_has_it(url, tmp_path, "elsewhere")) == [("Shocks, checked", [1, 5])]
    assert [i.name for i in here._local.projects] == ["My catalogues"] and not here._local.move_offered
    assert here.errors == []


def test_the_conflicts_window_follows_the_move_question_on_the_main_window(qapp, qtbot, server, tmp_path):
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QLineEdit, QMainWindow, QMessageBox, QPushButton, QRadioButton
    from SciQLop.plugins.sciqlop_cocat.conflicts_dialog import ConflictsDialog
    from tests.helpers import windows_shown_while
    url, _ = server
    main = QMainWindow()
    qtbot.addWidget(main)
    main.show()
    main.activateWindow()
    qtbot.waitUntil(lambda: qapp.activeWindow() is main)
    catalogue, event = str(uuid.uuid4()), str(uuid.uuid4())
    parents = []

    def answer():
        window = qapp.activeModalWidget()
        if isinstance(window, QMessageBox):
            parents.append(window.parentWidget())
            next(b for b in window.buttons() if b.text() == "Move").click()
        elif isinstance(window, ConflictsDialog):
            parents.append(window.parentWidget())
            next(b for b in window.findChildren(QRadioButton) if b.text().startswith("Keep both")).click()
            window.findChild(QLineEdit).setText("Shocks, laptop")
            return next(b for b in window.findChildren(QPushButton) if b.text() == "Bring in").click()
        QTimer.singleShot(20, answer)

    def run_it():
        QTimer.singleShot(20, answer)
        return _moved_at_sign_in(url, tmp_path, _tscat_text(catalogue, event, also=str(uuid.uuid4())),
                                 _uploaded_then_changed_online(url, tmp_path, _tscat_text(catalogue, event)))

    shown = windows_shown_while(qapp, run_it)
    assert shown == ["QMessageBox", "ConflictsDialog"] and parents == [main, main]
    assert asyncio.run(_as_the_server_has_it(url, tmp_path, "elsewhere")) == [
        ("Shocks, checked", [1, 5]), ("Shocks, laptop", [1, 2])]
