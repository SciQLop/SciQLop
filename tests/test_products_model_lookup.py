"""core.models reaches the products model through ProductsModel.instance() on every call.

The model's shared Python wrapper can be marked deleted while the C++ model lives on: a Python-side proxy given the
model with setSourceModel takes the wrapper down when the proxy dies. A wrapper kept from import time then raised
"Internal C++ object (ProductsModel) already deleted" from a %%vp cell (macOS), while ProductsModel.instance() at
the same C++ address was valid.
"""
from SciQLop.core import models


class _Model:
    def __init__(self):
        self.added, self.removed = [], []

    def add_node(self, path, node):
        self.added.append((path, node))
        return True

    def remove_node(self, path):
        self.removed.append(path)


def test_add_and_remove_reach_the_current_model(qapp, monkeypatch):
    current = _Model()
    monkeypatch.setattr(models.ProductsModel, "instance", staticmethod(lambda: current))
    models.add_product_node(["pm_lookup"], "folder")
    models.remove_product_node(["pm_lookup", "folder"])
    assert [path for path, _ in current.added] == [["pm_lookup"]]
    assert current.removed == [["pm_lookup", "folder"]]


def test_a_published_product_is_in_the_tree_at_once_and_leaves_no_folder_behind(qapp):
    from SciQLopPlots import ParameterType, ProductsModel
    publish = lambda provider, **kw: models.add_product_node(
        ["", "pm_own"], "leaf", provider, {"components": ("x", "y")}, models.ProductsModelNodeType.PARAMETER,
        ParameterType.Multicomponents, **kw)
    publish("first")
    publish("second", display_name="Pretty")
    node = ProductsModel.node(["pm_own", "leaf"])
    assert (node.provider(), node.display_name(), node.parameter_type()) == (
        "second", "Pretty", ParameterType.Multicomponents)
    assert node.metadata() == {"components": ["x", "y"]}
    models.remove_product_node(["root", "pm_own", "leaf"])
    assert ProductsModel.node(["pm_own"]) is None


def test_the_model_s_own_remove_node_takes_a_published_product_out_for_good(qapp):
    """Notebooks call it: the row must not come back with the next change of the inventory."""
    from SciQLopPlots import ParameterType, ProductsModel
    publish = lambda name: models.add_product_node(
        ["pm_gone"], name, "p", {}, models.ProductsModelNodeType.PARAMETER, ParameterType.Scalar)
    publish("a"), publish("b")
    ProductsModel.instance().remove_node(["pm_gone", "a"])
    publish("c")
    assert sorted(n.name() for n in ProductsModel.node(["pm_gone"]).children_nodes()) == ["b", "c"]
    ProductsModel.instance().remove_node(["pm_gone"])
    publish("d")
    assert [n.name() for n in ProductsModel.node(["pm_gone"]).children_nodes()] == ["d"]
    models.remove_product_node(["pm_gone"])


def test_products_still_names_the_current_model(qapp, monkeypatch):
    current = _Model()
    monkeypatch.setattr(models.ProductsModel, "instance", staticmethod(lambda: current))
    from SciQLop.core.models import products
    assert products is current
