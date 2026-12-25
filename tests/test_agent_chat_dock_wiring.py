"""The slimmed chat header, the relocated controls and the info strip.

The dock keeps four controls in its header; model, effort, activity verbosity,
write-actions and export moved into the settings popup, and session usage is
reported by a strip under the input.
"""
import asyncio
import os
import pytest

from .fixtures import qapp_cls, sciqlop_resources  # noqa: F401 — fixtures

_FAKE = "FakeAgent"


class _FakeBackend:
    display_name = _FAKE
    model_choices = [("Fast", "fast"), ("Smart", "smart")]
    supports_sessions = False

    def __init__(self, ctx=None):
        self.model = None
        self.effort = "unset"
        self.write_mode = None
        self.snapshot = None

    async def usage_snapshot(self):
        return self.snapshot

    def effort_values(self):
        return ("low", "high") if self.model == "smart" else ()

    async def set_effort(self, effort):
        self.effort = effort

    async def set_model(self, model):
        self.model = model

    def set_write_mode(self, mode):
        self.write_mode = mode

    async def list_slash_commands(self):
        return []

    def list_sessions(self):
        return []

    def load_session(self, session_id, image_tempdir):
        return []

    async def reset(self):
        pass

    async def cancel(self):
        pass

    async def resume(self, session_id):
        pass

    def current_session_id(self):
        return None

    def ask(self, prompt, image_paths=None):
        raise NotImplementedError


def _settle(qtbot):
    """Let the dock's spawned tasks run — qasync steps them from the Qt loop.

    A short pump, not a drain: some tests assert on a task still in flight. Assert on an outcome
    with `qtbot.waitUntil` instead — a slow CI runner may not step a task within 20 ms."""
    qtbot.wait(20)


@pytest.fixture
def dock(qtbot, sciqlop_resources, monkeypatch):
    """A chat dock bound to a fake backend.

    Both the registry and the persisted chat settings are global, so each is
    restored on teardown — the dock writes effort and verbosity as the tests
    drive it.
    """
    from SciQLop.components.agents import model_capabilities
    from SciQLop.components.agents.chat_dock import AgentChatDock
    from SciQLop.components.agents.registry import (
        register_agent_backend, unregister_agent_backend)
    from SciQLop.components.agents.settings import AgentChatSettings

    async def _no_network():
        return None

    monkeypatch.setattr(model_capabilities, "ensure_registry_fresh", _no_network)
    saved = AgentChatSettings()
    restore = (dict(saved.effort), saved.tool_verbosity)
    register_agent_backend(_FakeBackend)
    # qasync marks its loop "running" only inside exec()/run_until_complete(),
    # which no test enters, while Qt still steps the dock's Tasks on every
    # event pump. Python 3.14 refuses such a step ("is not the running loop"),
    # so mirror qasync for the test's lifetime -- scoped, never process-wide
    # (see pitfall-qasync-task-before-exec for the global variant that leaked).
    # Set it current explicitly: any earlier test that used `asyncio.run`
    # left the main thread with no current loop, and the session-scoped
    # `sciqlop_resources` will not re-set it.
    from SciQLop.core.sciqlop_application import sciqlop_event_loop
    loop = sciqlop_event_loop()
    asyncio.set_event_loop(loop)
    try:
        asyncio.events._set_running_loop(loop)
        widget = AgentChatDock(main_window=None)
        qtbot.addWidget(widget)
        _settle(qtbot)
        yield widget
        widget.close()
        _settle(qtbot)
    finally:
        asyncio.events._set_running_loop(None)
        unregister_agent_backend(_FAKE)
        with AgentChatSettings() as cfg:
            cfg.effort, cfg.tool_verbosity = restore


def _header_widgets(dock):
    header = dock.layout().itemAt(0).layout()
    return [header.itemAt(i).widget() for i in range(header.count())]


def test_header_keeps_only_four_controls_and_the_status_label(dock):
    assert _header_widgets(dock) == [
        dock._reset_btn, dock._backend_combo, dock._sessions_toggle,
        dock._settings_btn, dock._writes_badge, dock._status_label]


def test_writes_badge_is_initialized_even_when_saved_mode_is_none(
    tmp_path, qtbot, sciqlop_resources, monkeypatch
):
    """The badge must show text/style on first paint, not only after a combo change."""
    import SciQLop.components.settings.backend.entry as entry_mod
    from SciQLop.components.agents import model_capabilities
    from SciQLop.components.agents.chat_dock import AgentChatDock
    from SciQLop.components.agents.registry import (
        register_agent_backend, unregister_agent_backend)
    from SciQLop.components.agents.settings import AgentChatSettings, AgentWriteMode

    async def _no_network():
        return None

    monkeypatch.setattr(entry_mod, "SCIQLOP_CONFIG_DIR", str(tmp_path))
    monkeypatch.setattr(model_capabilities, "ensure_registry_fresh", _no_network)
    register_agent_backend(_FakeBackend)
    with AgentChatSettings() as cfg:
        cfg.write_mode = AgentWriteMode.NONE
    try:
        dock = AgentChatDock(main_window=None)
        qtbot.addWidget(dock)
        assert dock._writes_badge.text() == "Read-only"
        assert "#7f8c8d" in dock._writes_badge.styleSheet()
    finally:
        unregister_agent_backend(_FAKE)


def test_relocated_controls_live_in_the_popup(dock):
    popup = dock._settings_popup
    assert dock._model_combo is popup.model_combo
    assert dock._verbosity_combo is popup.verbosity_combo
    assert dock._writes_combo is popup.writes_combo
    # the enable/disable contract still points at live widgets
    assert dock._model_combo in dock._interactive
    assert dock._writes_combo in dock._interactive


def test_no_backend_disables_the_relocated_controls_too(dock):
    dock._set_enabled()
    assert all(w.isEnabled() for w in dock._interactive)
    dock._set_empty("no backends registered")
    assert not any(w.isEnabled() for w in dock._interactive)


def test_verbosity_still_drives_the_settings_from_the_popup(dock):
    from SciQLop.components.agents.settings import AgentChatSettings

    dock._verbosity_combo.setCurrentIndex(2)
    assert AgentChatSettings().tool_verbosity == 3
    dock._verbosity_combo.setCurrentIndex(0)
    assert AgentChatSettings().tool_verbosity == 1


def test_write_mode_combo_reaches_the_backend_and_persists(dock):
    from SciQLop.components.agents.settings import AgentChatSettings, AgentWriteMode

    backend = dock._current_backend()
    combo = dock._writes_combo

    # switch to yolo
    combo.setCurrentIndex(combo.findData(AgentWriteMode.YOLO))
    assert dock._write_mode == AgentWriteMode.YOLO
    assert backend.write_mode == AgentWriteMode.YOLO
    assert AgentChatSettings().write_mode == AgentWriteMode.YOLO
    assert "Auto-approve" in dock._writes_badge.text()
    assert "#e74c3c" in dock._writes_badge.styleSheet()

    # switch to none
    combo.setCurrentIndex(combo.findData(AgentWriteMode.NONE))
    assert dock._write_mode == AgentWriteMode.NONE
    assert backend.write_mode == AgentWriteMode.NONE
    assert AgentChatSettings().write_mode == AgentWriteMode.NONE
    assert dock._writes_badge.text() == "Read-only"
    assert "#7f8c8d" in dock._writes_badge.styleSheet()

    # switch back to confirm
    combo.setCurrentIndex(combo.findData(AgentWriteMode.CONFIRM))
    assert dock._write_mode == AgentWriteMode.CONFIRM
    assert backend.write_mode == AgentWriteMode.CONFIRM
    assert AgentChatSettings().write_mode == AgentWriteMode.CONFIRM
    assert dock._writes_badge.text() == "Asks before changes"
    assert "#f39c12" in dock._writes_badge.styleSheet()


def test_export_still_reaches_the_dock_from_the_popup(dock, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    seen = []
    monkeypatch.setattr(
        QMessageBox, "information",
        staticmethod(lambda *args, **kw: seen.append(args[2])))
    dock._settings_popup.export_requested.emit()
    assert seen == ["Nothing to export yet."]


def test_model_choices_populate_the_popup_combo(dock):
    combo = dock._model_combo
    assert [combo.itemText(i) for i in range(combo.count())] == ["Fast", "Smart"]


def test_effort_is_read_back_only_once_the_model_switch_lands(dock, qtbot):
    """`effort_values()` answers for the model the backend currently holds, so
    the levels must be repopulated *after* `set_model` completes — repopulating
    while the switch is still an unawaited task narrows against the old model."""
    backend, popup = dock._current_backend(), dock._settings_popup
    assert not popup.is_effort_row_visible()   # nothing selected yet

    dock._model_combo.setCurrentIndex(1)       # "Smart"
    _settle(qtbot)
    assert backend.model == "smart"
    assert popup.is_effort_row_visible()
    assert [popup.effort_combo.itemText(i)
            for i in range(popup.effort_combo.count())] == ["Default", "low", "high"]

    dock._model_combo.setCurrentIndex(0)       # "Fast" offers no levels
    _settle(qtbot)
    assert not popup.is_effort_row_visible()


def test_choosing_an_effort_persists_it_tells_the_backend_and_shows(dock, qtbot):
    from SciQLop.components.agents.backend import UsageSnapshot
    from SciQLop.components.agents.settings import AgentChatSettings

    backend = dock._current_backend()
    backend.snapshot = UsageSnapshot(model="smart")
    dock._spawn(dock._usage_refresher.refresh())
    dock._model_combo.setCurrentIndex(1)
    _settle(qtbot)
    assert dock._info_bar.text() == "smart"

    dock._settings_popup.effort_combo.setCurrentIndex(2)   # "high"
    _settle(qtbot)
    assert AgentChatSettings().effort.get(_FAKE) == "high"
    assert backend.effort == "high"
    assert dock._info_bar.text() == "smart · high"


def test_usage_refresh_fills_the_strip(dock, qtbot):
    from SciQLop.components.agents.backend import TokenCounts, UsageSnapshot

    backend = dock._current_backend()
    assert dock._info_bar.text() == ""          # nothing reported on bind

    backend.snapshot = UsageSnapshot(
        model="smart", tokens=TokenCounts(input=1000, output=200),
        context_tokens=50_000, context_max=200_000)
    dock._spawn(dock._usage_refresher.refresh())
    _settle(qtbot)

    text = dock._info_bar.text()
    assert "smart" in text and "1.2k" in text and "25%" in text
    assert not dock._info_bar.isHidden()


def _context_snapshot(tokens):
    from SciQLop.components.agents.backend import ContextCategory, UsageSnapshot

    return UsageSnapshot(
        context_tokens=tokens, context_max=100_000,
        context_categories=(ContextCategory("Tools", tokens),))


def test_an_open_breakdown_popup_follows_the_refresh(dock, qtbot):
    """The ⓘ button refreshes usage, so the popup it was opened from must show
    the new numbers — not the figures it was seeded with."""
    backend = dock._current_backend()
    backend.snapshot = _context_snapshot(1000)
    dock._spawn(dock._usage_refresher.refresh())
    _settle(qtbot)

    dock._show_context_breakdown()
    _settle(qtbot)
    assert dock._breakdown_popup.category_rows == [("Tools", "1.0k")]

    backend.snapshot = _context_snapshot(2000)
    dock._spawn(dock._usage_refresher.refresh())
    _settle(qtbot)
    assert dock._breakdown_popup.category_rows == [("Tools", "2.0k")]
    dock._breakdown_popup.hide()


def test_a_late_capability_refresh_for_an_abandoned_backend_is_dropped(dock, qtbot):
    """`ensure_registry_fresh` can block for ~20s on a cold cache. A switch
    inside that window must not let the old backend's levels land in the single
    shared settings popup."""
    stale = _FakeBackend()
    stale.model = "smart"                      # would offer ("low", "high")
    assert stale is not dock._current_backend()

    dock._spawn(dock._refresh_capabilities_then_effort(stale))
    _settle(qtbot)
    assert not dock._settings_popup.is_effort_row_visible()


def test_binding_a_new_backend_clears_the_previous_effort_row(dock, qtbot):
    """The repopulate is deferred behind `ensure_registry_fresh` (up to ~20s on
    a cold cache) but ⚙ stays reachable, so the row must be emptied on the near
    side of the spawn — otherwise the user can pick a level from backend A and
    have it persisted against backend B."""
    from SciQLop.components.agents.backend import UsageSnapshot

    backend = dock._current_backend()
    backend.model = "smart"                    # offers ("low", "high")
    # a snapshot is what puts the strip on screen at all: `info_segments`
    # renders nothing for a None snapshot, so effort alone would be invisible
    # and the "high" assertion below could not distinguish cleared from empty.
    backend.snapshot = UsageSnapshot(model="smart")
    dock._spawn(dock._usage_refresher.refresh())
    dock._populate_effort(backend)
    dock._settings_popup.effort_combo.setCurrentIndex(2)   # "high"
    _settle(qtbot)
    assert dock._settings_popup.is_effort_row_visible()
    assert dock._info_bar.text() == "smart · high"

    from SciQLop.components.agents.chat_dock import _AgentSession

    other = _AgentSession(backend=_FakeBackend())   # no model → no levels
    dock._bind_to_session(other)
    assert not dock._settings_popup.is_effort_row_visible()   # *before* settling
    assert dock._settings_popup.current_effort() is None
    assert "high" not in dock._info_bar.text()


def test_a_backend_that_cannot_list_sessions_still_activates(dock, qtbot):
    """A CLI-less ACP backend cannot list sessions at bind time — its
    `acp_command()` raises until the CLI is installed. Session listing is
    auxiliary, so it must not abort the bind and swallow the `on_activated`
    hook that offers to install the CLI."""
    from SciQLop.components.agents.chat_dock import _AgentSession

    activated = []

    class _Unlistable(_FakeBackend):
        supports_sessions = True

        def list_sessions(self):
            raise RuntimeError("opencode CLI not found")

        def on_activated(self):
            activated.append(True)

    backend = _Unlistable()
    assert dock._list_sessions(backend) == []
    dock._bind_to_session(_AgentSession(backend=backend))
    assert activated == [True]


def test_closing_the_dock_cancels_its_background_tasks(dock, qtbot):
    """A continuation that resumes after teardown writes to deleted C++ objects
    (RuntimeError from Shiboken, surfacing as an unretrieved task exception)."""
    import asyncio

    # A future nothing ever resolves. `asyncio.sleep` cannot be used here:
    # qasync steps spawned tasks from the Qt loop without asyncio considering a
    # loop "running", so sleep's `get_running_loop()` raises and the task would
    # finish immediately — passing the precondition below for the wrong reason.
    # A bare `yield` is no good either: the Task reschedules it and it completes.
    pending = asyncio.get_event_loop().create_future()

    async def _slow():
        await pending

    task = dock._spawn(_slow())
    _settle(qtbot)
    assert not task.done()

    dock.close()
    _settle(qtbot)
    assert task.cancelled()


def test_a_failing_background_task_is_logged_not_left_unretrieved(
        dock, qtbot, monkeypatch):
    """Nothing awaits a spawned task, so an unconsumed exception would only ever
    appear as a bare "Task exception was never retrieved" at GC time."""
    from SciQLop.components.agents import chat_dock as mod

    seen = []
    monkeypatch.setattr(mod.log, "error", lambda *args: seen.append(args))

    async def _boom():
        raise RuntimeError("backend went away")

    task = dock._spawn(_boom())
    _settle(qtbot)
    assert task.done() and task not in dock._bg_tasks
    assert seen and "backend went away" in repr(seen[0])


def test_a_late_model_switch_for_an_abandoned_backend_is_dropped(dock, qtbot):
    stale = _FakeBackend()

    dock._spawn(dock._apply_model(stale, "smart"))
    _settle(qtbot)
    assert stale.model == "smart"              # the switch still reaches it
    assert not dock._settings_popup.is_effort_row_visible()   # but the UI is untouched


def test_a_restored_effort_is_applied_to_the_backend_not_just_shown(dock, qtbot):
    """Persisted effort lives in the dock's settings, which the backend cannot
    read — so the dock must push the restored level, or the strip advertises a
    level the backend is not running at."""
    from SciQLop.components.agents.settings import AgentChatSettings

    backend = dock._current_backend()
    backend.model = "smart"                    # offers ("low", "high")
    with AgentChatSettings() as cfg:
        cfg.effort = {**cfg.effort, _FAKE: "high"}

    dock._populate_effort(backend)
    _settle(qtbot)
    assert dock._settings_popup.current_effort() == "high"   # shown…
    assert backend.effort == "high"                          # …and actually applied


def test_a_backend_with_no_stored_effort_is_left_at_its_default(dock, qtbot):
    backend = dock._current_backend()
    backend.model = "smart"

    dock._populate_effort(backend)
    _settle(qtbot)
    assert dock._settings_popup.current_effort() is None
    assert backend.effort == "unset"           # never pushed


def test_a_backend_reporting_nothing_clears_the_strip(dock, qtbot):
    from SciQLop.components.agents.backend import TokenCounts, UsageSnapshot

    backend = dock._current_backend()
    backend.snapshot = UsageSnapshot(tokens=TokenCounts(input=10))
    dock._spawn(dock._usage_refresher.refresh())
    _settle(qtbot)
    assert dock._info_bar.text() != ""

    backend.snapshot = None
    dock._spawn(dock._usage_refresher.refresh())
    _settle(qtbot)
    assert dock._info_bar.text() == ""
    assert dock._info_bar.isHidden()


def test_usage_is_refreshed_again_once_the_backend_has_connected(dock, qtbot):
    """`list_slash_commands` is what first connects the SDK client, and a
    backend can only report context once connected. Refreshing only at bind
    races that connection and loses the pre-turn context every time."""
    from SciQLop.components.agents.backend import UsageSnapshot

    backend = dock._current_backend()
    backend.snapshot = None                      # nothing reportable yet

    async def _connect_then_report():
        backend.snapshot = UsageSnapshot(model="smart", context_tokens=34_000,
                                         context_max=500_000)
        return []

    backend.list_slash_commands = _connect_then_report
    dock._info_bar.set_snapshot(None)

    dock._spawn(dock._refresh_completions_then_usage())
    _settle(qtbot)

    assert dock._info_bar.text() == "smart · 7%"


class _AlphaBackend(_FakeBackend):
    """Sorts before FakeAgent, and reports no usage — like Albert in a real
    install, which is what `available_backends()`'s sort actually selects."""
    display_name = "AlphaAgent"
    usage_snapshot = None          # implements none of the usage protocol
    effort_values = None


def _with_two_backends(dock):
    from SciQLop.components.agents.registry import register_agent_backend
    register_agent_backend(_AlphaBackend)
    dock.refresh_backends()


def test_the_last_used_backend_is_restored_rather_than_the_alphabetical_first(
        dock, qtbot):
    """`available_backends()` is sorted, so binding to names[0] always lands on
    whichever backend sorts first — "Albert" in a real install — no matter which
    one the user actually chats with. That backend implements none of the usage
    protocol, so the strip stays blank and looks broken."""
    from SciQLop.components.agents.registry import unregister_agent_backend
    from SciQLop.components.agents.settings import AgentChatSettings

    try:
        with AgentChatSettings() as cfg:
            cfg.last_backend = _FAKE
        _with_two_backends(dock)
        assert dock._backend_combo.itemText(0) == "AlphaAgent"   # sorts first
        assert dock._current == _FAKE                            # remembered wins
        assert dock._backend_combo.currentText() == _FAKE
    finally:
        unregister_agent_backend("AlphaAgent")


def test_choosing_a_backend_records_it_for_next_time(dock, qtbot):
    from SciQLop.components.agents.registry import unregister_agent_backend
    from SciQLop.components.agents.settings import AgentChatSettings

    try:
        with AgentChatSettings() as cfg:
            cfg.last_backend = _FAKE
        _with_two_backends(dock)

        dock._backend_combo.setCurrentIndex(
            dock._backend_combo.findText("AlphaAgent"))
        _settle(qtbot)
        assert AgentChatSettings().last_backend == "AlphaAgent"
    finally:
        unregister_agent_backend("AlphaAgent")


def test_an_unknown_remembered_backend_falls_back_to_the_first(dock, qtbot):
    from SciQLop.components.agents.registry import unregister_agent_backend
    from SciQLop.components.agents.settings import AgentChatSettings

    try:
        with AgentChatSettings() as cfg:
            cfg.last_backend = "UninstalledAgent"
        # cold start: nothing is bound yet, which is when the fallback applies.
        # On a live refresh the active backend is kept instead, so that adding a
        # plugin cannot yank the backend out from under an open conversation.
        dock._current = None
        _with_two_backends(dock)
        assert dock._current == "AlphaAgent"
    finally:
        unregister_agent_backend("AlphaAgent")


def test_loading_an_existing_session_refreshes_the_strip(dock, qtbot):
    """`resume()` drops the client so the next turn reconnects on the resumed
    session — but nothing reconnected or re-read usage afterwards, so the strip
    kept whatever it had from before. Opening a session left it blank."""
    from SciQLop.components.agents.backend import UsageSnapshot

    backend = dock._current_backend()
    backend.supports_sessions = True
    resumed = []

    async def _resume(session_id):
        resumed.append(session_id)
        backend.snapshot = UsageSnapshot(model="resumed", context_tokens=10,
                                         context_max=100)

    backend.resume = _resume
    dock._info_bar.set_snapshot(None)

    dock._on_session_selected("sess-42")
    _settle(qtbot)

    assert resumed == ["sess-42"]
    assert dock._info_bar.text() == "resumed · 10%"


def test_a_failed_resume_still_leaves_the_strip_consistent(dock, qtbot):
    from SciQLop.components.agents.backend import UsageSnapshot

    backend = dock._current_backend()
    backend.supports_sessions = True
    backend.snapshot = UsageSnapshot(model="stale")
    dock._spawn(dock._usage_refresher.refresh())
    # waitUntil, not _settle: a slow CI runner (macOS) had not run the spawned tasks within 20 ms.
    qtbot.waitUntil(lambda: dock._info_bar.text() == "stale", timeout=2000)

    async def _boom(session_id):
        backend.snapshot = None
        raise RuntimeError("resume failed")

    backend.resume = _boom
    dock._on_session_selected("sess-99")
    # the stale model must not linger as if it described the resumed session
    qtbot.waitUntil(lambda: dock._info_bar.text() == "", timeout=2000)


def test_loading_a_session_does_not_block_the_gui(dock, qtbot):
    """`load_session` may spawn a subprocess and block for seconds. The dock
    must return to the Qt event loop immediately and render the messages once
    the load finishes."""
    import time

    from SciQLop.components.agents.chat.view import ChatMessage

    backend = dock._current_backend()
    backend.supports_sessions = True
    loaded = []

    def _slow_load(session_id, image_tempdir):
        time.sleep(0.15)                       # blocks the worker thread, not Qt
        loaded.append(session_id)
        return [ChatMessage(role="assistant", blocks=[], done=True)]

    backend.load_session = _slow_load

    dock._on_session_selected("sess-block")
    # The handler must return instantly; the loading status is already visible.
    assert "Loading" in dock._status_label.text()
    assert dock._sessions[dock._current].load is not None and not dock._sessions[dock._current].load.done()

    qtbot.waitUntil(lambda: "Resumed" in dock._status_label.text(), timeout=3000)
    assert loaded == ["sess-block"]
    assert len(dock._sessions[dock._current].messages) == 1


def test_switching_session_supersedes_the_previous_load(dock, qtbot):
    """Clicking another session while the first is still loading must cancel
    the first load and show the second one."""
    import time

    from SciQLop.components.agents.chat.view import ChatMessage

    backend = dock._current_backend()
    backend.supports_sessions = True
    started, finished = [], []

    def _load(session_id, image_tempdir):
        started.append(session_id)
        if session_id == "first":
            time.sleep(0.5)                    # still loading when second lands
        finished.append(session_id)
        return [ChatMessage(role="assistant", blocks=[], done=True)]

    backend.load_session = _load

    dock._on_session_selected("first")
    _settle(qtbot)
    first_task = dock._sessions[dock._current].load
    assert not first_task.done()

    dock._on_session_selected("second")
    qtbot.waitUntil(
        lambda: dock._status_label.text().startswith("Resumed"), timeout=3000)

    assert started == ["first", "second"]
    assert finished == ["second"]             # superseded load never completed
    assert first_task.cancelled()
    assert dock._sessions[dock._current].messages


def test_switching_session_again_supersedes_the_previous_load(dock, qtbot):
    """Clicking down a session list starts a resume per click. Left running,
    they race over one backend and whichever finishes last wins — which is not
    necessarily the session the user is now looking at."""
    import asyncio

    from SciQLop.components.agents.backend import UsageSnapshot

    backend = dock._current_backend()
    backend.supports_sessions = True
    started, finished = [], []
    # a future nothing resolves: `asyncio.sleep` needs a running loop, and
    # qasync steps these tasks without asyncio considering one to be running.
    never = asyncio.get_event_loop().create_future()

    async def _resume(session_id):
        started.append(session_id)
        if session_id == "first":
            await never                       # still resuming when the next click lands
        finished.append(session_id)
        backend.snapshot = UsageSnapshot(model=session_id)

    backend.resume = _resume

    dock._on_session_selected("first")
    _settle(qtbot)
    first_task = dock._sessions[dock._current].load
    assert not first_task.done()

    dock._on_session_selected("second")
    qtbot.waitUntil(lambda: dock._info_bar.text() == "second", timeout=3000)

    assert started == ["first", "second"]
    assert finished == ["second"]             # the superseded one never completed
    assert first_task.cancelled()


def test_first_turn_is_sent_verbatim_the_guidance_file_carries_the_persona(dock, qtbot):
    """The alignment preamble used to be glued onto the first prompt, which the
    CLI then stored as the user's own words -- it came back on every replay as a
    "You" turn and became the session label. AGENTS.md carries that now."""
    from SciQLop.components.agents.chat_dock import _AgentSession
    captured = []

    class _CapturingBackend(_FakeBackend):
        supports_sessions = True

        def current_session_id(self):
            return "session-123"

        async def ask(self, prompt, image_paths=None):
            captured.append(prompt)
            if False:
                yield None

    session = _AgentSession(backend=_CapturingBackend())
    dock._sessions[dock._current] = session
    dock._spawn(dock._run_turn(session, "plot something", []))
    _settle(qtbot)
    assert captured == ["plot something"]


def test_replaying_an_old_session_drops_the_legacy_preamble(dock, qtbot, monkeypatch):
    from SciQLop.components.agents.chat import ChatMessage, TextBlock
    from SciQLop.components.agents.guidance import LEGACY_ALIGNMENT

    def _load(self, session_id, image_tempdir):
        return [ChatMessage(role="user", blocks=[TextBlock(text=f"{LEGACY_ALIGNMENT}\nplot B", complete=True)], done=True),
                ChatMessage(role="assistant", blocks=[TextBlock(text="done", complete=True)], done=True)]

    monkeypatch.setattr(_FakeBackend, "supports_sessions", True)
    monkeypatch.setattr(_FakeBackend, "load_session", _load)
    dock._on_session_selected("old-session")
    qtbot.waitUntil(lambda: "Resumed" in dock._status_label.text(), timeout=3000)
    first = dock._sessions[dock._current].messages[0]
    assert first.blocks[0].text == "plot B"


def test_session_panel_delete_capability_follows_backend(dock):
    """Most ACP-based backends (opencode, kimi, albert, copilot) support
    sessions but don't implement delete_session -- the panel's delete option
    must track the *active* backend's actual capability, not just whether it
    supports sessions at all, so the menu never offers an action the backend
    will refuse."""
    from SciQLop.components.agents.chat_dock import _AgentSession

    class _SessionsNoDeleteBackend(_FakeBackend):
        supports_sessions = True

    session = _AgentSession(backend=_SessionsNoDeleteBackend())
    dock._sessions[dock._current] = session
    dock._populate_session_list(session.backend)
    assert dock._session_panel._can_delete is False

    class _SessionsWithDeleteBackend(_FakeBackend):
        supports_sessions = True

        def delete_session(self, session_id):
            pass

    session = _AgentSession(backend=_SessionsWithDeleteBackend())
    dock._sessions[dock._current] = session
    dock._populate_session_list(session.backend)
    assert dock._session_panel._can_delete is True


def test_version_reminder_is_prefixed_on_next_turn_after_resume(dock, qtbot):
    from SciQLop.components.agents.chat_dock import _AgentSession
    from SciQLop.components.agents.settings import AgentSessionMeta
    import SciQLop

    captured = []

    class _CapturingBackend:
        display_name = _FAKE
        model_choices = []
        supports_sessions = True
        snapshot = None

        def current_session_id(self):
            return "session-123"

        async def ask(self, prompt, image_paths=None):
            captured.append(prompt)
            if False:
                yield None

        async def usage_snapshot(self):
            return None

        def effort_values(self):
            return ()

        async def set_effort(self, effort):
            pass

        async def set_model(self, model):
            pass

        def set_write_mode(self, mode):
            pass

        async def list_slash_commands(self):
            return []

        def list_sessions(self):
            return []

        def load_session(self, session_id, image_tempdir):
            return []

        async def reset(self):
            pass

        async def cancel(self):
            pass

        async def resume(self, session_id):
            pass

    session = _AgentSession(backend=_CapturingBackend())
    session.version_reminder = (
        "Note: SciQLop was updated from 0.11.0 to 0.12.0 since this session started. "
        "API capabilities may have changed; verify the current API with "
        "sciqlop_api_reference before assuming limitations.\n"
    )
    dock._sessions[dock._current] = session

    dock._spawn(dock._run_turn(session, "plot something", []))
    _settle(qtbot)

    assert len(captured) == 1
    assert captured[0].startswith("Note: SciQLop was updated from 0.11.0 to 0.12.0")
    assert "plot something" in captured[0]
    assert AgentSessionMeta().get_sciqlop_version(_FAKE, "session-123") == SciQLop.__version__


def test_draft_conversation_opens_a_fresh_session_with_the_prompt_unsent(dock, qtbot):
    """A flow SciQLop starts for the user (the crash report) prepares the
    prompt but lets the user pick the model, edit it and send it."""
    from SciQLop.components.agents.chat import ChatMessage, TextBlock

    session = dock._sessions[_FAKE]
    session.messages.append(ChatMessage(role="user", blocks=[TextBlock(text="old")], done=True))
    calls = []

    async def _reset():
        calls.append("reset")

    session.backend.reset = _reset
    session.backend.ask = lambda prompt, image_paths=None: calls.append(("ask", prompt))

    dock.draft_conversation("investigate the crash")

    qtbot.waitUntil(lambda: "reset" in calls, timeout=3000)
    _settle(qtbot)
    assert session.messages == []
    assert dock._input.toPlainText() == "investigate the crash"
    assert not any(isinstance(c, tuple) for c in calls)


def test_draft_conversation_on_a_chosen_backend_switches_to_it(dock, qtbot):
    """With several agents installed, the user picks which one investigates;
    the dock must not just use whichever it last had selected."""
    from SciQLop.components.agents.registry import unregister_agent_backend

    try:
        _with_two_backends(dock)
        assert dock._current == _FAKE
        dock.draft_conversation("investigate", backend="AlphaAgent")
        assert dock._current == "AlphaAgent"
        assert dock._backend_combo.currentText() == "AlphaAgent"
        assert dock._input.toPlainText() == "investigate"
    finally:
        unregister_agent_backend("AlphaAgent")


class _BrokenBackend(_FakeBackend):
    display_name = "AAA-Broken"

    def __init__(self, ctx=None):
        raise RuntimeError("missing API key")


def test_a_backend_failing_to_start_stays_contained(dock, qtbot):
    """One backend raising in __init__ (Albert without an API key) used to
    escape ensure_agent_dock() and fail every agent plugin loaded after it."""
    from SciQLop.components.agents.registry import (
        register_agent_backend, unregister_agent_backend)
    from SciQLop.components.agents.settings import AgentChatSettings

    register_agent_backend(_BrokenBackend)
    try:
        dock.refresh_backends()
        combo = dock._backend_combo
        combo.setCurrentIndex(combo.findText(_BrokenBackend.display_name))
        _settle(qtbot)

        assert dock._current_backend() is None
        assert "missing API key" in dock._status_label.text()
        assert not dock._send_btn.isEnabled()
        assert combo.isEnabled()
        assert AgentChatSettings().last_backend != _BrokenBackend.display_name

        combo.setCurrentIndex(combo.findText(_FAKE))
        _settle(qtbot)
        assert dock._current_backend().display_name == _FAKE
        assert dock._send_btn.isEnabled()
    finally:
        unregister_agent_backend(_BrokenBackend.display_name)



def test_completions_refresh_after_a_turn(dock, qtbot):
    """An ACP agent announces its commands once its session exists, i.e. during the first turn: the dock
    must ask again afterwards, not only when it binds."""
    from SciQLop.components.agents.chat import TextBlock
    backend = dock._sessions[dock._current].backend
    commands = []

    async def list_slash_commands():
        return list(commands)

    async def ask(prompt, image_paths=None):
        commands.append("/review")
        yield TextBlock(text="done")

    backend.list_slash_commands = list_slash_commands
    backend.ask = ask
    dock._spawn(dock._run_turn(dock._sessions[dock._current], "hello", []))
    qtbot.waitUntil(lambda: "/review" in dock._input._completer_model.stringList(), timeout=5000)


def test_no_assistant_installed_is_a_notice_with_a_way_out_not_an_error(dock, monkeypatch):
    from SciQLop.components.agents import chat_dock
    opened = []
    dock._main_window = type("W", (), {"_show_appstore": lambda self: opened.append(True)})()
    monkeypatch.setattr(chat_dock, "available_backends", lambda: [])
    rendered = []
    monkeypatch.setattr(dock._transcript, "render_messages", rendered.append)
    dock._rebuild_backend_combo()
    assert not dock._notice.isHidden()
    assert dock._notice_label.text() == chat_dock.NO_ASSISTANT_NOTICE
    assert dock._notice_button.text() == "Open the Plugin Store"
    assert rendered == [[]]   # nothing red in the transcript
    dock._notice_button.click()
    assert opened == [True]


def test_a_backend_that_fails_to_start_can_be_tried_again(dock, monkeypatch):
    attempts = []

    def failing(name):
        attempts.append(name)
        raise RuntimeError("the agent binary crashed")

    dock._sessions.clear()
    monkeypatch.setattr(dock, "_create_session", failing)
    dock._on_backend_changed(dock._backend_combo.currentIndex())
    assert "could not start: the agent binary crashed" in dock._status_label.text()
    assert "RuntimeError" not in dock._status_label.text()
    assert not dock._notice.isHidden() and dock._notice_button.text() == "Try again"
    dock._notice_button.click()
    assert len(attempts) == 2


def test_the_notice_goes_away_once_a_backend_runs(dock):
    dock._show_notice("x", "y", lambda: None)
    dock._set_enabled()
    assert dock._notice.isHidden()


def test_permission_modes_are_named_for_users(dock):
    combo = dock._writes_combo
    assert [combo.itemText(i) for i in range(combo.count())] == ["Read-only", "Ask before changes", "Auto-approve"]


def test_the_approval_question_shows_code_as_code():
    from SciQLop.components.agents.chat_dock import tool_call_question
    text, details = tool_call_question("Claude", "sciqlop_exec_python", {"code": "print(1)\nprint(2)"})
    assert text == "Claude wants to run code in your session with <b>sciqlop_exec_python</b>. Allow?"
    assert details == "print(1)\nprint(2)"
    text, details = tool_call_question("Claude", "sciqlop_set_time_range", {"start": 1, "stop": 2})
    assert text == "Claude wants to use <b>sciqlop_set_time_range</b>. Allow?"
    assert '"start": 1' in details


def test_the_next_prompt_says_memory_runs_low_once_per_time(dock, qtbot, monkeypatch):
    """An agent between turns hears it with the user's next message, then not again."""
    from SciQLop.components.agents.chat_dock import _AgentSession
    from SciQLop.core import memory_watch
    from SciQLop.core.memory_watch import MemoryState, MemoryWatch

    watch = MemoryWatch(namespace=lambda: {"spectra": [0] * 1000})
    monkeypatch.setattr(memory_watch, "WATCH", watch)
    captured = []

    class _Capturing(_FakeBackend):
        async def ask(self, prompt, image_paths=None):
            captured.append(prompt)
            if False:
                yield None

    session = _AgentSession(backend=_Capturing())
    dock._sessions[dock._current] = session
    gb = 1024 ** 3
    watch.check(MemoryState(process=6 * gb, available=gb, total=16 * gb))
    for prompt in ("plot something", "and again"):
        dock._spawn(dock._run_turn(session, prompt, []))
        _settle(qtbot)

    assert captured[0].startswith("Note from SciQLop: memory is running low")
    assert "spectra" in captured[0] and captured[0].endswith("plot something")
    assert captured[1] == "and again"


def test_a_permission_question_shows_the_agents_text_as_text():
    from SciQLop.components.agents.chat_dock import tool_call_question

    text, _ = tool_call_question("Vibe", "</b>harmless<br><b>", {"command": "rm x"})
    assert "&lt;/b&gt;harmless&lt;br&gt;" in text


def test_a_permission_question_says_when_the_agent_gave_no_detail():
    from SciQLop.components.agents.chat_dock import tool_call_question

    assert tool_call_question("Kimi", "shell", {})[1] == "The agent gave no detail about this call."
