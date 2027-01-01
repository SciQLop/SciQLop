"""The Products panel's search list holds every product: measuring each row froze the
window for about 5 s at each theme change, even with the panel closed."""
import pytest
from PySide6.QtWidgets import QListView

from .fixtures import *  # noqa: F401,F403


@pytest.fixture
def products_view(qtbot):
    from SciQLopPlots import ProductsView
    view = ProductsView(None)
    qtbot.addWidget(view)
    return view


def test_the_search_list_measures_one_row_for_all(products_view):
    from SciQLopPlots import ProductsFlatFilterModel
    from SciQLop.components.products.search_list import measure_one_row_for_all

    measure_one_row_for_all(products_view)

    lists = [v for v in products_view.findChildren(QListView) if isinstance(v.model(), ProductsFlatFilterModel)]
    assert lists and all(v.uniformItemSizes() for v in lists)


def test_the_main_window_sets_it(main_window):
    from SciQLopPlots import ProductsFlatFilterModel
    lists = [v for v in main_window.productTree.findChildren(QListView)
             if isinstance(v.model(), ProductsFlatFilterModel)]
    assert lists and all(v.uniformItemSizes() for v in lists)
