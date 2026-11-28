"""Catalog user API — CRUD operations on SciQLop catalogs from Python/Jupyter.

Usage::

    from SciQLop.user_api.catalogs import catalogs

    # List all catalogs
    catalogs.list()

    # List the catalogs of one provider ("Catalogs (cocat-rs)" holds your own,
    # "Remote" is read-only)
    catalogs.list("Catalogs (cocat-rs)")

    # Get a catalog as a speasy Catalog object
    cat = catalogs.get("Catalogs (cocat-rs)//my_catalog")

    # Save events (creates the catalog if it doesn't exist)
    catalogs.save("Catalogs (cocat-rs)//my_catalog", [
        ("2020-01-01", "2020-01-02"),
        ("2020-02-01", "2020-02-03", {"label": "storm"}),
    ])

    # Strict create (raises ValueError if already exists)
    catalogs.create("Catalogs (cocat-rs)//new_catalog", existing_speasy_catalog)

    # Append events to an existing catalog
    catalogs.add_events("Catalogs (cocat-rs)//my_catalog", [("2020-03-01", "2020-03-02")])

    # Remove specific events (pass events from get())
    cat = catalogs.get("Catalogs (cocat-rs)//my_catalog")
    catalogs.remove_events("Catalogs (cocat-rs)//my_catalog", [cat[0]])

    # Delete an entire catalog
    catalogs.remove("Catalogs (cocat-rs)//my_catalog")

Paths use ``//`` as separator: ``"provider//optional//sub//path//catalog_name"``.
Drag-and-drop from the catalog tree generates these paths automatically. In
"Catalogs (cocat-rs)" the first folder is a project, named as the Catalogs pane
shows it (as ``catalogs.list()`` prints it) or by its id; a path without one
means your default project. Old tscat paths (``"My Catalogs//name"``) still
reach the catalogues imported from tscat.

Input data for ``save``/``create`` accepts a ``speasy.Catalog``, an iterable of
``(start, stop)`` tuples, or an iterable of ``(start, stop, meta_dict)`` tuples.
"""

from typing import Any, Iterable, Union

from speasy.products.catalog import Catalog as SpeasyCatalog, Event as SpeasyEvent

from SciQLop.user_api.catalogs._service import CatalogService
from SciQLop.user_api.catalogs._overlay import (
    CatalogOverlay,
    add_catalog_overlay,
    remove_catalog_overlay,
)

DateTimeLike = Any
CatalogInput = Union[
    SpeasyCatalog,
    Iterable[SpeasyEvent],
    Iterable[tuple[DateTimeLike, DateTimeLike]],
    Iterable[tuple[DateTimeLike, DateTimeLike, dict]],
]

catalogs = CatalogService()

__all__ = [
    "catalogs",
    "CatalogInput",
    "CatalogOverlay",
    "add_catalog_overlay",
    "remove_catalog_overlay",
]
