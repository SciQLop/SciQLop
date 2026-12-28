"""Find products by words: as they are typed, with smart search when it is on, or asked from code (a completion, a lookup)."""
from __future__ import annotations

import time

import shiboken6
from PySide6.QtCore import QCoreApplication, QEventLoop, QObject, QRunnable, QThreadPool, QTimer, Signal
from SciQLopPlots import ProductsFlatFilterModel, ProductsModel, QueryParser, ScoreMergeStrategy

from SciQLop.components import smart_search
from SciQLop.core.mime import decode_mime

_MAX_RESULTS = 50
_MIN_QUERY_LENGTH = 2
_DEBOUNCE_MS = 150
_TIMEOUT_S = 10.


def is_searchable(text: str) -> bool:
    return len(text.strip()) >= _MIN_QUERY_LENGTH


def rank_by_smart_search(model: ProductsFlatFilterModel, scores: dict) -> None:
    # Override, not the default Max: blending smart_search with the
    # native fuzzy scorer lets a leaf that's merely the corpus's best
    # NATIVE match (e.g. a coincidental literal-phrase match) tie at the
    # same normalized ceiling as smart_search's genuinely best match --
    # and since the underlying sort isn't stable, the relevant match can
    # end up buried behind an unrelated one. Once smart_search has an
    # opinion, it should be the sole authority.
    model.set_signal_enabled("smart_search", True)
    model.set_score_merge_strategy(ScoreMergeStrategy.Override)
    model.set_override_signal("smart_search")
    model.set_external_scores("smart_search", scores)


class ProductSearch(QObject):
    found = Signal(list)  # paths, best first; again when smart search has its say
    _smart_search_scores_ready = Signal(int, dict)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._text = ""
        self._latest_smart_search_request_id = 0
        self._smart_search_busy = False
        self._smart_search_pending_text = None
        self._filter_model: ProductsFlatFilterModel | None = None
        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(_DEBOUNCE_MS)
        self._debounce.timeout.connect(self._run_query)
        self._smart_search_scores_ready.connect(self._apply_smart_search_scores)

    def search(self, text: str) -> None:
        self._text = text.strip()
        if is_searchable(self._text):
            self._debounce.start()
        else:
            self.stop()

    def stop(self) -> None:
        self._text = ""
        self._debounce.stop()
        self._smart_search_pending_text = None
        self._latest_smart_search_request_id += 1  # invalidate any in-flight/pending query

    def _ensure_filter_model(self) -> ProductsFlatFilterModel:
        # Built on the first query, not in __init__: every proxy re-scores the
        # whole product tree on each ProductsModel change, so one per panel that
        # is never searched is pure overhead (and grows with the panel count).
        if self._filter_model is None:
            self._filter_model = ProductsFlatFilterModel(ProductsModel.instance())
            self._filter_model.layoutChanged.connect(self._on_filter_ready)
            self._filter_model.modelReset.connect(self._on_filter_ready)
        return self._filter_model

    def _run_query(self) -> None:
        self._ensure_filter_model().set_query(QueryParser.parse(self._text))
        if smart_search.is_enabled():
            self._request_smart_search(self._text)

    def _request_smart_search(self, text: str) -> None:
        # Single-flight, like SmartSearchRegistry's own reindex-job dispatch
        # (_trigger_reindex's job_id-busy-gate + dirty-flag-coalesce): at
        # most one query actually runs at a time. A request that arrives
        # while busy just replaces any earlier still-pending one instead of
        # spawning a second concurrent task -- real score_query() calls take
        # ~150-210ms against the real corpus, comfortably longer than the UI
        # debounce, so without this an edit spaced just past the debounce
        # but inside that window used to race a still-running older query.
        if self._smart_search_busy:
            self._smart_search_pending_text = text
            return
        self._dispatch_smart_search(text)

    def _dispatch_smart_search(self, text: str) -> None:
        self._smart_search_busy = True
        self._latest_smart_search_request_id += 1
        request_id = self._latest_smart_search_request_id
        search = self
        emit_ready = self._smart_search_scores_ready.emit

        class _QueryTask(QRunnable):
            def run(self):
                scores = smart_search.query("products", text)
                if shiboken6.isValid(search):
                    emit_ready(request_id, scores)

        QThreadPool.globalInstance().start(_QueryTask())

    def _apply_smart_search_scores(self, request_id: int, scores: dict) -> None:
        self._smart_search_busy = False
        if self._smart_search_pending_text is not None:
            pending, self._smart_search_pending_text = self._smart_search_pending_text, None
            self._dispatch_smart_search(pending)
            return
        if request_id < self._latest_smart_search_request_id:
            return  # superseded (e.g. query cleared) while in flight
        rank_by_smart_search(self._ensure_filter_model(), scores)

    def _on_filter_ready(self) -> None:
        if self._filter_model is None or not self._text:
            return
        indices = [self._filter_model.index(i, 0) for i in range(min(self._filter_model.rowCount(), _MAX_RESULTS))]
        mime = self._filter_model.mimeData(indices) if indices else None
        self.found.emit(list(decode_mime(mime) or []) if mime is not None else [])


def wait_for_results(flat, flags=QEventLoop.ProcessEventsFlag.AllEvents) -> None:
    """Run the event loop until *flat* has all its results: they come from a background search."""
    deadline = time.monotonic() + _TIMEOUT_S
    while flat.searching() and time.monotonic() < deadline:
        QCoreApplication.processEvents(flags)
        time.sleep(0.001)


def matching_paths(flat, query: str, max_results: int, smart_scores: dict | None = None, **kwargs) -> list[list[str]]:
    """Paths of the products matching *query* (search bar syntax), best first. Main thread only."""
    flat.set_query(QueryParser.parse(query))
    if smart_scores:
        rank_by_smart_search(flat, smart_scores)
    wait_for_results(flat, **kwargs)
    count = min(flat.rowCount(), max_results)
    if count == 0:
        return []
    return ProductsModel.decode_mime_data(flat.mimeData([flat.index(i, 0) for i in range(count)]))
