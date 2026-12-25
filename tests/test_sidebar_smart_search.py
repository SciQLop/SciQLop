"""Tests for wiring SciQLopPlots' ProductsView (the sidebar Products
browser) to components/smart_search/ -- the counterpart of
test_product_search_overlay.py's smart-search coverage, but for the sidebar
tree instead of the empty-panel popup. See docs/superpowers/specs/
2026-07-21-productsview-score-passthrough-design.md."""
import uuid
from unittest.mock import patch

import shiboken6
from PySide6.QtCore import QCoreApplication, QThreadPool
from PySide6.QtWidgets import QListView, QTextEdit

from SciQLopPlots import (
    ProductsFlatFilterModel, ProductsModel, ProductsModelNode,
    ProductsModelNodeType, ParameterType, ProductsView, ScoreMergeStrategy,
)

import SciQLop.components.products.sidebar_smart_search as mod


def _flush(qtbot):
    qtbot.wait(200)  # ProductsView's query bar debounces free_text_query_changed
    for _ in range(10):
        QCoreApplication.processEvents()


def _list_view_model(view):
    return next(
        lv.model() for lv in view.findChildren(QListView)
        if isinstance(lv.model(), ProductsFlatFilterModel))


def _visible_names(model):
    return [model.data(model.index(i, 0)) for i in range(model.rowCount())]


def _listed(view):
    """The names listed once the scores apply: before that the list can hold every product of the
    shared main window, too many to read at each turn of a wait."""
    model = _list_view_model(view)
    return _visible_names(model) if model.rowCount() < 100 else []


def _wait_until_visible(qtbot, view, name):
    """The flat filter model rebuilds incrementally; with the shared main
    window's real product inventory loaded, a fixed number of event-loop
    pumps is not enough for a synthetic leaf to show up. Search for a rare word:
    a common one takes over 10 s on a busy CI machine."""
    qtbot.waitUntil(lambda: name in _listed(view), timeout=10000)


def _wait_until_filtered(qtbot, view, shown, hidden):
    """Before the filter is applied everything is listed, *shown* and *hidden* alike."""
    def filtered():
        names = _listed(view)
        return shown in names and hidden not in names
    qtbot.waitUntil(filtered, timeout=10000)


class TestSidebarSmartSearchWiring:
    def test_query_changed_dispatches_and_scores_surface_a_match(self, qtbot):
        token = uuid.uuid4().hex[:8]
        model = ProductsModel.instance()
        root = ProductsModelNode(f"SidebarSmartSearchRoot_{token}")
        leaf = ProductsModelNode(
            "acronym_only", "test", {"description": "totally unrelated text"},
            ProductsModelNodeType.PARAMETER, ParameterType.Scalar)
        root.add_child(leaf)
        model.add_node([], root)
        path_key = " ".join(leaf.path())

        view = ProductsView()
        qtbot.addWidget(view)
        mod.setup_sidebar_smart_search(view)

        with patch.object(mod.smart_search, "is_enabled", return_value=True), \
             patch.object(mod.smart_search, "query",
                           return_value={path_key: 100.0}) as mock_query:
            view.findChild(QTextEdit).setPlainText(token)
            _flush(qtbot)

        mock_query.assert_called_once_with("products", token)
        _wait_until_visible(qtbot, view, "acronym_only")

    def test_scores_use_override_not_max(self, qtbot):
        # Regression, found live 2026-07-21: "MMS spacecraft 1 magnetic
        # field" surfaced 32 REACH cubesats (a literal-phrase match in their
        # shared metadata -- the corpus's single best NATIVE fuzzy match)
        # tied at 100% with the genuinely-relevant MMS entries (smart
        # search's own best match), and since the underlying sort isn't
        # stable, MMS was invisible in the visible slice. Default Max merge
        # normalizes each signal independently to its own max, so an
        # unrelated-but-native-best leaf and the true smart-search target
        # can both reach the ceiling. Override makes smart_search the sole
        # authority once it has an opinion: a leaf with no smart_search
        # score is excluded outright instead of competing on its native
        # score.
        token = uuid.uuid4().hex[:8]
        model = ProductsModel.instance()
        root = ProductsModelNode(f"SidebarOverrideRoot_{token}")
        native_best = ProductsModelNode(
            "native_best", "test", {"description": token},
            ProductsModelNodeType.PARAMETER, ParameterType.Scalar)
        target = ProductsModelNode(
            "smart_target", "test", {"description": "totally unrelated text"},
            ProductsModelNodeType.PARAMETER, ParameterType.Scalar)
        root.add_child(native_best)
        root.add_child(target)
        model.add_node([], root)
        target_key = " ".join(target.path())

        view = ProductsView()
        qtbot.addWidget(view)
        mod.setup_sidebar_smart_search(view)

        with patch.object(mod.smart_search, "is_enabled", return_value=True), \
             patch.object(mod.smart_search, "query", return_value={target_key: 100.0}):
            view.findChild(QTextEdit).setPlainText(token)
            _flush(qtbot)

        _wait_until_filtered(qtbot, view, shown="smart_target", hidden="native_best")

    def test_clearing_query_reverts_merge_strategy_to_max(self, qtbot):
        # Safety net for the Override fix above: Override + a disabled
        # override_signal makes every leaf resolve to "no match" for a
        # NON-empty query, but an empty query bypasses scoring entirely
        # regardless of strategy (verified empirically) -- so this doesn't
        # blank the tree today. Still, leaving Override engaged with no
        # active smart_search score is a footgun for the next query if
        # something re-enables the signal without also fixing the
        # strategy -- revert defensively so plain Max is what a fresh query
        # starts from.
        view = ProductsView()
        qtbot.addWidget(view)
        mod.setup_sidebar_smart_search(view)

        with patch.object(mod.smart_search, "is_enabled", return_value=True), \
             patch.object(mod.smart_search, "query", return_value={}):
            bar = view.findChild(QTextEdit)
            bar.setPlainText("magnetic field")
            _flush(qtbot)
            assert view.score_merge_strategy() == ScoreMergeStrategy.Override

            bar.setPlainText("")
            _flush(qtbot)
            assert view.score_merge_strategy() == ScoreMergeStrategy.Max

    def test_not_dispatched_when_smart_search_disabled(self, qtbot):
        view = ProductsView()
        qtbot.addWidget(view)
        mod.setup_sidebar_smart_search(view)

        with patch.object(mod.smart_search, "is_enabled", return_value=False), \
             patch.object(mod.smart_search, "query") as mock_query:
            view.findChild(QTextEdit).setPlainText("magnetic field")
            _flush(qtbot)

        mock_query.assert_not_called()

    def test_clearing_query_disables_the_signal(self, qtbot):
        view = ProductsView()
        qtbot.addWidget(view)
        mod.setup_sidebar_smart_search(view)

        with patch.object(mod.smart_search, "is_enabled", return_value=True), \
             patch.object(mod.smart_search, "query", return_value={}):
            bar = view.findChild(QTextEdit)
            bar.setPlainText("magnetic field")
            _flush(qtbot)
            assert view.signal_enabled("smart_search") is True

            bar.setPlainText("")
            _flush(qtbot)
            assert view.signal_enabled("smart_search") is False

    def test_rapid_edits_while_busy_coalesce_to_only_the_latest(self, qtbot):
        # Real bug report: editing a query quickly enough to space edits
        # further apart than the debounce (~150ms) but closer together
        # than score_query()'s own real latency (~150-210ms, measured
        # against the real corpus) let multiple concurrent dispatches
        # race, and whichever one *completed* last won regardless of
        # dispatch order -- e.g. toggling "MMS1 ion flux" <-> "MMS1 ions
        # flux". Fix: single-flight dispatch, mirroring
        # SmartSearchRegistry's own reindex-job pattern
        # (_trigger_reindex's job_id-busy-gate + dirty-flag-coalesce) --
        # at most one query actually runs at a time; anything requested
        # while busy replaces any earlier still-pending request instead of
        # spawning a second concurrent task, and only the latest pending
        # text is ever dispatched once the current one finishes.
        token = uuid.uuid4().hex[:8]
        model = ProductsModel.instance()
        root = ProductsModelNode(f"CoalesceRoot_{token}")
        mid_leaf = ProductsModelNode(
            "mid_leaf", "test", {"description": "totally unrelated text"},
            ProductsModelNodeType.PARAMETER, ParameterType.Scalar)
        final_leaf = ProductsModelNode(
            "final_leaf", "test", {"description": "totally unrelated text"},
            ProductsModelNodeType.PARAMETER, ParameterType.Scalar)
        root.add_child(mid_leaf)
        root.add_child(final_leaf)
        model.add_node([], root)
        mid_key = " ".join(mid_leaf.path())
        final_key = " ".join(final_leaf.path())

        view = ProductsView()
        qtbot.addWidget(view)
        mod.setup_sidebar_smart_search(view)

        queued = []
        queried_texts = []
        responses = {"a": {"a_key_unused": 1.0}, "ab": {mid_key: 100.0}, "abc": {final_key: 100.0}}

        def fake_query(domain, text):
            queried_texts.append(text)
            return responses[text]

        with patch.object(mod.smart_search, "is_enabled", return_value=True), \
             patch.object(mod.smart_search, "query", side_effect=fake_query), \
             patch.object(QThreadPool.globalInstance(), "start", side_effect=lambda r: queued.append(r)):
            bar = view.findChild(QTextEdit)
            bar.setPlainText("a")
            _flush(qtbot)
            assert len(queued) == 1  # first dispatch goes out immediately

            bar.setPlainText("ab")
            _flush(qtbot)
            bar.setPlainText("abc")
            _flush(qtbot)
            assert len(queued) == 1  # "ab"/"abc" coalesced into pending, no new dispatch yet

            queued[0].run()  # the in-flight "a" query finishes
            assert len(queued) == 2  # its completion immediately dispatches the latest pending
            queued[1].run()
            _flush(qtbot)

        assert queried_texts == ["a", "abc"]  # "ab" was superseded before ever being queried
        _wait_until_filtered(qtbot, view, shown="final_leaf", hidden="mid_leaf")

    def test_scores_arriving_while_the_list_fills_still_filter_it(self, qtbot):
        # SciQLopPlots 0.53.1 kept what was listed before the scores came, matching or not.
        def leaf(name):
            return ProductsModelNode(name, "test", {"description": "unrelated"},
                                     ProductsModelNodeType.PARAMETER, ParameterType.Scalar)
        model = ProductsModel.instance()
        root = ProductsModelNode(f"LateScoresRoot_{uuid.uuid4().hex[:8]}")
        good = leaf("abc_good")
        for node in (*(leaf(f"abc_{i}") for i in range(30000)), good):
            root.add_child(node)
        model.add_node([], root)
        good_key = " ".join(good.path())

        view = ProductsView()
        qtbot.addWidget(view)
        mod.setup_sidebar_smart_search(view)
        queued = []
        with patch.object(mod.smart_search, "is_enabled", return_value=True), \
             patch.object(mod.smart_search, "query", return_value={good_key: 100.0}), \
             patch.object(QThreadPool.globalInstance(), "start", side_effect=queued.append):
            view.findChild(QTextEdit).setPlainText("abc")
            listed = _list_view_model(view)
            while not (queued and listed.rowCount()):
                QCoreApplication.processEvents()
            assert "abc_good" not in _visible_names(listed)  # still filling
            queued[0].run()
        try:
            qtbot.waitUntil(lambda: _visible_names(listed) == ["abc_good"], timeout=10000)
        finally:
            model.remove_node(root.path())

    def test_clearing_query_while_in_flight_discards_the_stale_result(self, qtbot):
        # If the query is cleared (e.g. user deletes all text) while a
        # smart search request is still in flight, the eventually-arriving
        # result must not resurrect scores for a query that's no longer
        # active.
        token = uuid.uuid4().hex[:8]
        model = ProductsModel.instance()
        root = ProductsModelNode(f"ClearWhileBusyRoot_{token}")
        leaf = ProductsModelNode(
            "leaf", "test", {"description": "totally unrelated text"},
            ProductsModelNodeType.PARAMETER, ParameterType.Scalar)
        root.add_child(leaf)
        model.add_node([], root)
        path_key = " ".join(leaf.path())

        view = ProductsView()
        qtbot.addWidget(view)
        mod.setup_sidebar_smart_search(view)

        queued = []
        with patch.object(mod.smart_search, "is_enabled", return_value=True), \
             patch.object(mod.smart_search, "query", return_value={path_key: 100.0}), \
             patch.object(QThreadPool.globalInstance(), "start", side_effect=lambda r: queued.append(r)):
            bar = view.findChild(QTextEdit)
            bar.setPlainText("magnetic field")
            _flush(qtbot)
            assert len(queued) == 1

            bar.setPlainText("")
            _flush(qtbot)

            queued[0].run()  # the now-superseded (cleared) query finishes late

        # Clearing the query already reverts these two; the point of this
        # test is that the late stale result must not flip them back.
        assert view.score_merge_strategy() == ScoreMergeStrategy.Max
        assert view.signal_enabled("smart_search") is False

    def test_scores_not_applied_when_view_destroyed(self, qtbot):
        view = ProductsView()
        qtbot.addWidget(view)
        mod.setup_sidebar_smart_search(view)

        errors = []

        def run_inline(runnable):
            try:
                runnable.run()
            except Exception as exc:
                errors.append(exc)

        with patch.object(mod.smart_search, "is_enabled", return_value=True), \
             patch.object(mod.smart_search, "query", return_value={"a": 99.0}), \
             patch.object(shiboken6, "isValid", return_value=False), \
             patch.object(QThreadPool.globalInstance(), "start", side_effect=run_inline):
            view.findChild(QTextEdit).setPlainText("magnetic field")
            _flush(qtbot)

        assert errors == []
