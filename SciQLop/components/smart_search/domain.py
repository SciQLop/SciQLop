"""SearchDomain contract: describes a searchable topic/corpus for the smart
search registry. Deliberately plain (path_key, raw_text) pairs rather than a
live model-node reference, so index/query never need to touch a
Shiboken-wrapped C++ object on the hot per-query path."""
from operator import attrgetter
from typing import Callable, Iterable, NamedTuple, Protocol, Union, runtime_checkable

from SciQLop.core.extensions import ExtensionPoint, declare


class NodeSnapshot(NamedTuple):
    path_key: str
    raw_text: str


@runtime_checkable
class SearchDomain(Protocol):
    """snapshot() is called on the GUI thread. When reading everything takes long, it returns a function doing it,
    called on a worker thread.

    A domain which can already rank its entries by words has a method
    `word_scores(text) -> {path_key: raw score}`, called on any thread: no index of them is built then."""
    name: str

    def snapshot(self) -> Union[Iterable[NodeSnapshot], Callable[[], Iterable[NodeSnapshot]]]:
        ...


SEARCH_DOMAINS = declare(ExtensionPoint("sciqlop.search_domains", SearchDomain, what="search domain",
                                        key=attrgetter("name"), doc="Smart-search domains by name."))
