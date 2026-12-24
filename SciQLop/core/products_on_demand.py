"""HAPI servers and datasets that Speasy fills only when needed: without its proxy, or for a server the proxy lacks.

The products tree shows them empty; opening one there loads it. Code naming a product, such as a template, a notebook
cell or an agent tool, first has what leads to it loaded: a server's list of datasets, then the dataset's parameters.
Each takes about a second, much more when a server is down, hence never on the GUI thread while something else can wait."""
from __future__ import annotations

import asyncio
import functools
import threading
from functools import cache
from typing import Callable, Iterable

from urllib3.exceptions import HTTPError

from SciQLop.components import sciqlop_logging
from SciQLop.user_api.threading import invoke_on_main_thread

log = sciqlop_logging.getLogger(__name__)


def _index(product_id: str):
    import speasy as spz  # late: SciQLop first chooses where Speasy keeps its inventory
    provider, uid = product_id.split("/", 1)
    dataset = getattr(spz.inventories.flat_inventories, provider).datasets.get(uid)
    return spz.inventories.tree.__dict__[provider].__dict__[uid] if dataset is None else dataset


def _load(product_id: str, retry: bool) -> None:
    """Without *retry*, a server that failed less than a minute ago isn't asked again: that takes half a minute."""
    _index(product_id)._load(implicit=not retry)


def _model():
    from SciQLopPlots import ProductsModel  # late: it brings Qt widgets, which reading a template must not need
    return ProductsModel.instance()


def _unloaded_id(path: list[str]) -> str:
    return _model().unloaded_id(path)


def _load_way_to(path: list[str]) -> None:
    previous = None
    while product_id := invoke_on_main_thread(_unloaded_id, path):
        if product_id == previous:
            raise RuntimeError(f"{product_id} is empty, or its server failed less than a minute ago")
        _load(product_id, retry=False)
        previous = product_id


def wait(paths: Iterable[list[str]]) -> None:
    """Loads what is missing on the way to *paths*, in the calling thread. A server that fails is logged: its products
    are then not found, as any unknown product."""
    for path in paths:
        try:
            _load_way_to(path)
        except Exception as e:
            log.error(f"Could not load what leads to {'//'.join(path)}: {e}")


def _missing(paths: Iterable[list[str]]) -> list[list[str]]:
    return [path for path in paths if invoke_on_main_thread(_unloaded_id, path)]


async def loaded(paths: Iterable[list[str]]) -> None:
    """Leaves the calling thread only when there is something to load."""
    if missing := _missing(paths):
        await asyncio.get_running_loop().run_in_executor(None, wait, missing)


def when_loaded(paths: Iterable[list[str]], callback: Callable[[], None]) -> bool:
    """Main thread. Runs *callback* now, and returns True, when nothing is missing on the way to *paths*; else once it is
    loaded."""
    missing = _missing(paths)
    if missing:
        _in_background(lambda: (wait(missing), invoke_on_main_thread(callback)))
    else:
        callback()
    return not missing


def _in_background(work: Callable[[], None]) -> None:
    """A daemon thread: quitting must not wait for a server that is down."""
    threading.Thread(target=work, name="products on demand", daemon=True).start()


def _reason(error: Exception) -> str:
    if isinstance(error, (ConnectionError, TimeoutError, HTTPError)):
        return "its server does not answer. Open it again to retry."
    return str(error) or repr(error)


def _load_opened(show_error: Callable[[str], None], path: list[str], product_id: str) -> None:
    error = ""
    try:
        _load(product_id, retry=True)
    except Exception as e:
        log.error(f"Could not load {product_id}: {e!r}")
        error = _reason(e)
    invoke_on_main_thread(_finished, show_error, path, product_id, error)


def _finished(show_error: Callable[[str], None], path: list[str], product_id: str, error: str) -> None:
    _model().load_finished(path, error)
    if error:
        show_error(f"Could not load {product_id}: {error}")


@cache
def follow_the_tree(show_error: Callable[[str], None]) -> None:
    """Main thread only. From then on, opening a folder in the products tree loads it."""
    _model().load_requested.connect(
        lambda path, product_id: _in_background(functools.partial(_load_opened, show_error, path, product_id)))
