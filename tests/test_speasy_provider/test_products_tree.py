"""The products tree shows Speasy's own inventory: nothing is copied, what Speasy adds shows by itself."""
import asyncio
import threading
import uuid

import pytest
from speasy.core.inventory import native
from speasy.core.inventory.indexes import ParameterIndex, SpeasyIndex
from SciQLopPlots import ProductsFlatFilterModel, ProductsModel

from SciQLop.components.products.search import matching_paths
from SciQLop.plugins.speasy_provider import speasy_provider as sp


def _archive(provider, product="p", description="Search Coil Magnetometer"):
    root = SpeasyIndex(provider, provider, provider)
    root.SCM = SpeasyIndex("SCM", provider, "SCM", {"description": description})
    setattr(root.SCM, product, ParameterIndex(product, provider, f"SCM/{product}", {"UNITS": "nT"}))
    return root


@pytest.fixture
def archive(qapp):
    """A name for an archive of Speasy's real inventory, taken out at the end."""
    if ProductsModel.node(["speasy"]) is None:
        sp.mount_products()
    names = []

    def new_name():
        names.append(f"test_{uuid.uuid4().hex[:8]}")
        return names[-1]
    yield new_name
    for name in names:
        native.INVENTORY.detach(name)


def test_an_archive_shows_as_soon_as_speasy_has_it(archive):
    name = archive()
    native.mount(_archive(name), name)
    node = ProductsModel.node(["speasy", name, "SCM", "p"])
    assert node.provider() == "Speasy"
    assert node.metadata("speasy_id") == f"{name}/SCM/p"


def test_a_product_is_found_by_the_description_of_the_folders_above(archive):
    """MMS leaves only say "SCM": the instrument's full name is in the folder above."""
    name = archive()
    native.mount(_archive(name), name)
    flat = ProductsFlatFilterModel(ProductsModel.instance())
    assert ["root", "speasy", name, "SCM", "p"] in matching_paths(flat, f"{name} search coil", 5)


def test_a_plot_keeps_its_product_when_speasy_refreshes_the_archive(archive):
    name = archive()
    native.mount(_archive(name), name)
    node = ProductsModel.node(["speasy", name, "SCM", "p"])
    native.mount(_archive(name, description="refreshed"), name)
    assert ProductsModel.node(["speasy", name, "SCM", "p"]).metadata("instrument_description") == "refreshed"
    assert node.metadata("speasy_id") == f"{name}/SCM/p"


def test_a_speasy_virtual_product_shows(archive):
    from speasy.virtual_products import register_virtual_product
    leaf = archive()
    path = ["virtual", "sciqlop_tests", leaf]
    register_virtual_product("/".join(path), lambda start, stop: None)
    assert ProductsModel.node(["speasy", *path]).metadata("speasy_id") == "/".join(path)
    native.INVENTORY.remove(path)
    assert ProductsModel.node(["speasy", *path]) is None


def test_each_archive_shows_once_its_server_answered(archive):
    first, second = archive(), archive()
    second_server_answers = threading.Event()

    def start_provider(name):
        if name == second:
            second_server_answers.wait(10)
        native.mount(_archive(name), name)

    async def scenario():
        starting = asyncio.ensure_future(sp.start_providers([first, second], start_provider))
        while ProductsModel.node(["speasy", first]) is None and not starting.done():
            await asyncio.sleep(0.01)
        assert ProductsModel.node(["speasy", second]) is None
        second_server_answers.set()
        await starting
        assert ProductsModel.node(["speasy", second, "SCM", "p"]) is not None

    asyncio.run(scenario())


def test_a_provider_failing_to_start_does_not_stop_the_others(archive):
    down, up = archive(), archive()

    def start_provider(name):
        if name == down:
            raise RuntimeError("server down")
        native.mount(_archive(name), name)

    asyncio.run(sp.start_providers([down, up], start_provider))
    assert ProductsModel.node(["speasy", up, "SCM", "p"]) is not None


def test_an_agent_describes_a_product_no_view_has_shown(archive, qtbot):
    """The tool runs in a worker, where the tree only gives the nodes that exist already."""
    from SciQLop.components.agents.tools._builder import _make_resolve_index
    name = archive()
    native.mount(_archive(name), name)
    found = []
    worker = threading.Thread(target=lambda: found.append(_make_resolve_index()(f"speasy//{name}//SCM//p")))
    worker.start()
    qtbot.waitUntil(lambda: bool(found), timeout=5000)
    worker.join()
    assert found[0][0] is not None


def test_a_speasy_without_its_native_inventory_is_refused(monkeypatch):
    """There is no second way to fill the tree: say so instead of showing an empty one."""
    from speasy.core.inventory import backend
    monkeypatch.setattr(backend, "is_native", lambda: False)
    with pytest.raises(RuntimeError, match="native store"):
        sp.mount_products()
