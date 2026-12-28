"""HAPI servers Speasy hasn't filled yet: opened in the tree, or named by a template, a cell or an agent."""
import asyncio
import threading
import uuid
from types import SimpleNamespace

import pytest
import speasy as spz
from speasy.core.hapi.inventory import HapiDatasetIndex, HapiServerIndex, load_into
from speasy.core.inventory import ProviderInventory, native
from speasy.core.inventory.indexes import ParameterIndex, SpeasyIndex
from PySide6.QtCore import QModelIndex, Qt
from SciQLopPlots import ProductsModel
from urllib3.exceptions import MaxRetryError

from SciQLop.components.plotting.panel_template import PanelTemplate, PlotModel, ProductModel
from SciQLop.core import products_on_demand as on_demand
from SciQLop.plugins.speasy_provider import speasy_provider as sp


class FakeHapi:
    """A provider with one server, one dataset and one parameter, loaded by Speasy's own lazy nodes."""

    def __init__(self, monkeypatch):
        self.name = f"hapi_{uuid.uuid4().hex[:8]}"
        self.threads, self.error = [], None
        self.gate = threading.Event()
        self.gate.set()
        self.flat = ProviderInventory()
        monkeypatch.setattr(HapiServerIndex, "loader", self._load_server)
        monkeypatch.setattr(HapiDatasetIndex, "loader", self._load_dataset)
        root = SpeasyIndex(self.name, self.name, self.name)
        root.knmi = HapiServerIndex("knmi", self.name, "knmi", {"hapi_loaded": False})
        self.root = native.mount(root, self.name)
        monkeypatch.setitem(spz.inventories.tree.__dict__, self.name, self.root)
        monkeypatch.setattr(spz.inventories.flat_inventories, self.name, self.flat, raising=False)

    @property
    def server(self):
        return ["speasy", self.name, "knmi"]

    @property
    def product(self):
        return [*self.server, "ds", "speed"]

    def _load(self, node, fill):
        self.threads.append(threading.current_thread())
        assert self.gate.wait(20)
        if self.error:
            raise self.error
        load_into(node, fill, publish=self.flat.update)

    def _load_server(self, node):
        self._load(node, lambda content: content.__dict__.update(
            ds=HapiDatasetIndex("ds", self.name, "knmi/ds", {"hapi_loaded": False})))

    def _load_dataset(self, node):
        self._load(node, lambda content: content.__dict__.update(
            speed=ParameterIndex("speed", self.name, "knmi/ds/speed", {"units": "km/s"})))


@pytest.fixture
def hapi(qapp, monkeypatch):
    sp.mount_products()
    fake = FakeHapi(monkeypatch)
    yield fake
    fake.gate.set()
    native.INVENTORY.detach(fake.name)


def _off_the_main_thread(work):
    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    return lambda: not thread.is_alive()


def _speasy_id(path):
    node = ProductsModel.node(path)
    return node and node.metadata("speasy_id")


def test_naming_a_product_from_a_worker_loads_what_leads_to_it(hapi, qtbot):
    assert ProductsModel.node(hapi.server) is not None and _speasy_id(hapi.product) is None
    qtbot.waitUntil(_off_the_main_thread(lambda: on_demand.wait([hapi.product])))
    assert _speasy_id(hapi.product) == f"{hapi.name}/knmi/ds/speed"
    assert len(hapi.threads) == 2 and threading.main_thread() not in hapi.threads


def test_naming_a_product_on_the_main_thread_works_too(hapi):
    """A batch script runs there."""
    on_demand.wait([hapi.product])
    assert _speasy_id(hapi.product) == f"{hapi.name}/knmi/ds/speed"


def test_naming_a_product_awaits_it(hapi, qtbot):
    qtbot.waitUntil(_off_the_main_thread(lambda: asyncio.run(on_demand.loaded([hapi.product]))))
    assert _speasy_id(hapi.product)


def test_awaiting_known_products_needs_no_other_thread(hapi):
    """asyncio alone runs here, not Qt: a worker asking the main thread anything would wait for ever."""
    asyncio.run(on_demand.loaded([["speasy", hapi.name, "nope"], ["other"]]))
    assert hapi.threads == []


def test_a_server_that_is_down_is_asked_once_not_again_on_the_main_thread(hapi, qtbot):
    """Asking takes half a minute: code naming a product waits in a worker, then plots on the main thread."""
    hapi.error = ConnectionError("knmi is down")
    qtbot.waitUntil(_off_the_main_thread(lambda: on_demand.wait([hapi.product, hapi.server])))
    on_demand.wait([hapi.product])
    assert len(hapi.threads) == 1 and _speasy_id(hapi.product) is None


def test_a_load_that_brings_nothing_ends(hapi, monkeypatch):
    monkeypatch.setattr(on_demand, "_load", lambda product_id, **_: hapi.threads.append(product_id))
    on_demand.wait([hapi.product])
    assert hapi.threads == [f"{hapi.name}/knmi"]


def test_nothing_to_load_runs_at_once(hapi):
    ran = []
    assert on_demand.when_loaded([["speasy", hapi.name, "nope"], ["other"]], lambda: ran.append(1))
    assert ran == [1] and hapi.threads == []


def _index(path):
    model, index = ProductsModel.instance(), QModelIndex()
    for name in path:
        index = next(i for i in (model.index(r, 0, index) for r in range(model.rowCount(index)))
                     if i.data(Qt.UserRole) == name)
    return index


@pytest.fixture
def errors():
    """What opening a folder that fails shows. The connection lasts as long as the process, as in SciQLop."""
    shown = []
    show = shown.append
    on_demand.follow_the_tree.cache_clear()
    model = ProductsModel.instance()
    on_demand.follow_the_tree(show)
    yield shown
    model.load_requested.disconnect()
    on_demand.follow_the_tree.cache_clear()


def test_opening_a_server_in_the_tree_loads_it_without_freezing(hapi, errors, qtbot):
    hapi.gate.clear()
    model = ProductsModel.instance()
    model.fetchMore(_index(hapi.server))
    qtbot.waitUntil(lambda: hapi.threads != [])
    assert _index(hapi.server).data() == "knmi (loading…)"
    hapi.gate.set()
    qtbot.waitUntil(lambda: _index(hapi.server).data() == "knmi")
    assert ProductsModel.node([*hapi.server, "ds"]) is not None and errors == []


@pytest.mark.parametrize("error, reason", [
    (MaxRetryError(None, "/hapi/catalog"), "its server does not answer. Open it again to retry."),
    (ValueError("no valid startDate"), "no valid startDate"),
])
def test_opening_a_server_that_fails_says_why_and_can_be_retried(hapi, errors, qtbot, error, reason):
    hapi.error = error
    model = ProductsModel.instance()
    model.fetchMore(_index(hapi.server))
    qtbot.waitUntil(lambda: errors != [])
    assert errors == [f"Could not load {hapi.name}/knmi: {reason}"]
    assert reason in _index(hapi.server).data(Qt.ToolTipRole)
    hapi.error = None
    model.fetchMore(_index(hapi.server))
    qtbot.waitUntil(lambda: ProductsModel.node([*hapi.server, "ds"]) is not None)


class _Window:
    def __init__(self, qtbot):
        from SciQLop.components.plotting.ui.time_sync_panel import TimeSyncPanel
        self.panel = TimeSyncPanel("p")
        qtbot.addWidget(self.panel)
        self.panels, self.shown = [], []

    def new_plot_panel(self, name=None):
        self.panels.append(self.panel)
        return self.panel

    def statusBar(self):
        return SimpleNamespace(showMessage=lambda text, *_: self.shown.append(text))


@pytest.fixture
def template(hapi, monkeypatch):
    """Tells, when applied, whether its product was there."""
    applied = []
    monkeypatch.setattr(PanelTemplate, "apply", lambda self, panel: applied.append(_speasy_id(hapi.product)))
    saved = PanelTemplate(name="saved", plots=[PlotModel(products=[ProductModel(path="//".join(hapi.product))])])
    return saved, applied


def test_a_script_gets_the_panel_of_a_template_with_its_products(hapi, template, qtbot):
    saved, applied = template
    window = _Window(qtbot)
    assert saved.create_panel(window) is window.panel
    assert applied == [f"{hapi.name}/knmi/ds/speed"]


def test_the_welcome_page_opens_a_template_once_its_products_are_loaded(hapi, template, qtbot, monkeypatch):
    from SciQLop.components.plotting import panel_template
    from SciQLop.components.welcome.backend import WelcomeBackend
    from SciQLop.user_api import gui
    saved, applied = template
    window = _Window(qtbot)
    monkeypatch.setattr(panel_template, "find_template", lambda name: saved)
    monkeypatch.setattr(gui, "get_main_window", lambda: window)
    hapi.gate.clear()
    WelcomeBackend.load_template(SimpleNamespace(), "saved")
    assert window.panels == [] and "saved" in window.shown[-1]
    hapi.gate.set()
    qtbot.waitUntil(lambda: applied != [])
    assert applied == [f"{hapi.name}/knmi/ds/speed"] and threading.main_thread() not in hapi.threads


def test_an_agent_tool_runs_once_the_products_it_names_are_loaded(hapi, qtbot):
    from SciQLop.components.agents.tools import _builder
    path = "//".join(hapi.product)
    seen = []
    for payload in ({"product": path}, {"path": path}, {"plots": [{"products": [path]}]}):
        assert _builder._named_products(payload) == [hapi.product]
    tool = _builder._once_products_are_loaded(lambda payload: seen.append(threading.current_thread()))
    qtbot.waitUntil(_off_the_main_thread(lambda: asyncio.run(tool({"product": path}))))
    assert len(seen) == 1 and _speasy_id(hapi.product)
