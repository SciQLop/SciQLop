"""speasy's products fill in after the window shows: one archive at a time, each as soon as its server
answered, so a slow or dead server holds back neither the window nor the archives before it."""
import asyncio
import threading
from types import SimpleNamespace

from SciQLopPlots import ProductsModel, ProductsModelNode

from SciQLop.plugins.speasy_provider.speasy_provider import fill_in_products
from .test_ancestor_description import FakeFolder, FakeParameterIndex, fake_speasy_classes  # noqa: F401

ROOT = "speasy_fill_in_test"


def _archive(name):
    return FakeFolder(name, ds=FakeFolder("ds", p=FakeParameterIndex(f"{name}_p", catdesc="c", fieldnam="f")))


def test_each_archive_shows_once_its_server_answered(qtbot, fake_speasy_classes):  # noqa: F811
    tree = SimpleNamespace()
    second_server_answers = threading.Event()

    def start_provider(name):
        if name == "b":
            second_server_answers.wait(10)
        setattr(tree, name, _archive(name))

    async def scenario():
        filling = asyncio.ensure_future(fill_in_products(["a", "b"], start_provider, tree, under=[ROOT]))
        while ProductsModel.node([ROOT, "a"]) is None and not filling.done():
            await asyncio.sleep(0.01)
        assert ProductsModel.node([ROOT, "a", "ds", "p"]) is not None
        assert ProductsModel.node([ROOT, "b"]) is None
        second_server_answers.set()
        await filling
        assert ProductsModel.node([ROOT, "b", "ds", "p"]) is not None

    ProductsModel.instance().add_node([], ProductsModelNode(ROOT, {}))
    try:
        asyncio.run(scenario())
    finally:
        ProductsModel.instance().remove_node([ROOT])


def test_a_provider_failing_to_start_does_not_stop_the_others(qtbot, fake_speasy_classes):  # noqa: F811
    tree = SimpleNamespace()

    def start_provider(name):
        if name == "a":
            raise RuntimeError("server down")
        setattr(tree, name, _archive(name))

    ProductsModel.instance().add_node([], ProductsModelNode(ROOT, {}))
    try:
        asyncio.run(fill_in_products(["a", "b"], start_provider, tree, under=[ROOT]))
        assert ProductsModel.node([ROOT, "b", "ds", "p"]) is not None
    finally:
        ProductsModel.instance().remove_node([ROOT])


def test_without_an_event_loop_the_products_are_loaded_at_once(qtbot, fake_speasy_classes):  # noqa: F811
    """The test suite builds its window outside the app's event loop: nothing would ever run a task."""
    from SciQLop.plugins.speasy_provider.speasy_provider import fill_in_products_now
    tree = SimpleNamespace()
    ProductsModel.instance().add_node([], ProductsModelNode(ROOT, {}))
    try:
        fill_in_products_now(["a"], lambda name: setattr(tree, name, _archive(name)), tree, under=[ROOT])
        assert ProductsModel.node([ROOT, "a", "ds", "p"]) is not None
    finally:
        ProductsModel.instance().remove_node([ROOT])


class _Provided(FakeParameterIndex):
    def __init__(self, uid, provider):
        super().__init__(uid, catdesc="c", fieldnam="f")
        self._provider = provider

    def spz_provider(self):
        return self._provider


def test_3dview_rotation_matrices_stay_out_of_the_products_tree(qtbot, fake_speasy_classes):  # noqa: F811
    """speasy 1.11 lists 3DView's frame transforms as products: SciQLop reads them for frames, they are no plot."""
    from SciQLop.plugins.speasy_provider.speasy_provider import fill_in_products_now
    tree = SimpleNamespace()
    threedview = FakeFolder(
        "cdpp3dview",
        Trajectories=FakeFolder("Trajectories", MMS1=_Provided("MMS1", "cdpp3dview")),
        Transforms=FakeFolder("Transforms", GSE=_Provided("Transforms/GSE", "cdpp3dview")))
    other = FakeFolder("amda", Transforms=FakeFolder("Transforms", GSE=_Provided("Transforms/GSE", "amda")))
    ProductsModel.instance().add_node([], ProductsModelNode(ROOT, {}))
    try:
        fill_in_products_now(["cdpp3dview", "amda"], lambda name: setattr(tree, name, {
            "cdpp3dview": threedview, "amda": other}[name]), tree, under=[ROOT])
        assert ProductsModel.node([ROOT, "cdpp3dview", "Trajectories", "MMS1"]) is not None
        assert ProductsModel.node([ROOT, "cdpp3dview", "Transforms"]) is None
        assert ProductsModel.node([ROOT, "amda", "Transforms", "GSE"]) is not None
    finally:
        ProductsModel.instance().remove_node([ROOT])
