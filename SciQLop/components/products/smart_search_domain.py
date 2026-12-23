"""Registers "products" as a smart-search domain -- ProductsModel is a
shared singleton fed by speasy_provider, virtual products, and any other
plugin, so this adapter lives in components/products/ (core), not in any
one provider plugin. See docs/superpowers/specs/
2026-07-17-smart-search-component-design.md."""
from SciQLopPlots import ProductsFlatFilterModel, ProductsModel

from SciQLop.components.products.inventory import WordRanking, inventory_nodes, product_nodes
from SciQLop.components.smart_search import notify_changed, register_domain


class ProductsDomain:
    name = "products"

    def __init__(self):
        self._ranking = WordRanking()
        self._corpus_source = ProductsFlatFilterModel(ProductsModel.instance())
        model = ProductsModel.instance()
        model.rowsInserted.connect(self._on_changed)
        model.rowsRemoved.connect(self._on_changed)
        model.modelReset.connect(self._on_changed)
        model.inventory_changed.connect(self._on_changed)

    def snapshot(self):
        """What plugins put in the tree themselves is read here, the inventory in a worker."""
        texts = self._corpus_source.corpus_snapshot(False)
        self._ranking.set_plugin_products(texts)
        return lambda: product_nodes(texts) + inventory_nodes()

    def word_scores(self, text: str) -> dict:
        return self._ranking.scores(text)

    def _on_changed(self, *args) -> None:
        notify_changed(self.name)


def register_smart_search_domain() -> None:
    from SciQLop.core.extensions import owned_by
    from SciQLop.core.name_follower import CORE_OWNER
    with owned_by(CORE_OWNER):
        register_domain(ProductsDomain())
