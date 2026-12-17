from .fixtures import *
import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon, QPixmap


@pytest.fixture
def provider(qapp):
    from SciQLop.components.catalogs import CatalogRegistry
    from SciQLop.components.catalogs.backend.dummy_provider import DummyProvider
    from SciQLop.components.catalogs.backend.provider import EventBadge

    class BadgedProvider(DummyProvider):
        badged: set[str] = set()

        def event_badge(self, catalog, event):
            if event.uuid in self.badged:
                pixmap = QPixmap(8, 8)
                pixmap.fill(Qt.GlobalColor.red)
                return EventBadge(QIcon(pixmap), "2 messages")
            return None

    p = BadgedProvider(num_catalogs=1, events_per_catalog=2)
    yield p
    CatalogRegistry.instance()._forget_for_tests(p)


def _model(provider):
    from SciQLop.components.catalogs.ui.event_table import EventTableModel
    catalog = provider.catalogs()[0]
    model = EventTableModel()
    model.set_context(provider, catalog)
    model.set_events(provider.events(catalog))
    return model


def test_an_event_without_badge_has_no_icon(provider):
    model = _model(provider)

    assert model.data(model.index(0, 0), Qt.ItemDataRole.DecorationRole) is None


def test_a_badge_shows_on_the_start_cell_with_its_tooltip(provider):
    model = _model(provider)
    provider.badged = {model.event_at(0).uuid}

    start = model.index(0, 0)
    assert isinstance(model.data(start, Qt.ItemDataRole.DecorationRole), QIcon)
    assert model.data(start, Qt.ItemDataRole.ToolTipRole) == "2 messages"
    assert model.data(model.index(0, 1), Qt.ItemDataRole.DecorationRole) is None


def test_changed_badges_repaint_the_start_column(qtbot, provider):
    model = _model(provider)

    with qtbot.waitSignal(model.dataChanged) as changed:
        provider.event_badges_changed.emit(provider.catalogs()[0])

    top, bottom = changed.args[0], changed.args[1]
    assert (top.row(), top.column(), bottom.row(), bottom.column()) == (0, 0, model.rowCount() - 1, 0)


def test_another_catalogues_badges_leave_the_table_alone(qtbot, provider):
    from SciQLop.components.catalogs.backend.provider import Catalog
    model = _model(provider)

    with qtbot.assertNotEmitted(model.dataChanged):
        provider.event_badges_changed.emit(Catalog(uuid="other", name="other", provider=provider))
