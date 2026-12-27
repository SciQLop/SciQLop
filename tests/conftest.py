import gc
import os
import platform
import shutil
import tempfile
from pathlib import Path

import pytest

# Captured at collection time, before any fixture or test can run --
# Workspace.activate() (workspaces/backend/workspace.py) deliberately
# os.chdir()s into the workspace directory whenever a real
# SciQLopMainWindow is constructed (several test files do this directly,
# and the session-scoped `main_window` fixture in fixtures.py does too),
# so relative paths resolve inside the active workspace. Restored by
# _restore_cwd below after every test, so that behavior can't leak into a
# later test that resolves a path relative to the original cwd.
_ORIGINAL_CWD = os.getcwd()

# Temp root created early (before fixtures) for env var paths.
# Using tempfile directly because tmp_path_factory isn't available in hooks.
_test_tmp = Path(tempfile.mkdtemp(prefix="sciqlop_test_"))
_config_dir = _test_tmp / "config"
_data_dir = _test_tmp / "data"
_workspace_dir = _test_tmp / "workspace"
_config_dir.mkdir()
_data_dir.mkdir()
_workspace_dir.mkdir()


def _symlink_if_exists(real_dir: Path, target_parent: Path, name: str):
    """Create a symlink target_parent/name -> real_dir if real_dir exists."""
    if real_dir.exists():
        target = target_parent / name
        if not target.exists():
            target.symlink_to(real_dir)


def _copy_if_exists(real_dir: Path, target: Path):
    """A copy, not a symlink: speasy saves its resolved settings (such as the
    session's temp cache path) back to config.ini, which must not reach the
    user's real file."""
    if real_dir.exists() and not target.exists():
        shutil.copytree(real_dir, target, symlinks=True)


def _isolate_speasy_config():
    """Point speasy at a session copy of its config dir, before speasy is imported.

    speasy has no env override for it: it asks appdirs once, at import. XDG_CONFIG_HOME
    redirects that on Linux only; on macOS appdirs always answers
    ~/Library/Application Support/speasy, so the suite wrote the user's real config."""
    import appdirs
    real_user_config_dir = appdirs.user_config_dir
    session_dir = _config_dir / "speasy"
    _copy_if_exists(Path(real_user_config_dir("speasy", "LPP")), session_dir)

    def user_config_dir(appname=None, *args, **kwargs):
        if appname == "speasy":
            return str(session_dir)
        return real_user_config_dir(appname, *args, **kwargs)

    appdirs.user_config_dir = user_config_dir


def _preserve_speasy_dirs():
    """Symlink speasy's cache/data dirs (config is copied), and the smart-search caches,
    from the real home into temp dirs.

    Without this, redirecting XDG vars empties speasy's cache, causing
    massive re-downloads. speasy uses appdirs which reads XDG_DATA_HOME,
    XDG_CACHE_HOME, and XDG_CONFIG_HOME. The smart-search caches are also
    symlinked through (both smart_search_index with products.pkl and
    smart_search_models with the model2vec snapshot), scoped to just those
    subdirectories (not all of ~/.cache/sciqlop), so tests/test_smart_search_benchmark.py
    can access the real product corpus and load real models instead of skipping
    unconditionally. Both are required for load_real_corpus() in the benchmark
    harness to succeed.
    """
    home = Path.home()
    real_data = Path(os.environ.get("XDG_DATA_HOME", str(home / ".local" / "share")))
    real_cache = Path(os.environ.get("XDG_CACHE_HOME", str(home / ".cache")))

    _symlink_if_exists(real_data / "speasy", _data_dir, "speasy")
    _isolate_speasy_config()

    cache_dir = _test_tmp / "cache"
    cache_dir.mkdir(exist_ok=True)
    _symlink_if_exists(real_cache / "speasy", cache_dir, "speasy")

    sciqlop_cache_dir = cache_dir / "sciqlop"
    sciqlop_cache_dir.mkdir(exist_ok=True)
    # These symlinks deliberately punch through test isolation to read the user's real caches.
    # Reads are safe today, but a future test that drives a real reindex (instead of overriding
    # cache_dir explicitly like test_smart_search_registry.py does) would silently corrupt the user's
    # real 77157-entry product corpus — treat these as read-only facades.
    _symlink_if_exists(real_cache / "sciqlop" / "smart_search_index", sciqlop_cache_dir, "smart_search_index")
    _symlink_if_exists(real_cache / "sciqlop" / "smart_search_models", sciqlop_cache_dir, "smart_search_models")

    os.environ["XDG_CACHE_HOME"] = str(cache_dir)


def _is_xdist_master(config) -> bool:
    """Mirrors pytest_xvfb's own is_xdist_master(): true for the xdist
    controller process, which dispatches tests to workers and never runs one
    itself. pytest-xvfb already skips starting Xvfb for it; this module must
    skip building a real QApplication for the same reason, or -n crashes the
    whole run before a single test executes (see tests/test_xdist_master_boot.py).
    """
    import os as _os
    return config.getoption("dist", "no") != "no" and not _os.environ.get("PYTEST_XDIST_WORKER")


def _mark_getting_started_tour_done():
    """Every main window a test builds would otherwise start the getting-started
    tour 500 ms later: coach marks popping over whatever the test is doing.
    Tour tests reset completed_tours themselves. Written as YAML here because
    SciQLop must not be imported yet."""
    from platformdirs import user_config_dir
    settings = Path(user_config_dir(appname="sciqlop", appauthor="LPP")) / "onboardingsettings.yaml"
    if not settings.exists():
        settings.parent.mkdir(parents=True, exist_ok=True)
        settings.write_text("completed_tours:\n  getting_started: true\n")


# trylast so pytest-xvfb's own pytest_configure — which starts Xvfb and exports
# DISPLAY — has already run: conftest hooks are called before installed plugins',
# and the QApplication built at the end of this hook aborts the whole process
# ("could not connect to display", exit 134) when no display exists yet. Only CI
# hits it; a dev shell has a real DISPLAY, and the canonical local run passes
# --no-xvfb. Reproduce with: env -u DISPLAY -u WAYLAND_DISPLAY uv run pytest
@pytest.hookimpl(trylast=True)
def pytest_configure(config):
    # These env vars MUST be set before any SciQLop or speasy import.
    # pytest_configure runs before collection, so no test module is imported yet.
    _preserve_speasy_dirs()
    os.environ["XDG_CONFIG_HOME"] = str(_config_dir)
    os.environ["XDG_DATA_HOME"] = str(_data_dir)
    os.environ["SCIQLOP_WORKSPACE_DIR"] = str(_workspace_dir)
    os.environ["SPEASY_SKIP_INIT_PROVIDERS"] = "1"
    os.environ["SPEASY_INVENTORIES_BACKEND"] = "native"  # as sciqlop_app does
    # SPEASY_SKIP_INIT_PROVIDERS only skips speasy's import-time init; the speasy plugin
    # still calls init_providers() when the shared main window loads it. The archive
    # provider then downloads master CDFs to build its inventory, which blew the 120 s
    # test timeout on a slow CI network. No test uses archive products.
    os.environ.setdefault("SPEASY_CORE_DISABLED_PROVIDERS", "archive")
    # The cocat plugin, loaded by the shared main window, keeps its sign-in in the system
    # keyring: with the real one, the tests would connect to the server as the developer.
    os.environ["PYTHON_KEYRING_BACKEND"] = "keyring.backends.null.Keyring"
    os.environ["SCIQLOP_DEBUG"] = "1"
    os.environ["INSIDE_SCIQLOP"] = "1"
    # Browser-free test sessions: WebChannelPage (welcome/appstore) skips the
    # QWebEngineView, so plot/panel tests do not pay for Chromium renderer
    # processes. setdefault lets a dev force the real browser back with
    # SCIQLOP_NO_WEBENGINE=0 when working on the pages themselves.
    os.environ.setdefault("SCIQLOP_NO_WEBENGINE", "1")
    if platform.system() == "Windows":
        os.environ["APPDATA"] = str(_config_dir)
    _mark_getting_started_tour_done()

    if _is_xdist_master(config):
        # The controller dispatches work to workers and never collects or runs
        # a test itself, so it never needs a display or a real QApplication —
        # same reasoning pytest-xvfb applies to skip starting Xvfb for it. Each
        # worker is a separate process (PYTEST_XDIST_WORKER set) that re-enters
        # this hook and takes the normal path below.
        return

    # Qt OpenGL attributes — must be set before QApplication creation.
    from PySide6 import QtCore
    QtCore.QCoreApplication.setAttribute(QtCore.Qt.AA_UseDesktopOpenGL, True)
    QtCore.QCoreApplication.setAttribute(QtCore.Qt.AA_ShareOpenGLContexts, True)

    if platform.system() == "Linux":
        os.environ["QT_QPA_PLATFORM"] = "xcb"

    # tscat (read by the cocat plugin's first-start import) finds its database with appdirs,
    # which ignores XDG_DATA_HOME on macOS: there the tests would read the developer's own
    # catalogues.
    import tscat.orm_sqlalchemy as _tscat_orm
    _tscat_orm.user_data_dir = lambda appname: str(_data_dir / appname)

    # Create the QApplication here (as SciQLopApp, not a plain QApplication)
    # so module-level imports of SciQLop user_api (which transitively import
    # core.models.ProductsModel) work during test collection. This ensures
    # ProductsModel.instance() doesn't fail with "application static was used
    # without a QCoreApplication instance". Using SciQLopApp specifically
    # matters: Qt only allows one QApplication per process, so if a plain
    # QApplication were created here, the qapp fixture (qapp_cls=SciQLopApp)
    # could never construct the real SciQLopApp later, and any fixture
    # calling sciqlop_app()/sciqlop_event_loop() would raise TypeError.
    from SciQLop.core.sciqlop_application import SciQLopApp
    SciQLopApp.instance() or SciQLopApp([])


@pytest.fixture(scope="session")
def qapp_cls():
    from SciQLop.core.sciqlop_application import SciQLopApp
    return SciQLopApp


@pytest.fixture(scope="session", autouse=True)
def sciqlop_test_env():
    """Expose the test temp root to fixtures that need it."""
    yield _test_tmp



def _cleanup_vp_state():
    import sys
    app_mod = sys.modules.get("PySide6.QtWidgets")
    app = app_mod.QApplication.instance() if app_mod else None
    reg_mod = sys.modules.get("SciQLop.user_api.virtual_products.registry")
    if reg_mod is not None:
        registry = getattr(reg_mod, "_registry", None)
        if registry is not None:
            for entry in registry._entries.values():
                if entry.panel is not None:
                    try:
                        panel = entry.panel
                        panel.clear()
                        dock = panel.parent()
                        if dock is not None:
                            dock.closeDockWidget()
                            dock.deleteLater()
                    except RuntimeError:
                        pass
                    entry.panel = None
            registry._entries.clear()
    backend_mod = sys.modules.get("SciQLop.user_api.plot._speasy_backend")
    if backend_mod is not None:
        backend_mod._current_panel = None
    if app is not None:
        app.processEvents()
        app.processEvents()


@pytest.fixture(autouse=True)
def _restore_cwd():
    """Undo Workspace.activate()'s os.chdir() (see _ORIGINAL_CWD above) after
    every test, regardless of which test -- or which session-scoped fixture
    -- triggered it. A per-test-file fixture only restores to whatever cwd
    happened to be current when that file's tests started, which can
    already be a leaked workspace directory from an earlier test; this
    restores the one true baseline captured at collection time instead.
    """
    yield
    os.chdir(_ORIGINAL_CWD)


@pytest.fixture(autouse=True)
def _garbage_is_collected_on_the_main_thread():
    """As SciQLop does (core/main_thread_gc.py). A collection on a worker thread destroys the Qt objects
    earlier tests left, from the wrong thread: a crash or a hang, in whichever test comes next."""
    gc.disable()
    yield
    due = [generation for generation, (count, threshold) in enumerate(zip(gc.get_count(), gc.get_threshold()))
           if threshold and count >= threshold]
    if due:
        gc.collect(max(due))


@pytest.fixture(autouse=True)
def _clean_vp_state():
    _cleanup_vp_state()
    yield
    _cleanup_vp_state()


def _main_windows():
    import sys
    import shiboken6
    mod = sys.modules.get("SciQLop.core.ui.mainwindow")
    if mod is None:
        return []
    from PySide6.QtWidgets import QApplication
    return [w for w in QApplication.topLevelWidgets()
            if isinstance(w, mod.SciQLopMainWindow) and shiboken6.isValid(w)]


def _standalone_panels():
    """Top-level plot panels, i.e. built by a test directly (`TimeSyncPanel(...)`)
    rather than docked in a main window. Each one builds a ProductSearchOverlay
    whose ProductsFlatFilterModel re-scores the whole product tree on every
    ProductsModel change, so leaked ones make every later test cost more."""
    import shiboken6
    from PySide6.QtWidgets import QApplication
    from SciQLopPlots import SciQLopMultiPlotPanel
    return [w for w in QApplication.topLevelWidgets()
            if isinstance(w, SciQLopMultiPlotPanel) and shiboken6.isValid(w)]


def _shiboken_object_function(name, restype):
    """`Shiboken::Object::<name>(SbkObject*)` from the already-loaded libshiboken, or None
    where the Itanium-mangled symbol does not exist (Windows).

    Resolved through the handle of the `Shiboken` extension module rather than by globbing
    for the library file: its name differs per platform (`libshiboken6.abi3.so.6.11` on
    Linux, `libshiboken6.abi3.6.11.dylib` on macOS), and dlsym on a module handle also
    searches the libraries that module links against, on both platforms."""
    import ctypes

    from shiboken6 import Shiboken

    fn = getattr(ctypes.CDLL(Shiboken.__file__),
                 f"_ZN8Shiboken6Object{len(name)}{name}EP9SbkObject", None)
    if fn is not None:
        fn.argtypes = [ctypes.c_void_p]
        fn.restype = restype
    return fn


def _release_leftover_widget_ownership(widgets=None):
    """Hand Python's ownership of still-alive widgets to C++ so Shiboken's
    interpreter-shutdown sweep (`PySide::destroyQCoreApplication` ->
    `BindingManager::visitAllPyObjects` -> `destructionVisitor`) skips them.

    That sweep force-destroys every QObject for which
    `Shiboken::Object::hasOwnership()` still holds: Python-created objects with no C++
    parent (the standalone `TimeSyncPanel(parent=None)` panels tests build and never
    dock) *and* widgets of a Python subclass, which keep Python ownership even when
    parented (a `TimeSyncPanel(parent=container)` is still force-destroyed). Destroying
    those at interpreter exit runs outside
    Qt's own teardown order and recurses through their Qt children, which is fatal for
    a `QRhiWidget`: SIGSEGV in `QRhi::removeCleanupCallback` (seen on CI after bumping
    SciQLopPlots to 0.37.0), and a use-after-free in `ads::CDockWidgetTab::setVisible`
    for QtAds dock trees. `releaseOwnership` is pure bookkeeping -- it flips the flag
    without running any destructor, so each widget just leaks until process exit
    instead of crashing there. Force-destroy variants (`shiboken6.delete`,
    `hide`+`deleteLater`+flush) were each tried and each crashed in a different piece
    of Qt/QtAds this project does not own, hence not destroying anything at all.

    Shiboken exposes `releaseOwnership` in C++ but not in its Python module, so call
    the exported symbol directly. `SbkObject*` is the Python object itself, i.e.
    `id(w)`; the symbol is Itanium-ABI, so this is a no-op on platforms without it
    (Linux/macOS CI both have it)."""
    import ctypes

    import shiboken6
    from PySide6.QtWidgets import QApplication

    release = _shiboken_object_function("releaseOwnership", restype=None)
    if release is None:
        return
    if widgets is None:
        app = QApplication.instance()
        if app is None:
            return
        widgets = app.allWidgets()
    for w in widgets:
        if shiboken6.isValid(w):
            release(ctypes.c_void_p(id(w)))


@pytest.fixture(autouse=True)
def _current_event_loop_is_sciqlops():
    """`asyncio.run()` (used by several tests) leaves the main thread with no
    current loop, and Python 3.14's `asyncio.get_event_loop()` then raises for
    every later test that builds an AgentChatDock."""
    import asyncio
    import sys
    app_mod = sys.modules.get("SciQLop.core.sciqlop_application")
    loop = getattr(app_mod, "_event_loop", None)
    if loop is not None:
        asyncio.set_event_loop(loop)
    yield


def _kernel_window(namespace):
    entry = namespace.find("sciqlop.main_window")
    return entry, (namespace.owner_of(entry.id) if entry is not None else None)


def _restore_kernel_window(namespace, saved) -> None:
    """Every new main window publishes itself as the kernel's `main_window`; left as is,
    that name keeps a destroyed test window alive and hides the shared one."""
    entry, owner = saved
    if namespace.find("sciqlop.main_window") is entry:
        return
    if entry is None:
        namespace.remove("sciqlop.main_window")
    else:
        namespace.contribute(entry, owner=owner, replace=True)


def _point_state(point):
    return dict(point._items), dict(point._owners)


def _restore_point_state(point, state) -> None:
    """Silently, like the dict it replaces: a test's shortcuts vanish without signals."""
    items, owners = state
    point._items.clear()
    point._items.update(items)
    point._owners.clear()
    point._owners.update(owners)


@pytest.fixture(autouse=True)
def _release_gui_leftovers():
    """Every SciQLopMainWindow is a ~1GB widget tree, and close() only hides it.
    Tests build throwaway windows (and the shared one outlives every test), so
    whatever a test leaves behind accumulates until the machine runs out of
    memory. Destroy the extra windows this test created, restore
    `app.main_window` and the kernel's `main_window` name, and remove panels it
    added to the shared window."""
    import shiboken6
    from PySide6.QtWidgets import QApplication
    from SciQLop.core.kernel_namespace import KERNEL_NAMESPACE
    from SciQLop.core.quickstart import QUICKSTART
    from tests.fixtures import destroy_main_window
    before_windows = {id(w) for w in _main_windows()}
    before_panels = {id(w) for w in _standalone_panels()}
    app = QApplication.instance()
    main = getattr(app, "main_window", None)
    panels_before = set(main.plot_panels()) if main is not None and shiboken6.isValid(main) else None
    shortcuts_before = _point_state(QUICKSTART)
    kernel_window_before = _kernel_window(KERNEL_NAMESPACE)
    yield
    _restore_point_state(QUICKSTART, shortcuts_before)
    _restore_kernel_window(KERNEL_NAMESPACE, kernel_window_before)
    destroyed = False
    for w in _main_windows():
        if id(w) not in before_windows:
            destroy_main_window(w)
            destroyed = True
    for w in _standalone_panels():
        if id(w) not in before_panels:
            w.hide()
            w.deleteLater()
            destroyed = True
    if main is not None and shiboken6.isValid(main):
        app.main_window = main
        if panels_before is not None:
            for name in set(main.plot_panels()) - panels_before:
                main.remove_panel(name)
                destroyed = True
    if destroyed:
        from PySide6 import QtCore
        # Queued calls first: removing a tabbed panel queues QtAds' ensureWidgetVisible
        # on the next tab, and flushing deletes ahead of it frees that tab first (SIGSEGV
        # in QScrollArea::ensureWidgetVisible). The app's event loop keeps this order.
        app.processEvents()
        QtCore.QCoreApplication.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)


_BLOCKING_STATIC_DIALOGS = {
    "QMessageBox": ("question", "warning", "information", "critical"),
    "QInputDialog": ("getText", "getInt", "getDouble", "getItem", "getMultiLineText"),
    "QFileDialog": ("getOpenFileName", "getOpenFileNames", "getSaveFileName", "getExistingDirectory"),
    "QColorDialog": ("getColor",),
}


@pytest.fixture(autouse=True)
def _no_blocking_modal_dialogs(monkeypatch):
    """Nobody can answer a modal dialog in a headless run, so it would block
    until the timeout kills the whole process. Fail at the call site instead,
    naming the dialog. A test that expects one patches it itself, which wins
    over this since it runs later."""
    from PySide6 import QtWidgets

    def _fail(cls_name, method):
        def blocked(*args, **kwargs):
            raise AssertionError(f"unexpected blocking {cls_name}.{method}{args[1:3]}")
        return staticmethod(blocked)

    for cls_name, methods in _BLOCKING_STATIC_DIALOGS.items():
        for method in methods:
            monkeypatch.setattr(getattr(QtWidgets, cls_name), method, _fail(cls_name, method))


@pytest.fixture(autouse=True)
def _plenty_of_memory(monkeypatch):
    """The test window checks memory every second: on a busy CI machine a real low-memory notice
    would pop up in the middle of unrelated tests. Tests of the watch build their own."""
    from SciQLop.core import memory_watch
    monkeypatch.setattr(memory_watch.WATCH, "check", lambda _state: None)
    monkeypatch.setattr(memory_watch.WATCH, "low", False)


@pytest.fixture(autouse=True)
def _offline_store_lookup(monkeypatch):
    """A placeholder panel looks its plugin up in the App Store index: keep tests off the network.
    A test that wants an index patches install_offer.fetch_index itself, which wins over this."""
    from SciQLop.components.plugins import install_offer
    monkeypatch.setattr(install_offer, "fetch_index", lambda *a, **k: [])


FAKE_MAIN_SHA = "feedfacefeedfacefeedfacefeedfacefeedface"


@pytest.fixture(autouse=True)
def _offline_github_commits(monkeypatch):
    """A dev checkout installs SciQLop main by commit, asked from GitHub at each workspace
    preparation: keep tests off the network with a fixed commit."""
    from SciQLop.components.workspaces.backend import github_archive
    monkeypatch.setattr(github_archive, "resolve_commit", lambda owner, repo, ref, timeout=15: FAKE_MAIN_SHA)


@pytest.fixture(autouse=True)
def _isolate_catalog_registry():
    """Snapshot/restore the global CatalogRegistry around each test.

    Catalog providers self-register in their __init__. Tests that instantiate
    a provider ad-hoc leave the instance in the singleton
    registry forever, and ``CatalogService._find_provider`` returns the FIRST
    provider matching the name — so later tests using a freshly-built provider
    end up routing through the leaked one and miss the expected signals.
    Snapshot before, restore after, so module-scoped fixture providers stay
    intact while function-local providers don't bleed across.
    """
    import sys
    reg_mod = sys.modules.get("SciQLop.components.catalogs.backend.registry")
    if reg_mod is None:
        yield
        return
    registry = reg_mod.CatalogRegistry.instance()
    snapshot = set(id(p) for p in registry.providers())
    clean_before = [p for p in registry.providers() if not p.is_dirty()]
    yield
    for p in registry.providers():
        if id(p) not in snapshot:
            registry._forget_for_tests(p)
    _forget_dirty_state(clean_before)


def _forget_dirty_state(providers):
    """A test that edits a shared provider (e.g. the main window's catalogues)
    and never saves leaves it dirty; every later ``mw.close()`` then pops the
    "Unsaved catalog changes" dialog."""
    for p in providers:
        p._dirty_catalogs.clear()
        p._provider_dirty = False


_MAX_RSS_MB = int(os.environ.get("SCIQLOP_TEST_MAX_RSS_MB", "6144"))
_RSS_LOG = os.environ.get("SCIQLOP_TEST_RSS_LOG")


def _rss_mb() -> float:
    import psutil
    return psutil.Process().memory_info().rss / 2**20


@pytest.hookimpl(trylast=True)
def pytest_runtest_teardown(item):
    """The GUI suite accumulates Qt state in one process; without a ceiling a
    full run takes the whole machine down. Abort cleanly (fixtures torn down,
    Xvfb stopped) instead. SCIQLOP_TEST_RSS_LOG=<file> logs RSS per test."""
    rss = _rss_mb()
    if _RSS_LOG:
        from PySide6.QtWidgets import QApplication
        with open(_RSS_LOG, "a") as f:
            f.write(f"{rss:.0f} {item.nodeid} widgets={len(QApplication.allWidgets())}\n")
    if rss > _MAX_RSS_MB:
        pytest.exit(f"RSS {rss:.0f}MB > SCIQLOP_TEST_MAX_RSS_MB={_MAX_RSS_MB} "
                    f"after {item.nodeid}", returncode=3)


def pytest_sessionfinish(session):
    if _RSS_LOG:
        import collections
        from PySide6.QtWidgets import QApplication
        counts = collections.Counter(type(w).__name__ for w in QApplication.allWidgets())
        with open(_RSS_LOG + ".widgets", "w") as f:
            f.writelines(f"{n} {name}\n" for name, n in counts.most_common(30))
    # Whatever per-test cleanup missed (pytest-qt's own flush is a plain
    # `processEvents()`, which does not deliver deferred deletes, so even a
    # `deleteLater()`'d widget can survive to session end) is still alive here. Do not
    # destroy it -- detach Python ownership so Shiboken's interpreter-exit sweep leaves
    # it alone too. See `_release_leftover_widget_ownership`.
    _release_leftover_widget_ownership()


def pytest_unconfigure(config):
    import shutil
    shutil.rmtree(_test_tmp, ignore_errors=True)
