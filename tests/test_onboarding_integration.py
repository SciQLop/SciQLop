from .fixtures import *
import shiboken6


def _open_dock(main_window, name):
    main_window.dock_manager.findDockWidget(name).toggleView(True)


def _collapse(dock_widget):
    """What a tab click or the hover time-out does: collapse the panel and
    keep its side tab (toggling the view off would hide the tab as well)."""
    dock_widget.autoHideDockContainer().collapseView(True)


def _close_side_docks(main_window):
    """The session main window is shared: start every walk from the same
    closed-docks state, or a dock left open by the previous test makes a
    later 'open it' completion a no-op."""
    for name in ("Products", "Catalogs", "Settings", "Properties"):
        _collapse(main_window.dock_manager.findDockWidget(name))


def _at(controller, qtbot, step_id):
    """Wait until `step_id` is shown: the index moves synchronously, the
    step (and its completion hook-up) is entered on the next loop turn."""
    qtbot.waitUntil(lambda: controller._current_step().step_id == step_id, timeout=3000)
    qtbot.waitUntil(controller._coach_mark.isVisible, timeout=3000)


def test_getting_started_walks_end_to_end_headless(main_window, qtbot):
    """Drives the real, registered tour through every step: the two
    action steps completable headlessly (create a panel, open a dock) are
    completed for real, the rest are advanced with Next."""
    from SciQLop.components.onboarding.backend.settings import OnboardingSettings
    from SciQLop.components.onboarding.backend.targets import resolve_add_panel_button
    from SciQLop.components.onboarding.backend.registry import register_builtin_tours
    from SciQLop.components.onboarding.ui.tour_controller import run_tour

    with OnboardingSettings() as s:
        s.completed_tours = {}
    register_builtin_tours()
    _close_side_docks(main_window)
    controller = run_tour(main_window, "getting_started")
    mark = controller._coach_mark

    def at(step_id):
        _at(controller, qtbot, step_id)

    def next_():
        mark.next_clicked.emit()

    try:
        at("welcome")
        next_()
        at("create_panel")
        resolve_add_panel_button(main_window, {}).click()
        at("search_products")
        next_()
        at("navigate")
        next_()
        at("open_products")
        _open_dock(main_window, "Products")
        at("add_more_data")
        next_()
        at("properties")
        next_()
        at("open_catalogs")
        _open_dock(main_window, "Catalogs")
        at("catalog_sources")
        next_()
        at("show_catalog")
        next_()
        at("edit_events")
        next_()
        at("browse_events")
        next_()
        at("settings")
        next_()
        at("finish")
        assert mark.bubble._next_button.text() == "Done"
        next_()
        qtbot.waitUntil(lambda: controller.is_finished, timeout=3000)
        assert OnboardingSettings().completed_tours.get("getting_started") is True
    finally:
        if not controller.is_finished:
            controller.abort()
        for name in main_window.plot_panels():
            main_window.remove_panel(main_window.plot_panel(name))


def test_plotting_from_the_search_box_at_step_three_does_not_end_the_tour(main_window, qtbot):
    """Live report: picking a product in the empty panel's search box
    closed the tour as if it were done. Selecting a product deletes the
    search overlay (the spotlighted widget); the tour must carry on."""
    from SciQLop.components.onboarding.backend.settings import OnboardingSettings
    from SciQLop.components.onboarding.backend.targets import resolve_add_panel_button
    from SciQLop.components.onboarding.backend.registry import register_builtin_tours
    from SciQLop.components.onboarding.ui.tour_controller import run_tour

    with OnboardingSettings() as s:
        s.completed_tours = {}
    register_builtin_tours()
    _close_side_docks(main_window)
    controller = run_tour(main_window, "getting_started")
    mark = controller._coach_mark
    try:
        _at(controller, qtbot, "welcome")
        mark.next_clicked.emit()
        _at(controller, qtbot, "create_panel")
        resolve_add_panel_button(main_window, {}).click()
        _at(controller, qtbot, "search_products")
        panel = controller._context["create_panel"]

        panel._dismiss_search_overlay()  # what plot_product() triggers via plot_added
        qtbot.waitUntil(lambda: mark._target is None, timeout=3000)

        assert controller.is_finished is False
        assert mark.bubble.isVisible()
        assert controller._current_step().step_id == "search_products"
    finally:
        if not controller.is_finished:
            controller.abort()
        for name in main_window.plot_panels():
            main_window.remove_panel(main_window.plot_panel(name))


def test_drag_step_reopens_the_products_dock_when_it_closes_under_the_tour(main_window, qtbot):
    """Live report: the Products dock auto-hides (hover-open toggled shut
    by the click the tip asked for, or closed 500 ms after the mouse
    leaves it) and the tour was left pointing at nothing."""
    from SciQLop.components.onboarding.backend.settings import OnboardingSettings
    from SciQLop.components.onboarding.backend.targets import resolve_add_panel_button
    from SciQLop.components.onboarding.backend.registry import register_builtin_tours
    from SciQLop.components.onboarding.ui.tour_controller import run_tour

    with OnboardingSettings() as s:
        s.completed_tours = {}
    register_builtin_tours()
    _close_side_docks(main_window)
    controller = run_tour(main_window, "getting_started")
    mark = controller._coach_mark
    dw = main_window.dock_manager.findDockWidget("Products")
    try:
        _at(controller, qtbot, "welcome")
        mark.next_clicked.emit()
        _at(controller, qtbot, "create_panel")
        resolve_add_panel_button(main_window, {}).click()
        _at(controller, qtbot, "search_products")
        mark.next_clicked.emit()
        _at(controller, qtbot, "navigate")
        mark.next_clicked.emit()
        _at(controller, qtbot, "open_products")
        _open_dock(main_window, "Products")
        _at(controller, qtbot, "add_more_data")

        _collapse(dw)
        qtbot.waitUntil(dw.isVisible, timeout=3000)
        qtbot.waitUntil(lambda: mark._target is not None and mark._target.isVisible(), timeout=3000)
        assert controller._current_step().step_id == "add_more_data"
    finally:
        if not controller.is_finished:
            controller.abort()
        for name in main_window.plot_panels():
            main_window.remove_panel(main_window.plot_panel(name))


def test_add_more_data_card_clears_the_open_products_flyout(main_window, qtbot):
    """Second live report 2026-09-09, same step: the card still sat on the
    open Products flyout. QtAds draws an auto-hide flyout *over* the
    central area, so the whole-panel target extends underneath it: no
    beside-the-target spot fits the window, and the fallback corner is the
    panel's top-left -- exactly where the flyout is."""
    from PySide6.QtCore import QPoint, QRect
    from SciQLop.components.onboarding.ui.coach_mark import CoachMark

    _close_side_docks(main_window)
    panel = main_window.new_plot_panel()
    _open_dock(main_window, "Products")
    products = main_window.dock_manager.findDockWidget("Products")
    qtbot.waitUntil(products.isVisible, timeout=3000)
    mark = CoachMark(main_window)
    try:
        mark.show_step(panel, "Add more data", "word " * 40)
        flyout = QRect(products.mapTo(main_window, QPoint(0, 0)), products.size())
        target = mark._target_rect()
        assert target.left() < flyout.right(), f"target {target} must extend under the flyout {flyout}"
        assert not mark.bubble.geometry().intersects(flyout), (
            f"bubble {mark.bubble.geometry()} covers the flyout {flyout}; target {target}")
    finally:
        mark.dispose()
        main_window.remove_panel(panel)


def test_card_moves_out_of_the_way_when_a_dock_opens_over_it(main_window, qtbot):
    """Third live report 2026-09-09, step 8: the card is placed beside the
    Properties side tab while the dock is closed, the user hovers the tab
    as told, the flyout opens on that very spot -- and the card stays
    put, because obstacles were only looked at when the step was shown."""
    from PySide6.QtCore import QPoint, QRect
    from SciQLop.components.onboarding.ui.coach_mark import CoachMark

    _close_side_docks(main_window)
    properties = main_window.dock_manager.findDockWidget("Properties")
    mark = CoachMark(main_window)
    try:
        mark.show_step(properties.sideTabWidget(), "Tweak a plot", "word " * 30)
        _open_dock(main_window, "Properties")
        qtbot.waitUntil(properties.isVisible, timeout=3000)
        flyout = QRect(properties.mapTo(main_window, QPoint(0, 0)), properties.size())
        qtbot.waitUntil(lambda: not mark.bubble.geometry().intersects(flyout), timeout=2000)
    finally:
        mark.dispose()
        _collapse(properties)


def test_navigate_card_stays_above_the_chrome_row_with_the_products_flyout_open(main_window, qtbot):
    """Fourth live report 2026-09-09, step 7 (Navigate in time): the card
    sat on the chrome row it was describing. The spot above the bar is
    blocked by the open Products flyout, and the "beside the flyout"
    fallback kept the bar's own top as its y."""
    from PySide6.QtCore import QPoint, QRect
    from SciQLop.components.onboarding.ui.coach_mark import CoachMark

    _close_side_docks(main_window)
    panel = main_window.new_plot_panel()
    _open_dock(main_window, "Products")
    products = main_window.dock_manager.findDockWidget("Products")
    qtbot.waitUntil(products.isVisible, timeout=3000)
    mark = CoachMark(main_window)
    try:
        chrome = panel.parentWidget().chrome_row
        mark.show_step(chrome, "Navigate in time", "word " * 40)
        flyout = QRect(products.mapTo(main_window, QPoint(0, 0)), products.size())
        bubble = mark.bubble.geometry()
        assert bubble.bottom() < mark._target_rect().top(), f"bubble {bubble} on the bar {mark._target_rect()}"
        assert not bubble.intersects(flyout), f"bubble {bubble} covers the flyout {flyout}"
    finally:
        mark.dispose()
        main_window.remove_panel(panel)


def test_next_alone_walks_the_whole_tour_with_a_panel(main_window, qtbot):
    """Someone who only reads and presses Next must meet every step: without a panel, the steps
    about plots and events were silently skipped."""
    from SciQLop.components.onboarding.backend.getting_started import GETTING_STARTED
    from SciQLop.components.onboarding.backend.registry import register_builtin_tours
    from SciQLop.components.onboarding.ui.tour_controller import run_tour

    register_builtin_tours()
    _close_side_docks(main_window)
    controller = run_tour(main_window, "getting_started")
    try:
        for step in GETTING_STARTED.steps:
            _at(controller, qtbot, step.step_id)
            if step.step_id == "navigate":
                assert len(main_window.plot_panels()) == 1
            controller._coach_mark.next_clicked.emit()
        panes = [main_window.dock_manager.findDockWidget(name)
                 for name in ("Products", "Catalogs", "Settings", "Properties")]
        qtbot.waitUntil(lambda: not any(pane.isVisible() for pane in panes), timeout=3000)
    finally:
        if shiboken6.isValid(controller):
            controller.abort()
        for name in main_window.plot_panels():
            main_window.remove_panel(main_window.plot_panel(name))


def test_a_pane_open_before_the_tour_stays_open_after_it(main_window, qtbot):
    from SciQLop.components.onboarding.backend.registry import register_builtin_tours
    from SciQLop.components.onboarding.ui.tour_controller import run_tour

    register_builtin_tours()
    _close_side_docks(main_window)
    _open_dock(main_window, "Settings")
    settings, products = (main_window.dock_manager.findDockWidget(name) for name in ("Settings", "Products"))
    qtbot.waitUntil(settings.isVisible, timeout=2000)
    controller = run_tour(main_window, "getting_started")
    try:
        _open_dock(main_window, "Products")
        controller.abort()
        assert settings.isVisible() and not products.isVisible()
    finally:
        _close_side_docks(main_window)


def test_a_catalog_dragged_onto_the_panel_at_its_step_can_receive_the_event(main_window, qtbot):
    """Live report: the tour said to make a catalog, then to create an event, and never to put the
    catalog on the panel. The event step then had nothing to add events to."""
    from SciQLop.components.catalogs.backend.dummy_provider import DummyProvider
    from SciQLop.components.onboarding.backend.registry import register_builtin_tours
    from SciQLop.components.onboarding.ui.tour_controller import run_tour

    register_builtin_tours()
    _close_side_docks(main_window)
    provider = DummyProvider(num_catalogs=1, events_per_catalog=0, name="TourProv")
    controller = run_tour(main_window, "getting_started")
    try:
        while controller._current_step().step_id != "show_catalog":
            step = controller._current_step().step_id
            _at(controller, qtbot, step)
            controller._coach_mark.next_clicked.emit()
            qtbot.waitUntil(lambda: controller._current_step().step_id != step, timeout=3000)
        _at(controller, qtbot, "show_catalog")
        panel = main_window.plot_panel(main_window.plot_panels()[0])
        panel.catalog_manager.add_catalog(provider.catalogs()[0])
        _at(controller, qtbot, "edit_events")
        chrome = panel.parentWidget().catalog_chrome
        chrome.cycle_mode(), chrome.cycle_mode()
        assert chrome.mode == "edit" and chrome.selected_target() == provider.catalogs()[0].uuid
        controller._coach_mark.back_clicked.emit()
        _at(controller, qtbot, "catalog_sources")
    finally:
        if shiboken6.isValid(controller):
            controller.abort()
        _close_side_docks(main_window)
        for name in main_window.plot_panels():
            main_window.remove_panel(main_window.plot_panel(name))
