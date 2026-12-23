import os
import platform
import sys
from pathlib import Path

from SciQLop.core import startup_timing

if platform.system() == 'Windows':
    import matplotlib.pyplot as plt

    plt.ion()

else:
    os.environ['QT_API'] = 'PySide6'  # breaks ipython kernel event loop on windows

print("Forcing TZ to UTC")
os.environ['TZ'] = 'UTC'

# The products tree reads Speasy's inventory in its native store. Speasy chooses once, when it is first imported.
os.environ['SPEASY_INVENTORIES_BACKEND'] = 'native'

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from SciQLop.sciqlop_launcher import EXIT_RESTART, EXIT_SWITCH_WORKSPACE, SWITCH_WORKSPACE_FILE


QT_MESSAGE_PATTERN = (
    "%{time yyyy-MM-dd hh:mm:ss.zzz t} qt.%{type} %{if-category}%{category}: %{endif}%{message}"
)


def configure_qt_messages() -> None:
    """Qt writes its warnings to stderr, which lands in the session log; give
    them a time and a category. A pattern the user set is kept."""
    os.environ.setdefault("QT_MESSAGE_PATTERN", QT_MESSAGE_PATTERN)


def switch_workspace(workspace_name: str) -> None:
    """Signal the launcher to restart with a different workspace.

    Writes the target workspace name to a file in the current workspace dir
    (from SCIQLOP_WORKSPACE_DIR env var), then exits with code 65 so the
    launcher restarts into the target workspace.
    """
    ws_dir = Path(os.environ.get("SCIQLOP_WORKSPACE_DIR", "."))
    ws_dir.mkdir(parents=True, exist_ok=True)
    (ws_dir / SWITCH_WORKSPACE_FILE).write_text(workspace_name)
    _close_then_exit(EXIT_SWITCH_WORKSPACE)


def restart_sciqlop() -> None:
    """Quit so the launcher restarts SciQLop into the same workspace (exit code 64)."""
    _close_then_exit(EXIT_RESTART)


def _close_then_exit(code: int) -> None:
    """Quit with `code` by closing the main window, so it asks about unsaved
    catalogs and running jobs and closes the plugins. Answering No keeps
    SciQLop open."""
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance()
    window = getattr(app, "main_window", None)
    if window is not None:
        window.close_then_exit(code)
        return
    app._sciqlop_exit_code = code
    QApplication.exit(code)


def _signal_ready_and_wait_for_splash(timeout: float = 5.0) -> None:
    """Write the ready-file so the launcher knows the main window is built,
    then wait for the launcher to acknowledge (by deleting the file) before
    returning. The acknowledgement means the splash window has been closed,
    so the main window can be shown next without flashing on top of it.

    Falls through after `timeout` seconds so a stuck launcher cannot hang
    SciQLop startup — the worst case is a brief splash/main overlap.
    """
    import time
    ready_path = os.environ.get("SCIQLOP_STARTUP_READY_FILE")
    if not ready_path:
        return
    ready_file = Path(ready_path)
    ready_file.touch()
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not ready_file.exists():
            return
        time.sleep(0.05)


def _notify_dropped_dependencies(parent) -> None:
    """Warn once at startup when the workspace sync had to leave some
    plugin/appstore packages out (see workspace_setup's culprit-isolation
    retry ladder and DROPPED_DEPS_FILENAME) -- the only other notice is a
    line in the launcher's splash output, which is gone by the time the
    main window is up.
    """
    workspace_dir = os.environ.get("SCIQLOP_WORKSPACE_DIR")
    if not workspace_dir:
        return
    from SciQLop.components.workspaces.backend.workspace_setup import (
        dropped_package_names, read_dropped_dependencies,
    )
    notice = read_dropped_dependencies(workspace_dir)
    dropped = notice["dropped"] if notice else []
    if not dropped:
        return
    names = dropped_package_names(dropped)

    from PySide6.QtWidgets import QMessageBox
    from SciQLop.components.workspaces.backend.workspace_project import running_sciqlop_version
    version = running_sciqlop_version() or "main"
    box = QMessageBox(
        QMessageBox.Icon.Warning,
        "Packages left out of this workspace",
        "These packages were left out of this workspace because they could "
        f"not be installed alongside SciQLop {version}: {', '.join(names)}. "
        "Update or remove them from the Plugin Store.",
        parent=parent,
    )
    box.setModal(False)
    box.show()


def _notify_incompatible_plugins(parent) -> None:
    """Warn once at startup when a SciQLop version change left a plugin with
    no compatible version to update to (see
    workspace_setup._sync_appstore_plugin_pins) -- without this the plugin
    just silently stops loading (the loader's compat gate only logs)."""
    workspace_dir = os.environ.get("SCIQLOP_WORKSPACE_DIR")
    if not workspace_dir:
        return
    from SciQLop.components.workspaces.backend.workspace_setup import (
        read_incompatible_plugins_notice,
    )
    notice = read_incompatible_plugins_notice(workspace_dir)
    names = notice["plugins"] if notice else []
    if not names:
        return

    from PySide6.QtWidgets import QMessageBox
    version = notice.get("sciqlop_version") or "this version"
    box = QMessageBox(
        QMessageBox.Icon.Warning,
        "Plugins disabled after update",
        "These plugins are disabled because no version compatible with "
        f"SciQLop {version} is available yet: {', '.join(names)}. "
        "Check the Plugin Store for updates.",
        parent=parent,
    )
    box.setModal(False)
    box.show()


def _repaired_settings_line(notice: dict) -> str:
    return f"{os.path.basename(notice['file'])}: {', '.join(notice['reset']) or 'all settings'}"


def _notify_repaired_settings(parent) -> None:
    """Say once which settings went back to their defaults because the saved
    value could not be read -- without this the change is silent."""
    from SciQLop.components.settings.backend.entry import take_repair_notices
    notices = take_repair_notices()
    if not notices:
        return

    from PySide6.QtWidgets import QMessageBox
    box = QMessageBox(
        QMessageBox.Icon.Warning,
        "Some settings were reset",
        "Some saved settings could not be read and are back to their defaults.",
        parent=parent,
    )
    box.setInformativeText(
        "\n".join(map(_repaired_settings_line, notices))
        + f"\n\nThe original files are kept next to them, with a .bad extension, in "
          f"{os.path.dirname(notices[0]['file'])}.")
    box.setModal(False)
    box.show()


def start_sciqlop():
    from PySide6.QtWidgets import QApplication
    main_windows = build_sciqlop()
    app = QApplication.instance()
    with startup_timing.phase("waiting for the launcher's splash to close"):
        _signal_ready_and_wait_for_splash()
    main_windows.show()
    app.processEvents()
    startup_timing.mark("window shown")
    main_windows._startup_watch = startup_timing.watch_gui()
    _notify_dropped_dependencies(main_windows)
    _notify_incompatible_plugins(main_windows)
    _notify_repaired_settings(main_windows)
    from SciQLop.components.crash_report.offer import offer_crash_report
    offer_crash_report(main_windows)
    return main_windows


BATCH_WINDOW_SIZE = (1920, 1080)


def _lay_out_off_screen(main_window) -> None:
    """Show the batch window without putting it on any screen.

    Qt only lays out shown widgets: in a hidden window a panel keeps a few
    pixels of height and exports as a thin strip."""
    from PySide6.QtCore import Qt
    main_window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    main_window.show()
    # After show(), or the size is clamped to the small offscreen screen.
    main_window.resize(*BATCH_WINDOW_SIZE)


def build_sciqlop():
    """The app and its main window, plugins loaded, not shown yet."""
    os.environ['INSIDE_SCIQLOP'] = '1'
    from PySide6 import QtPrintSupport, QtQml

    from SciQLop.core.sciqlop_application import sciqlop_event_loop, sciqlop_app

    print(str(QtPrintSupport) + str(QtQml))

    with startup_timing.phase("Qt application and theme"):
        app = sciqlop_app()
    from SciQLop.core.main_thread_gc import install as install_main_thread_gc
    install_main_thread_gc(parent=app)
    from SciQLop.components.settings.backend.network import apply_qt_application_proxy
    apply_qt_application_proxy()
    from SciQLop.core import tracing as _tracing
    _tracing.set_thread_name("Qt-Main")
    from SciQLop.components.theming.icons import flush_deferred_icons
    flush_deferred_icons()
    from SciQLop.components.products import register_smart_search_domain
    register_smart_search_domain()
    from SciQLop.components.smart_search import initialize as initialize_smart_search
    with startup_timing.phase("smart search"):
        initialize_smart_search()
    from SciQLop.components.plotting.ui.plot_shortcuts import enable_plot_shortcuts_everywhere
    enable_plot_shortcuts_everywhere(app)
    sciqlop_event_loop()

    with startup_timing.phase("main window"):
        from SciQLop.core.ui.mainwindow import SciQLopMainWindow
        from SciQLop.components.plugins.backend.loader.loader import kernel_plugins_view
        app.processEvents()
        main_windows = SciQLopMainWindow()
        app.processEvents()
    from SciQLop.components.extension_points import prepare_extension_points, start_plugins
    prepare_extension_points()
    with startup_timing.phase("plugins"):
        start_plugins(app, main_windows)
    from SciQLop.components.plugins.backend.live_loader import PluginsLiveLoader
    main_windows._plugins_live_loader = PluginsLiveLoader(main_windows, parent=main_windows)

    from SciQLop.core.kernel_namespace import contribute_name
    contribute_name("sciqlop.plugins", "plugins", kernel_plugins_view())

    app.processEvents()
    return main_windows

def main():
    startup_timing.mark("main() reached")
    from SciQLop.core.session_log import enable_crash_traces
    enable_crash_traces()
    configure_qt_messages()
    with startup_timing.phase("imports (speasy starts its data providers here: network, inventories)"):
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QApplication
        from SciQLop.core.sciqlop_application import sciqlop_event_loop
        from SciQLop.core.batch import BatchRequest

    loop = sciqlop_event_loop()
    batch = BatchRequest.from_env(os.environ)

    def _quit(code: int):
        app = QApplication.instance()
        if app is not None:
            app._sciqlop_exit_code = code
        QApplication.exit(code)

    def _run_interactive():
        main_windows = start_sciqlop()
        try:
            with startup_timing.phase("workspace start (kernel, notebooks)"):
                main_windows.start()
        except Exception as e:
            print(e)

    async def _close_then_quit(main_window, code: int):
        try:
            await main_window.close_without_prompts()
        finally:
            _quit(code)

    def _run_batch():
        import asyncio
        from SciQLop.core.batch import run_once_products_are_loaded
        main_window = build_sciqlop()
        _lay_out_off_screen(main_window)
        run_once_products_are_loaded(
            batch, lambda code: asyncio.ensure_future(_close_then_quit(main_window, code), loop=loop))

    def _run_startup():
        try:
            _run_batch() if batch else _run_interactive()
        except Exception:
            import traceback
            traceback.print_exc(file=sys.stderr)
            _quit(1)

    # Deferred via a zero-delay timer scheduled *before* exec() below, rather
    # than called directly here: start_sciqlop() builds the whole MainWindow
    # and loads plugins (pumping Qt events along the way with several
    # app.processEvents() calls). qasync only marks its loop as "the running
    # loop" (asyncio.events._set_running_loop) once run_forever()/
    # run_until_complete() actually runs — i.e. once exec() is reached. A
    # plugin that eagerly schedules an asyncio Task during startup (e.g. an
    # agent backend's load() binding a chat session) used to get that Task's
    # first step dispatched by one of those processEvents() calls while the
    # loop wasn't marked running yet, raising
    # "RuntimeError: <loop> is not the running loop" (silently tolerated on
    # Python 3.13, a hard error on 3.14 — reproduced live on both). Running
    # the whole startup sequence as the first thing Qt dispatches once exec()
    # has genuinely entered its running state fixes the ordering at the root
    # instead of at each individual eager-Task call site.
    QTimer.singleShot(0, _run_startup)
    loop.exec()


if __name__ == '__main__':
    main()
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance()
    exit_code = getattr(app, '_sciqlop_exit_code', 0) if app else 0
    sys.exit(exit_code)
