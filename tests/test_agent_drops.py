"""What is dropped into the chat becomes a name the agent understands."""
import pytest
from PySide6.QtCore import QMimeData, QPointF, Qt, QUrl
from PySide6.QtGui import QDropEvent

from .fixtures import qapp_cls, sciqlop_resources  # noqa: F401 — fixtures
from .test_agent_parallel_sessions import dock, loop  # noqa: F401


def _time_range():
    from SciQLop.core.mime import encode_mime
    from SciQLop.core.time_range import TimeRange
    return encode_mime(TimeRange(1444996800.0, 1444998600.0))


@pytest.fixture
def provider(qapp):
    from SciQLop.components.catalogs.backend.dummy_provider import DummyProvider
    from SciQLop.components.catalogs.backend.registry import CatalogRegistry
    made = DummyProvider(num_catalogs=1, events_per_catalog=30)
    yield made
    CatalogRegistry.instance().unregister(made)


def _events(provider, count):
    from SciQLop.components.catalogs.ui.event_table import EventTableModel
    catalog = provider.catalogs()[0]
    model = EventTableModel()
    model.set_context(provider, catalog)
    model.set_events(provider.events(catalog))
    return catalog, provider.events(catalog)[:count], model.mimeData([model.index(i, 0) for i in range(count)])


@pytest.fixture
def tree(qapp):
    from SciQLopPlots import ProductsModel, ProductsModelNode
    model = ProductsModel.instance()
    root, folder = ProductsModelNode("DropProbe"), ProductsModelNode("fgm \"x\"")
    root.add_child(folder)
    model.add_node([], root)
    yield model
    model.remove_node(["DropProbe"])


def _drop(dock, mime, action=Qt.DropAction.MoveAction):
    event = QDropEvent(QPointF(10, 10), Qt.DropAction.CopyAction | action, mime, Qt.MouseButton.LeftButton,
                       Qt.KeyboardModifier.NoModifier)
    event.setDropAction(action)
    dock._chat_pane.dropEvent(event)
    return event


def test_an_event_goes_to_the_agent_with_its_catalogue(provider):
    from SciQLop.components.agents.chat.dropped import dropped
    catalog, [event], mime = _events(provider, 1)
    [named] = dropped(mime)
    assert named.mark == f"#event {event.start:%Y-%m-%d %H:%M:%S}", "not the time range the drag also holds"
    assert event.uuid in named.meaning and catalog.name in named.meaning


def test_a_time_range_and_a_catalogue(provider):
    from SciQLop.components.agents.chat.dropped import dropped
    from SciQLop.core.mime import encode_mime
    [interval] = dropped(_time_range())
    assert interval.mark == "#2015-10-16 12:00:00 – 12:30:00"
    assert "2015-10-16T12:00:00Z to 2015-10-16T12:30:00Z" in interval.meaning
    catalog = provider.catalogs()[0]
    [named] = dropped(encode_mime([catalog]))
    assert named.mark == f"@{catalog.name}" and f"{provider.name}//" in named.meaning


def test_a_folder_of_products_says_it_is_one(tree):
    from SciQLop.components.agents.chat.dropped import dropped
    probe = next(i for i in map(lambda row: tree.index(row, 0), range(tree.rowCount())) if i.data() == "DropProbe")
    [named] = dropped(tree.mimeData([tree.index(0, 0, probe)]))
    assert named.mark == '@fgm "x"'
    assert named.meaning == 'the folder "DropProbe//fgm \\"x\\"" of the products tree'


def test_a_drop_writes_the_names_and_takes_nothing_from_where_it_came(dock, provider):
    dock._input.add_line("Compare")
    _, events, mime = _events(provider, 2)
    event = _drop(dock, mime)
    assert event.dropAction() is Qt.DropAction.CopyAction, "a move would delete the events from their table"
    first, second = (f"#event {e.start:%Y-%m-%d %H:%M:%S}" for e in events)
    message = dock._input.payload()
    assert message.text == f"Compare {first}, {second}"
    assert [mark for mark, _meaning in message.references] == [first, second]


def test_the_box_leaves_what_sciqlop_drags_to_the_pane(dock, provider):
    assert not dock._input.canInsertFromMimeData(_events(provider, 1)[2])
    assert not dock._input.canInsertFromMimeData(_time_range())


def test_too_many_things_are_refused_whole(dock, provider):
    _drop(dock, _events(provider, 25)[2])
    assert dock._input.toPlainText() == ""
    assert dock._status_label.text() == (
        "That's 25 things, and a message takes 20 at most. Drop their catalogue or folder instead.")


def test_a_file_of_the_workspace_is_named_and_another_one_too(dock, tmp_path, monkeypatch):
    from SciQLop.components.agents.chat import suggestions
    work = tmp_path / "work"
    work.mkdir()
    (work / "a.ipynb").write_text("{}")
    (tmp_path / "far.csv").write_text("1")
    monkeypatch.setattr(suggestions, "current_workspace_dir", lambda: work)
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(work / "a.ipynb")), QUrl.fromLocalFile(str(tmp_path / "far.csv"))])
    _drop(dock, mime)
    message = dock._input.payload()
    assert message.text == "@a.ipynb, @far.csv"
    meanings = dict(message.references)
    assert meanings["@a.ipynb"] == 'the file "a.ipynb" of the workspace'
    assert meanings["@far.csv"] == f'the file "{tmp_path / "far.csv"}", outside the workspace'


def test_text_dropped_on_the_conversation_goes_in_the_box(dock):
    mime = QMimeData()
    mime.setText("hello")
    _drop(dock, mime, Qt.DropAction.CopyAction)
    assert dock._input.toPlainText() == "hello"


def _copied_in_finder(path):
    """macOS puts a picture of the file's icon beside the file."""
    from PySide6.QtCore import QMimeData, QUrl
    from PySide6.QtGui import QImage

    icon = QImage(64, 64, QImage.Format.Format_ARGB32)
    icon.fill(0xFFFFFFFF)
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(path))])
    mime.setImageData(icon)
    return mime


def test_a_file_copied_in_finder_is_named_not_its_icon(dock, tmp_path):
    notes = tmp_path / "notes.md"
    notes.write_text("# Notes")
    dock._input.insertFromMimeData(_copied_in_finder(notes))
    assert "@notes.md" in dock._input.toPlainText()
    assert dock._input._pending_images == []


def test_an_image_copied_in_finder_is_attached_itself_not_its_icon(dock, tmp_path):
    from PySide6.QtGui import QImage

    picture = QImage(200, 100, QImage.Format.Format_ARGB32)
    picture.fill(0xFF0000FF)
    assert picture.save(str(tmp_path / "plot.png"))
    dock._input.insertFromMimeData(_copied_in_finder(tmp_path / "plot.png"))
    assert [QImage(path).width() for path in dock._input._pending_images] == [200]


def test_an_image_whose_file_is_gone_is_still_pasted(dock, tmp_path):
    dock._input.insertFromMimeData(_copied_in_finder(tmp_path / "gone.png"))
    assert len(dock._input._pending_images) == 1 and dock._input.toPlainText() == ""


def test_a_name_in_the_box_says_where_its_file_is(dock, tmp_path, monkeypatch):
    from PySide6.QtGui import QHelpEvent, QTextCursor
    from PySide6.QtCore import QEvent
    from PySide6.QtWidgets import QToolTip
    shown = []
    monkeypatch.setattr(QToolTip, "showText", lambda _at, text, *_: shown.append(text))
    notes = tmp_path / "notes.md"
    notes.write_text("# Notes")
    dock.resize(500, 600)
    dock.show()  # the text has no place before
    box = dock._input
    box.setPlainText("🛰 look at ")
    box.moveCursor(QTextCursor.MoveOperation.End)
    box.insertFromMimeData(_copied_in_finder(notes))

    def hover(position):
        cursor = box.textCursor()
        cursor.setPosition(position)
        point = box.cursorRect(cursor).center()
        shown.clear()
        box.viewportEvent(QHelpEvent(QEvent.Type.ToolTip, point, box.viewport().mapToGlobal(point)))

    hover(len("🛰 look at @no") + 1)
    assert len(shown) == 1 and str(notes) in shown[0]
    hover(3)
    assert not any(str(notes) in text for text in shown)
