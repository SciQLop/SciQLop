"""The one inventory the products tree shows: SciQLop's own products, and Speasy's inventory attached inside it.

SciQLopPlots mounts it at the root of the tree and reads it as any Speasy inventory; one search covers everything."""
from functools import cache

from SciQLopPlots import ParameterType, ProductsModel
from speasy_inventory_store import Inventory, NativeStore

INVENTORY = Inventory()
_published: set[tuple[str, ...]] = set()

DATA_ARCHIVE_DESCRIPTIONS = {
    "amda": "AMDA — Automated Multi-Dataset Analysis (CDPP, France)",
    "cda": "CDAWeb — NASA Coordinated Data Analysis Web",
    "csa": "CSA — ESA Cluster Science Archive",
    "ssc": "SSCWeb — NASA Satellite Situation Center (orbits)",
    "archive": "Local archive files",
    "cdpp3dview": "3DView (CDPP) orbits and ephemeris",
    "uiowaephtool": "University of Iowa ephemeris tool",
    "hapi": "HAPI servers",
    "virtual": "Speasy's virtual products",
}
_ARCHIVE_ICONS = {
    "amda": "amda",
    "ssc": "nasa",
    "cdaweb": "nasa",
    "cda": "nasa",
    "csa": "cluster",
    "archive": "archive",
    "uiowaephtool": "uiowaephtool",
}
_FOLDERS = {"speasy": {"icon": "speasy"},
            **{f"speasy//{name}": {"description": description, "icon": _ARCHIVE_ICONS.get(name, "")}
               for name, description in DATA_ARCHIVE_DESCRIPTIONS.items()}}


def _withdraw(path: list[str]) -> None:
    """What the products tree asks for a node that `ProductsModel.remove_node` can't remove by itself."""
    for keys in [keys for keys in _published if list(keys[:len(path)]) == path]:
        INVENTORY.remove(list(keys))
        _published.discard(keys)


@cache
def show() -> None:
    """Main thread only. The first call puts the inventory in the products tree."""
    model = ProductsModel.instance()
    model.mount_inventory([], INVENTORY, _FOLDERS)
    model.removal_requested.connect(_withdraw)


def _description(provider: str, metadata: dict, parameter_type: ParameterType, display_name) -> NativeStore:
    store = NativeStore()
    store.add(None, "", "", "VirtualProduct", provider, "",
              {**metadata, "_parameter_type": parameter_type.name,
               **({"_display_name": display_name} if display_name else {})})
    store.finish()
    return store


def publish(path: list[str], provider: str, metadata: dict, parameter_type: ParameterType, display_name=None) -> None:
    show()
    keys = [key for key in path if key]
    INVENTORY.add(keys, _description(provider, metadata, parameter_type, display_name))
    _published.add(tuple(keys))
    ProductsModel.node(keys)  # the tree would follow at the next turn of the event loop; a lookup makes it follow now
