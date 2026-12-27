"""The chat's header, conversation list, input box and bottom bar."""
import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage

from .fixtures import qapp_cls, sciqlop_resources  # noqa: F401 — fixtures
from .test_agent_parallel_sessions import (_AGENT, _OTHER, _SESSIONLESS, _run, _send, _shown, dock, loop)  # noqa: F401


# ---------------------------------------------------------------- choices

def test_choices_tell_a_change_once(qapp):
    from SciQLop.components.agents.chat.choices import Choices
    choices, told = Choices([("Fast", "f"), ("Smart", "s")]), []
    choices.changed.connect(told.append)
    assert (choices.value, choices.label) == ("f", "Fast")
    choices.select("s")
    choices.select("s")
    choices.select("nothing like this")
    assert told == ["s"] and choices.label == "Smart"
    choices.set_entries([("Smart", "s"), ("Best", "b")], "b")
    assert choices.value == "b" and told == ["s"], "a new list is not the user's choice"
    choices.set_entries([])
    assert choices.value is None and choices.label == ""


# ----------------------------------------------------------- the width

@pytest.fixture
def shown(dock, qtbot):
    def at(width):
        dock.resize(width, 700)
        dock.show()
        qtbot.waitExposed(dock)
        qtbot.wait(20)
        return dock
    return at


def _wide(dock):
    return 115 * dock.fontMetrics().averageCharWidth()


@pytest.mark.parametrize("mode", ["none", "confirm", "yolo"])
def test_the_chat_fits_a_side_panel(shown, mode, loop):
    from SciQLop.components.agents.chat.conversation import Message
    dock = shown(400)
    dock._modes.select(mode)
    dock._models.set_entries([("A model with quite a long name (preview, 1M context)", "m")])
    dock._header.set_title("A conversation with a very long name that says everything " * 3, can_rename=True)
    dock._input.set_payload(Message("x" * 300))
    _run(loop)
    assert dock.minimumSizeHint().width() <= 400
    assert dock.width() == 400
    for widget in (dock._send_btn, dock._header.menu_button):
        assert widget.mapTo(dock, widget.rect().topRight()).x() < 400
    dock._modes.select("confirm")


def test_the_list_covers_a_narrow_chat_and_folds_away(shown, qtbot):
    dock = shown(400)
    panel = dock._session_panel
    assert not panel.isVisible()
    qtbot.mouseClick(dock._header.list_button, Qt.MouseButton.LeftButton)
    assert panel.isVisible() and dock._transcript.width() > 300, "the chat keeps its width under the list"
    panel.session_selected.emit("a")
    assert not panel.isVisible()


def test_the_list_stays_beside_a_wide_chat(shown, qtbot):
    from SciQLop.components.agents.settings import AgentChatSettings
    dock = shown(400)
    shown(_wide(dock))
    panel = dock._session_panel
    assert panel.isVisible() == AgentChatSettings().sessions_pane_visible
    if not panel.isVisible():
        dock._header.list_button.click()
    panel.session_selected.emit("a")
    assert panel.isVisible()
    right = panel.mapTo(dock, panel.rect().topRight()).x()
    assert dock._transcript.mapTo(dock, dock._transcript.rect().topLeft()).x() >= right
    shown(400)
    assert not panel.isVisible()
    shown(_wide(dock))
    assert panel.isVisible(), "narrow for a while: the list comes back"
    dock._header.list_button.click()
    assert not panel.isVisible() and not AgentChatSettings().sessions_pane_visible
    dock._header.list_button.click()


def test_an_agent_without_conversations_has_no_list(shown, loop):
    dock = shown(_wide(shown(400)))
    dock._agents.select(_SESSIONLESS)
    _run(loop)
    assert not dock._session_panel.isVisible() and not dock._header.list_button.isEnabled()


# ----------------------------------------------------------- the header

def test_the_title_is_the_conversation(dock, loop):
    from SciQLop.components.agents.settings import AgentSessionMeta
    assert dock._header.title == "New conversation"
    _send(dock, loop, "Find the bow shock\ncrossings")
    assert dock._header.title == "Find the bow shock crossings"
    session_id = dock._current_backend().live_id = "live"
    AgentSessionMeta().set_name(_AGENT, session_id, "Bow shocks")
    dock._refresh_title()
    assert dock._header.title == "Bow shocks"
    dock._header.new_requested.emit(_AGENT)
    _run(loop)
    assert dock._header.title == "New conversation"


def test_the_agent_button_says_who_answers(dock, loop):
    dock._models.set_entries([("Fast", "f"), ("Smart", "s")])
    assert dock._agent_btn.full_text == f"{_AGENT} · Fast ▾"
    dock._efforts.set_entries([("Default", None), ("high", "high")], "high")
    assert dock._agent_btn.full_text == f"{_AGENT} · Fast · high ▾"
    dock._agents.select(_OTHER)
    _run(loop)
    assert dock._agent_btn.full_text.startswith(_OTHER)


def test_a_name_is_cut_only_when_there_is_no_room(shown, loop):
    dock = shown(400)
    _run(loop)
    dock._models.set_entries([("Opus 5.6", "o")])
    shown(_wide(dock))
    assert dock._agent_btn.width() >= dock._agent_btn.sizeHint().width()
    dock._models.set_entries([("Opus " * 30, "o")])
    shown(400)
    assert dock._agent_btn.width() < dock._agent_btn.sizeHint().width()


def test_the_agent_menu_picks_a_model_and_closes(dock, qtbot):
    dock._models.set_entries([(f"Model {i}", i) for i in range(20)])
    menu = dock._agent_menu
    dock._agent_btn.click()
    assert menu.isVisible() and menu.model_filter.isVisible()
    menu.model_filter.setText("model 13")
    shown = [i for i in range(menu.models.count()) if not menu.models.item(i).isHidden()]
    assert shown == [13]
    qtbot.keyClick(menu.model_filter, Qt.Key.Key_Return)
    assert dock._models.value == 13 and not menu.isVisible()


# -------------------------------------------------------- the input box

@pytest.fixture
def box(dock, qtbot):
    dock.resize(500, 700)
    dock.show()
    qtbot.waitExposed(dock)
    dock.activateWindow()
    dock._input.setFocus()
    return dock._input


def test_enter_sends_and_shift_enter_goes_on(dock, box, qtbot, loop):
    qtbot.keyClicks(box, "first")
    qtbot.keyClick(box, Qt.Key.Key_Return, Qt.KeyboardModifier.ShiftModifier)
    qtbot.keyClicks(box, "second")
    assert box.toPlainText() == "first\nsecond" and not _shown(dock).messages
    qtbot.keyClick(box, Qt.Key.Key_Return)
    _run(loop)
    assert box.toPlainText() == "" and _shown(dock).messages[0].blocks[0].text == "first\nsecond"


@pytest.mark.parametrize("key, modifier", [
    (Qt.Key.Key_Enter, Qt.KeyboardModifier.KeypadModifier), (Qt.Key.Key_Return, Qt.KeyboardModifier.ControlModifier)])
def test_the_other_enters_send_too(box, qtbot, key, modifier):
    sent = []
    box.send_requested.connect(lambda: sent.append(1))
    qtbot.keyClick(box, key, modifier)
    assert sent == [1]


def test_enter_belongs_to_the_input_method_while_it_composes(box, qtbot, qapp):
    from PySide6.QtGui import QInputMethodEvent
    sent = []
    box.send_requested.connect(lambda: sent.append(1))
    qapp.sendEvent(box, QInputMethodEvent("にほ", []))
    qtbot.keyClick(box, Qt.Key.Key_Return)
    assert not sent
    done = QInputMethodEvent("", [])
    done.setCommitString("日本")
    qapp.sendEvent(box, done)
    qtbot.keyClick(box, Qt.Key.Key_Return)
    assert sent == [1]


def test_the_box_grows_with_its_text_up_to_eight_lines(box, qtbot):
    line = box.fontMetrics().lineSpacing()
    empty = box.height()
    assert empty < 3 * line
    box.setPlainText("1\n2\n3")
    qtbot.waitUntil(lambda: abs(box.height() - empty - 2 * line) <= 4)
    box.setPlainText("\n".join("x" * 40))
    qtbot.waitUntil(lambda: abs(box.height() - empty - 7 * line) <= 8)
    box.clear()
    qtbot.waitUntil(lambda: box.height() == empty)


def test_pictures_show_above_the_text(dock, box):
    image = QImage(200, 100, QImage.Format.Format_RGB32)
    image.fill(Qt.GlobalColor.red)
    box._attach_image(image)
    box._attach_image(image)
    box.setPlainText("look")
    assert box.toPlainText() == "look" and len(box.payload().images) == 2
    strip = dock._image_strip
    assert strip.isVisible() and strip.count() == 2
    strip.remove_button(0).click()
    assert strip.count() == 1 and len(box.payload().images) == 1
    draft = box.take_payload()
    assert not strip.isVisible() and box.payload().images == ()
    box.set_payload(draft)
    assert strip.count() == 1


def test_send_becomes_stop(dock, loop):
    assert dock._send_btn.isVisibleTo(dock) and not dock._stop_btn.isVisibleTo(dock)
    _send(dock, loop, "go")
    assert dock._stop_btn.isVisibleTo(dock) and not dock._send_btn.isVisibleTo(dock)


def test_the_plus_menu_shows_the_ways_to_add(dock, box):
    actions = dock._attach_btn.menu().actions()
    assert len(actions) == 4
    actions[1].trigger()
    assert box.toPlainText() == "@"


def test_a_status_takes_no_room_when_it_says_nothing(dock):
    dock._set_status("Thinking…")
    assert dock._status_label.isVisibleTo(dock)
    dock._set_status("Ready.")
    assert not dock._status_label.isVisibleTo(dock)


# ------------------------------------------------------------- the cost

def _snapshot(**kw):
    from SciQLop.components.agents.backend import UsageSnapshot
    return UsageSnapshot(model="m", context_tokens=50_000, context_max=200_000, **kw)


def test_a_free_answer_shows_no_price(dock):
    from SciQLop.components.agents.backend import Cost
    dock._info_bar.set_snapshot(_snapshot(cost=Cost(0.0)))
    assert dock._info_bar.cost_text() == "" and "$" not in dock._info_bar.text()


def test_only_a_billed_cost_shows_next_to_the_chat(dock):
    from SciQLop.components.agents.backend import Cost
    dock._info_bar.set_snapshot(_snapshot(cost=Cost(3.42)))
    assert dock._info_bar.cost_text() == "$3.42"
    dock._info_bar.set_snapshot(_snapshot(cost=Cost(3.42, estimated=True)))
    assert dock._info_bar.cost_text() == ""
    assert "3.42" not in dock._info_bar.text()


def test_the_details_say_who_pays(qtbot):
    from SciQLop.components.agents.backend import Cost, Quota
    from SciQLop.components.agents.chat.formatters import cost_sentence
    estimated = Cost(3.42, estimated=True)
    assert cost_sentence(_snapshot(cost=estimated)) == "About $3.42 at API prices. Your subscription covers it."
    assert cost_sentence(_snapshot(cost=estimated, quotas=(Quota(label="5h", percent_remaining=0.0),))) == (
        "About $3.42 at API prices. Part of it may be billed as extra usage.")
    assert cost_sentence(_snapshot(cost=Cost(3.42))) == "Cost: $3.42"
    assert cost_sentence(_snapshot()) == ""


# ------------------------------------------------------------- the list

def test_the_note_of_a_message_is_no_part_of_its_name():
    from SciQLop.components.agents.backend import SessionEntry
    from SciQLop.components.agents.chat.references import with_note
    from SciQLop.components.agents.chat.sessions_view import grouped_sessions
    from SciQLop.components.agents.settings import AgentSessionMeta
    label = " ".join(with_note("Plot @b", (("@b", "the product"),)).split())
    [group] = grouped_sessions([SessionEntry("i", label, 1.0)], AgentSessionMeta(), "X")
    assert group.sessions[0].name == "Plot @b"


def test_a_picked_start_fills_the_box_and_keeps_a_draft(shown, loop):
    from SciQLop.components.agents.chat.starters import Starter
    from SciQLop.components.agents.chat.suggestions import Suggestion
    dock = shown(400)
    _run(loop)
    start = Starter("Explain what {} shows", Suggestion("#Panel0", "the plot panel named \"Panel0\"", "panel"))
    dock._transcript.starter_picked.emit(start)
    assert dock._input.toPlainText() == "Explain what #Panel0 shows"
    assert dock._input.payload().references == (("#Panel0", "the plot panel named \"Panel0\""),)
    dock._transcript.starter_picked.emit(start)
    assert dock._input.toPlainText() == "Explain what #Panel0 shows\nExplain what #Panel0 shows"
    assert dock._sessions[dock._current].messages == []


def test_code_goes_to_the_notebook_picked_in_the_menu(shown, loop, tmp_path, monkeypatch):
    from SciQLop.components.agents.tools.notebooks import create_notebook
    monkeypatch.setenv("SCIQLOP_WORKSPACE_DIR", str(tmp_path))
    create_notebook("n.ipynb")
    dock = shown(400)
    _run(loop)
    menu = dock._notebook_menu("a = 1\n")
    assert [action.text() for action in menu.actions() if action.text()] == ["n.ipynb", "New notebook…"]
    menu.actions()[0].trigger()
    assert '"a = 1"' in (tmp_path / "n.ipynb").read_text()
