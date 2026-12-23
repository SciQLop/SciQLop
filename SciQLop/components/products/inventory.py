"""How the products rank in smart search: the texts it reads, and their word scores."""
from SciQLopPlots import ProductsModel
from speasy_inventory_store import Inventory, NativeStore

from SciQLop.components.smart_search.domain import NodeSnapshot
from SciQLop.core.products_inventory import INVENTORY

_PLUGINS = "plugins"


def product_nodes(texts: dict) -> list[NodeSnapshot]:
    """corpus_snapshot()'s key is the clean mission/instrument/variable
    path (e.g. "root speasy cda MMS MMS1 FGM ..."); its value is verbose
    CDF metadata (CATDESC/FIELDNAM/UNITS/...) with no mission/instrument
    names in it. Prepending the path gives the embedding model the
    clean hierarchy alongside the descriptive metadata -- embedding
    metadata alone buried mission-specific queries under generically-
    named fields from unrelated missions (measured against a real
    product catalog)."""
    return [NodeSnapshot(path_key, f"{path_key} {text}") for path_key, text in texts.items()]


def inventory_nodes() -> list[NodeSnapshot]:
    """For any thread: it takes about a second."""
    return product_nodes(ProductsModel.inventory_texts(INVENTORY, "root"))


def _searchable(texts: dict) -> NativeStore:
    store = NativeStore()
    root = store.add(None, "", _PLUGINS, "SpeasyIndex", "", "", None)
    for path_key, text in texts.items():
        store.add(root, path_key, path_key, "VirtualProduct", "", "", {"text": text})
    store.finish()
    return store


class WordRanking:
    """Every product scored as in a single corpus, those plugins put in the tree themselves included."""

    def __init__(self):
        self._everything = Inventory()
        self._everything.attach("root", INVENTORY)

    def set_plugin_products(self, texts: dict) -> None:
        self._everything.attach(_PLUGINS, _searchable(texts))

    def scores(self, text: str) -> dict[str, float]:
        """Raw BM25 score of the products holding a word of `text`, by path key."""
        prefix = f" {_PLUGINS} "
        return {path.removeprefix(prefix).lstrip(): score
                for path, score in ProductsModel.inventory_word_scores(self._everything, "", text).items()}
