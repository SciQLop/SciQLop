"""Signing in to CoCat and connecting, as the person sees it.

The sign-in only gets a token. Connecting (listing and opening the projects) is a separate step that
can fail or still be running. The person never needs to see that split: no "Connect", a "Connecting…"
while it runs, and after a failure a "Try again", a note saying what happened, and a retry by itself.
"""
import asyncio

import cocat_rs
import pytest

from SciQLop.components.catalogs.backend.provider import Section
from SciQLop.plugins.sciqlop_cocat import provider as provider_module
from SciQLop.plugins.sciqlop_cocat.sections import CONNECTING_NOTE, NOTHING_SHARED_NOTE, UNREACHABLE_NOTE

from .test_provider_rooms import ROOMS, FakeSession, make_provider, opened, run  # noqa: F401

SIGNED_IN_FAILED = ["Try again", "Sign out", "Open CoCat in browser"]


def _names(p):
    return [a.name for a in p.actions()]


@pytest.fixture
def failed_boxes(monkeypatch):
    shown = []
    monkeypatch.setattr(provider_module, "open_url", lambda url: None)
    monkeypatch.setattr(provider_module, "show_sign_in_failed_box",
                        lambda reason, start_again: shown.append((reason, start_again)))
    return shown


def test_while_connecting_the_menu_says_connecting_and_cannot_be_clicked(make_provider):
    session = FakeSession(rooms=ROOMS)
    p = make_provider(session)
    during = {}
    listed = session.projects

    async def slow_projects():
        during["actions"] = [(a.name, a.enabled) for a in p.actions()]
        during["note"] = p.section_note(Section.MINE)
        return await listed()

    session.projects = slow_projects
    assert run(p.connect()) is True
    assert during["actions"][0] == ("Connecting…", False)
    assert during["note"] == CONNECTING_NOTE
    assert "Connect" not in _names(p) and p.section_note(Section.MINE) is None


def test_a_failed_connect_offers_try_again_and_retries_by_itself(make_provider):
    session = FakeSession(rooms=ROOMS)
    session.reachable = False
    p = make_provider(session)
    errors = []
    p.error_occurred.connect(errors.append)
    assert run(p.connect()) is False
    assert _names(p) == SIGNED_IN_FAILED
    assert p._retry_timer.isActive()
    assert p.section_note(Section.MINE) == UNREACHABLE_NOTE
    assert len(errors) == 1 and "tries again" in errors[0]

    assert run(p.connect()) is False
    assert len(errors) == 1  # the retries do not repeat it

    session.reachable = True
    assert run(p.connect()) is True
    assert not p._retry_timer.isActive() and p.section_note(Section.MINE) is None
    assert "Try again" not in _names(p)


def test_signing_out_stops_the_retries(make_provider):
    session = FakeSession(rooms=ROOMS)
    session.reachable = False
    p = make_provider(session)
    run(p.connect())
    run(p.sign_out())
    assert not p._retry_timer.isActive() and _names(p) == ["Sign in…", "Open CoCat in browser"]


def test_a_retry_while_connecting_does_not_start_a_second_one(make_provider):
    session = FakeSession(rooms=ROOMS)
    p = make_provider(session)
    listed, calls = session.projects, []

    async def slow_projects():
        calls.append(1)
        await asyncio.sleep(0.05)
        return await listed()

    session.projects = slow_projects

    async def both():
        return await asyncio.gather(p.connect(), p.connect())

    assert run(both()) == [True, False]
    assert calls == [1]


@pytest.mark.parametrize("failure", [cocat_rs.NotSignedIn("The sign-in expired."),
                                     cocat_rs.ServerError("the server answered 502 Bad Gateway")])
def test_a_sign_in_that_does_not_finish_says_so_and_offers_to_start_again(make_provider, failed_boxes, failure):
    session = FakeSession(signed_in=False, rooms=ROOMS)
    p = make_provider(session)
    errors = []
    p.error_occurred.connect(errors.append)

    async def failing_sign_in():
        sign_in = await FakeSession.start_sign_in(session)
        sign_in.wait = lambda: (_ for _ in ()).throw(failure)
        return sign_in

    session.start_sign_in = failing_sign_in
    assert run(p.sign_in()) is False
    [(reason, start_again)] = failed_boxes
    assert str(failure) in reason and errors == [f"The sign-in to CoCat did not finish: {failure}"]
    assert callable(start_again)


def test_a_cancelled_sign_in_says_nothing(make_provider, failed_boxes, monkeypatch):
    session = FakeSession(signed_in=False, rooms=ROOMS, sign_in_answer="cancelled")
    p = make_provider(session)
    real_box = provider_module.show_sign_in_box

    def box_closed_by_cancel(sign_in):
        from PySide6.QtCore import QCoreApplication, QEvent
        box = real_box(sign_in)
        box.reject()  # Cancel: the box deletes itself, before the wait for the browser ends
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        return box

    monkeypatch.setattr(provider_module, "show_sign_in_box", box_closed_by_cancel)
    errors = []
    p.error_occurred.connect(errors.append)
    assert run(p.sign_in()) is False
    assert errors == [] and failed_boxes == []


def test_the_sign_in_box_says_an_account_is_needed_and_a_mail_comes(qapp):
    session = FakeSession(signed_in=False)
    sign_in = run(session.start_sign_in())
    box = provider_module.show_sign_in_box(sign_in)
    try:
        text = box.text()
        assert sign_in.code in text and "free" in text and "account" in text and "mail" in text
    finally:
        box.done(0)


def test_the_sign_in_failed_box_starts_again(qapp):
    started = []
    box = provider_module.show_sign_in_failed_box("The sign-in expired.", lambda: started.append("again"))
    try:
        assert "The sign-in expired." in box.text()
        next(b for b in box.buttons() if b.text() == "Start again").click()
        assert started == ["again"]
    finally:
        box.done(0)


def test_shared_stays_with_a_note_when_nothing_is_shared_yet(make_provider):
    p = make_provider(FakeSession(rooms=[cocat_rs.ProjectInfo("a", "My catalogues", "owner", personal=True)]))
    assert run(p.connect())
    assert p.section_note(Section.SHARED) == NOTHING_SHARED_NOTE
    p_with_shared = make_provider(FakeSession(rooms=ROOMS))
    assert run(p_with_shared.connect())
    assert p_with_shared.section_note(Section.SHARED) is None


def _menu_on_note(view, provider, text):
    from SciQLop.components.catalogs.ui.catalog_tree import _Kind
    model = view._tree_model
    [note] = [n for section in model._root.children for n in section.children
              if n.kind == _Kind.NOTE and n.provider is provider and n.name == text]
    menu = view._build_tree_context_menu(view._proxy_model.mapFromSource(model.createIndex(note.row(), 0, note)))
    return [a.text() for a in menu.actions()] if menu is not None else []


def test_the_sign_in_note_has_the_sign_in_menu(make_provider, qtbot):
    from SciQLop.components.catalogs.ui.catalog_browser import CatalogBrowser
    from SciQLop.plugins.sciqlop_cocat.sections import SIGN_IN_NOTE
    p = make_provider(FakeSession(signed_in=False, rooms=ROOMS))
    view = CatalogBrowser()
    qtbot.addWidget(view)
    run(p.show_signed_out())
    assert "Sign in…" in _menu_on_note(view, p, SIGN_IN_NOTE)


def test_a_double_click_on_the_signed_out_note_signs_in(make_provider, qtbot, monkeypatch):
    from SciQLop.components.catalogs.ui.catalog_browser import CatalogBrowser
    from SciQLop.components.catalogs.ui.catalog_tree import _Kind
    p = make_provider(FakeSession(signed_in=False, rooms=ROOMS))
    asked = []
    monkeypatch.setattr(p, "start_sign_in", lambda: asked.append(True))
    view = CatalogBrowser()
    qtbot.addWidget(view)
    run(p.show_signed_out())
    model = view._tree_model
    notes = [n for section in model._root.children for n in section.children if n.kind == _Kind.NOTE and n.provider is p]
    for note in notes:
        view._on_tree_double_clicked(view._proxy_model.mapFromSource(model.createIndex(note.row(), 0, note)))
    assert len(notes) == 2 and len(asked) == 2


def test_the_nothing_shared_note_offers_a_new_project(make_provider, qtbot):
    from SciQLop.components.catalogs.ui.catalog_browser import CatalogBrowser
    from SciQLop.plugins.sciqlop_cocat.sections import NOTHING_SHARED_NOTE
    p = make_provider(FakeSession(rooms=[cocat_rs.ProjectInfo("a", "My catalogues", "owner", personal=True)]))
    view = CatalogBrowser()
    qtbot.addWidget(view)
    run(p.connect())
    assert "New" in _menu_on_note(view, p, NOTHING_SHARED_NOTE)
