from PySide6.QtWidgets import QListView
from SciQLopPlots import ProductsFlatFilterModel


def measure_one_row_for_all(products_view) -> None:
    """Lay out the Products panel's search list from one row's size: it holds every product, and
    Qt otherwise measures each of them again at every style change, even while it is hidden."""
    for view in products_view.findChildren(QListView):
        if isinstance(view.model(), ProductsFlatFilterModel):
            view.setUniformItemSizes(True)
