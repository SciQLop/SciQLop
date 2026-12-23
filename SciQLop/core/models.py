from SciQLopPlots import ParameterType, ProductsModel, ProductsModelNode, ProductsModelNodeType

from SciQLop.core import products_inventory
from SciQLop.user_api.threading import on_main_thread


def __getattr__(name):
    """`products` is looked up on each access, never kept: the one shared Python wrapper of the model can be
    marked deleted while the C++ model lives on (a Python-side proxy given it with setSourceModel takes it down
    when the proxy dies), and ProductsModel.instance() then hands out a fresh, valid wrapper."""
    if name == "products":
        return ProductsModel.instance()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


@on_main_thread
def add_product_node(path, name, provider="", metadata=None, node_type=ProductsModelNodeType.FOLDER,
                     parameter_type=ParameterType.NotAParameter, icon="", parent=None, *, display_name=None):
    """Publish a product (or, with another `node_type`, a folder) under `path`, on the GUI thread.

    Kernel-thread callers (notebook cells, agent tools) must not touch the model themselves: its signals require
    GUI-thread affinity (#138). Publishing at the same path again replaces the product.
    """
    if node_type == ProductsModelNodeType.PARAMETER:
        products_inventory.publish([*path, name], provider, metadata or {}, parameter_type, display_name)
        return
    node = ProductsModelNode(name, metadata or {}, icon, parent)
    if display_name:
        node.set_display_name(display_name)
    ProductsModel.instance().add_node(path, node)


@on_main_thread
def remove_product_node(path: list[str]) -> None:
    """Remove the product at `path`, or all of a folder, on the GUI thread. A path with no node is ignored."""
    ProductsModel.instance().remove_node(path)
