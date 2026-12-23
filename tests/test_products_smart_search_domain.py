from unittest.mock import MagicMock, patch

import pytest

from SciQLop.components.smart_search.domain import NodeSnapshot


def test_snapshot_prepends_path_key_to_raw_text_for_embedding():
    """corpus_snapshot()'s key (path_key) is the clean mission/instrument/
    variable hierarchy (e.g. "root speasy cda MMS MMS1 FGM ..."); its value
    (raw_text) is verbose CDF metadata (CATDESC/FIELDNAM/UNITS/...) with no
    mission/instrument names in it at all. Embedding raw_text alone was
    measured (real user report, real product catalog) to bury mission-
    specific queries under generic same-named fields from other missions --
    prepending path_key gives the embedding model the clean hierarchy
    alongside the descriptive metadata, without discarding either."""
    import SciQLop.components.products.smart_search_domain as mod

    fake_flat_model = MagicMock()
    fake_flat_model.corpus_snapshot.return_value = {"a": "text a", "b": "text b"}

    with patch.object(mod, "ProductsFlatFilterModel", return_value=fake_flat_model), \
         patch.object(mod, "ProductsModel") as mock_products_model:
        mock_products_model.instance.return_value = MagicMock()
        domain = mod.ProductsDomain()
        with patch.object(mod, "inventory_nodes", return_value=[NodeSnapshot("c", "c text c")]):
            result = domain.snapshot()()

    assert domain.name == "products"
    assert set(result) == {NodeSnapshot("a", "a text a"), NodeSnapshot("b", "b text b"),
                           NodeSnapshot("c", "c text c")}


def test_domain_notifies_registry_on_products_model_changes():
    import SciQLop.components.products.smart_search_domain as mod

    fake_products_model = MagicMock()
    with patch.object(mod, "ProductsFlatFilterModel", return_value=MagicMock()), \
         patch.object(mod, "ProductsModel") as mock_products_model, \
         patch.object(mod, "notify_changed") as mock_notify:
        mock_products_model.instance.return_value = fake_products_model
        mod.ProductsDomain()

        fake_products_model.rowsInserted.connect.assert_called_once()
        fake_products_model.rowsRemoved.connect.assert_called_once()
        fake_products_model.modelReset.connect.assert_called_once()
        fake_products_model.inventory_changed.connect.assert_called_once()

        on_changed = fake_products_model.rowsInserted.connect.call_args[0][0]
        on_changed()
    mock_notify.assert_called_once_with("products")


def test_register_smart_search_domain_registers_with_facade():
    import SciQLop.components.products.smart_search_domain as mod

    with patch.object(mod, "ProductsFlatFilterModel", return_value=MagicMock()), \
         patch.object(mod, "ProductsModel") as mock_products_model, \
         patch.object(mod, "register_domain") as mock_register:
        mock_products_model.instance.return_value = MagicMock()
        mod.register_smart_search_domain()

    mock_register.assert_called_once()
    registered = mock_register.call_args[0][0]
    assert isinstance(registered, mod.ProductsDomain)


def test_the_products_domain_is_owned_by_sciqlop(qapp):
    import SciQLop.components.products.smart_search_domain as mod
    from SciQLop.components.smart_search.domain import SEARCH_DOMAINS

    with patch.object(mod, "ProductsFlatFilterModel", return_value=MagicMock()), \
         patch.object(mod, "ProductsModel") as mock_products_model, \
         patch("SciQLop.components.smart_search._get_registry", return_value=MagicMock()):
        mock_products_model.instance.return_value = MagicMock()
        try:
            mod.register_smart_search_domain()
            assert SEARCH_DOMAINS.owner_of("products") == "sciqlop"
        finally:
            SEARCH_DOMAINS.remove("products") if "products" in SEARCH_DOMAINS else None


def test_every_product_is_ranked_as_in_one_corpus(qtbot):
    """Speasy's, SciQLop's own and those of a plugin: each scores what it does in one index built over everything."""
    from SciQLopPlots import ParameterType, ProductsModel, ProductsModelNode, ProductsModelNodeType
    from speasy_inventory_store import Inventory, NativeStore
    from SciQLop.components.products.smart_search_domain import ProductsDomain
    from SciQLop.components.smart_search import bm25_index
    from SciQLop.core.models import add_product_node, remove_product_node
    from SciQLop.core.products_inventory import INVENTORY

    archive = NativeStore()
    root = archive.add(None, "", "cda", "SpeasyIndex", "cda", "cda", None)
    fgm = archive.add(root, "fgm", "fgm", "SpeasyIndex", "cda", "fgm", {})
    for i in range(300):
        about = "xenon" if i % 10 == 0 else "krypton"
        archive.add(fgm, f"p{i}", f"p{i}", "ParameterIndex", "cda", f"fgm/p{i}",
                    {"CATDESC": f"{about} measured in the frame of the spacecraft with a long explanation"})
    archive.finish()
    speasy = Inventory()
    speasy.attach("cda", archive)
    INVENTORY.attach("ranking_test", speasy)
    add_product_node(["ranked"], "xenon", "mine", {"description": "own"}, ProductsModelNodeType.PARAMETER,
                     ParameterType.Scalar)
    ProductsModel.instance().add_node(["ranked_by_plugin"], ProductsModelNode(
        "xenon", "plugin", {}, ProductsModelNodeType.PARAMETER, ParameterType.Scalar))
    try:
        domain = ProductsDomain()
        everything = domain.snapshot()()
        scores = domain.word_scores("xenon krypton")
        assert {"root ranked xenon", "root ranked_by_plugin xenon", "root ranking_test cda fgm p0"} <= set(scores)
        assert set(scores) <= {n.path_key for n in everything}
        whole = bm25_index.score(bm25_index.build(everything), "xenon krypton")
        assert scores == pytest.approx(whole, rel=0.1)
        assert set(sorted(scores, key=scores.get)[-2:]) == {"root ranked xenon", "root ranked_by_plugin xenon"}
    finally:
        INVENTORY.detach("ranking_test")
        remove_product_node(["ranked", "xenon"])
        remove_product_node(["ranked_by_plugin"])
