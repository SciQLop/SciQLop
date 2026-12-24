from __future__ import annotations

import base64
import glob
import hashlib
import json
import os
import subprocess
import threading
import urllib.request

import shiboken6
from pydantic import Field
from PySide6.QtCore import QBuffer, QFileSystemWatcher, QIODevice, QObject, Signal, Slot

from typing import ClassVar

from SciQLop.components.appstore.backend import available_updates
from SciQLop.components.settings.backend.entry import ConfigEntry, SettingsCategory
from SciQLop.components.plugins.plugin_registry import DEFAULT_STORE_URL, fetch_index, filter_packages
from SciQLop.components.workspaces.backend.example import Example
from SciQLop.components.workspaces.backend.settings import SciQLopWorkspacesSettings
from SciQLop.components.workspaces.backend.workspace_manifest import WorkspaceManifest, edit_manifest
from SciQLop.components.workspaces.backend.workspace_project import (
    _deduplicate_requirements, core_version_badge, installed_sciqlop_version, running_sciqlop_version,
)
from SciQLop.components.workspaces.backend.workspaces_manager import workspaces_manager_instance, WorkspaceManager
from SciQLop.components.sciqlop_logging import getLogger

log = getLogger(__name__)

_EXAMPLES_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "examples")


def _is_newer(latest: str, running: str) -> bool:
    from packaging.version import InvalidVersion, parse as _parse_version
    try:
        return _parse_version(latest) > _parse_version(running)
    except InvalidVersion:
        return False


def _in_place_target(latest: str, running: str) -> str:
    """The release the running workspace can move to in place, or "".

    Following the latest release: *latest*, when this installer runs it.
    Sticking to the installer: the installer's version, unless a newer release
    is out, which comes with a new installer first.
    """
    from SciQLop.components.workspaces.backend import launcher_compat

    if launcher_compat.follows_latest_release():
        return latest if launcher_compat.runs_here(latest) is True else ""
    launcher = launcher_compat.launcher_version()
    return launcher if launcher and not _is_newer(latest, launcher) and _is_newer(launcher, running) else ""


def release_offer(latest: str, running: str, workspace_dir: str) -> dict:
    """What the welcome banner proposes for the newest release *latest*.

    "workspace": move the running workspace to ``version`` in place. "installer":
    download a new installer -- also when that cannot be told (offline, an
    installer from before 0.15.0), or for a workspace following main.
    """
    from SciQLop.components.workspaces.backend.workspace_project import is_dev_build_version

    target = "" if not workspace_dir or is_dev_build_version(running) else _in_place_target(latest, running)
    return {
        "version": target or latest,
        "is_update": _is_newer(latest, running),
        "route": "workspace" if target else "installer",
        "workspace_dir": workspace_dir,
        "url": f"https://github.com/SciQLop/SciQLop/releases/tag/v{latest}",
    }


def _newest_offered_release(versions: list[str]) -> str | None:
    """The release a workspace card calls "outdated" against: one the workspace
    picker offers, so never one needing a newer installer."""
    from SciQLop.components.workspaces.backend import launcher_compat

    if not launcher_compat.follows_latest_release():
        return launcher_compat.launcher_version() or None
    return next((v for v in versions if launcher_compat.runs_here(v) is not False), None)


def _icon_to_data_uri(icon) -> str:
    if icon is None:
        return ""
    from PySide6.QtCore import QSize
    pixmap = icon.pixmap(QSize(80, 80))
    if pixmap.isNull():
        return ""
    buf = QBuffer()
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    pixmap.save(buf, "PNG")
    return "data:image/png;base64," + base64.b64encode(buf.data().data()).decode()


def _workspace_to_dict(ws: WorkspaceManifest) -> dict:
    ws_dir = ws.directory
    image_path = os.path.join(ws_dir, ws.image) if ws.image else ""
    return {
        "name": ws.name,
        "directory": ws_dir,
        "description": ws.description,
        "last_used": WorkspaceManifest.last_used(ws_dir),
        "last_modified": WorkspaceManifest.last_modified(ws_dir),
        "image": image_path if image_path and os.path.exists(image_path) else "",
        "is_default": ws.default,
        "requires": ws.requires,
        "sciqlop_version": ws.sciqlop_version,
        "core_badge": core_version_badge(ws.sciqlop_version, _unpinned_version(ws_dir), None),
    }


def _guarded_install_or_raise(specs: list) -> None:
    """Install into the running workspace like %install and the app store do."""
    from SciQLop.components.workspaces.backend import live_install
    result = live_install.guarded_install(specs)
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or "uv pip install failed")


def _unpinned_version(workspace_dir: str) -> str:
    """What an unpinned workspace runs. It follows its launcher, which may not be
    the SciQLop showing this page, so its venv is the ground truth."""
    return installed_sciqlop_version(workspace_dir) or running_sciqlop_version()


def _example_to_dict(ex: Example) -> dict:
    return {
        "name": ex.name,
        "description": ex.description,
        "image": ex.image if ex.image and os.path.exists(ex.image) else "",
        "tags": ex.tags,
        "directory": str(ex.directory),
        "version": ex.version,
    }


def _discover_examples() -> list[Example]:
    results = []
    for json_file in sorted(glob.glob(os.path.join(_EXAMPLES_DIR, "*", "*.json"))):
        try:
            results.append(Example(json_file))
        except Exception:
            pass
    return results


NEWS = [
    {"icon": "🪐", "title": "Planetary scenes: Earth, Mars or Mercury with their boundaries and spacecraft orbits. See Scenes in the products tree."},
    {"icon": "⬆️", "title": "SciQLop updates in place: this page offers \"Update this workspace\" when a new version is out."},
    {"icon": "🖱️", "title": "Right-click a catalog event on a plot to zoom to it or edit its attributes."},
    {"icon": "⏱️", "title": "Draw a product shifted in time, for example 27 days to compare with the next solar rotation."},
    {"icon": "⚙️", "title": "Batch mode: run a script with no window, to export figures from the command line."},
]


def _news_id() -> str:
    return hashlib.sha1(json.dumps(NEWS, sort_keys=True).encode()).hexdigest()


class WelcomeSettings(ConfigEntry):
    category: ClassVar[str] = SettingsCategory.APPLICATION
    subcategory: ClassVar[str] = "Welcome page"
    dismissed_news: str = Field(
        default="", json_schema_extra={"widget": "hidden"},
        description="Which news the user closed; a later, different list is shown again.")

_APPSTORE_URL = "https://sciqlop.github.io/sciqlop-appstore/index.json"


def _workspace_deletion_question(name: str):
    from PySide6.QtWidgets import QApplication, QMessageBox
    box = QMessageBox(QMessageBox.Icon.Warning, "Delete workspace",
                      f"Delete workspace '{name}' permanently?",
                      parent=QApplication.activeWindow())
    box.setInformativeText("Its folder, including notebooks and files you saved in it, "
                           "is erased. This cannot be undone.")
    box.addButton("Delete", QMessageBox.ButtonRole.DestructiveRole)
    box.setDefaultButton(box.addButton("Cancel", QMessageBox.ButtonRole.RejectRole))
    return box


def _confirm_workspace_deletion(name: str) -> bool:
    from PySide6.QtWidgets import QMessageBox
    box = _workspace_deletion_question(name)
    box.exec()
    return box.buttonRole(box.clickedButton()) == QMessageBox.ButtonRole.DestructiveRole


def _open_once_loaded(template, main_window) -> None:
    from SciQLop.core.products_on_demand import when_loaded
    if not when_loaded(template.product_paths(), lambda: template.create_panel(main_window)):
        main_window.statusBar().showMessage(f'Template "{template.name}" opens once its products are loaded…', 10_000)


class WelcomeBackend(QObject):
    """Python backend exposed to the welcome page via QWebChannel."""

    workspace_list_changed = Signal()
    quickstart_changed = Signal()
    appstore_requested = Signal(str)
    appstore_updates_requested = Signal()
    plugin_updates_ready = Signal(str)
    latest_release_ready = Signal(str)
    templates_changed = Signal()
    dependency_install_finished = Signal(str)
    core_versions_ready = Signal(str)
    core_update_finished = Signal(str)
    core_badges_ready = Signal(str)

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._latest_core_release: str | None = None
        self._store_packages: list[dict] | None = None
        workspaces_dir = SciQLopWorkspacesSettings().workspaces_dir
        self._watcher = QFileSystemWatcher([workspaces_dir], self)
        self._watch_workspace_subdirs(workspaces_dir)
        self._watcher.directoryChanged.connect(self._on_directory_changed)
        from SciQLop.core.sciqlop_application import sciqlop_app
        sciqlop_app().quickstart_shortcuts_added.connect(self._on_quickstart_shortcuts_changed)
        sciqlop_app().quickstart_shortcuts_removed.connect(self._on_quickstart_shortcuts_changed)
        from SciQLop.components.plotting.panel_template import templates_dir
        tpl_dir = str(templates_dir())
        self._watcher.addPath(tpl_dir)
        self._watcher.directoryChanged.connect(self._on_templates_dir_changed)
        self._templates_dir = tpl_dir

    def _emit_from_worker(self, signal_name: str, *payload) -> None:
        """Emit a fetch thread's result. The thread can outlive the page (at
        shutdown), and then its result has no one left to read it."""
        try:
            getattr(self, signal_name).emit(*payload)
        except RuntimeError:  # "Signal source has been deleted" / wrapper gone
            log.debug("welcome page closed before %s was delivered", signal_name)

    def _on_quickstart_shortcuts_changed(self, _):
        if not shiboken6.isValid(self):
            return
        self.quickstart_changed.emit()

    def _on_templates_dir_changed(self, path: str):
        if path == self._templates_dir:
            self.templates_changed.emit()

    def _watch_workspace_subdirs(self, workspaces_dir: str):
        if not os.path.exists(workspaces_dir):
            return
        subdirs = [
            os.path.join(workspaces_dir, d)
            for d in os.listdir(workspaces_dir)
            if os.path.isdir(os.path.join(workspaces_dir, d))
        ]
        if subdirs:
            self._watcher.addPaths(subdirs)

    def _on_directory_changed(self, path: str):
        workspaces_dir = SciQLopWorkspacesSettings().workspaces_dir
        if path == workspaces_dir:
            self._watch_workspace_subdirs(workspaces_dir)
        self.workspace_list_changed.emit()

    # --- Data slots ---

    @Slot(result=str)
    def list_workspaces(self) -> str:
        workspaces = workspaces_manager_instance().list_workspaces()
        workspaces.sort(key=lambda ws: WorkspaceManifest.last_used(ws.directory), reverse=True)
        return json.dumps([_workspace_to_dict(ws) for ws in workspaces])

    @Slot()
    def restart_sciqlop(self) -> None:
        from SciQLop.sciqlop_app import restart_sciqlop
        restart_sciqlop()

    @Slot()
    def fetch_core_version_badges(self) -> None:
        """Re-send every card's badge once the latest release is known."""
        from SciQLop.components.workspaces.backend.workspace_project import fetch_available_versions
        cards = {ws.directory: (ws.sciqlop_version, _unpinned_version(ws.directory))
                 for ws in workspaces_manager_instance().list_workspaces()}

        def _fetch():
            # One successful PyPI query per session: the card list reloads on every
            # workspace change. A failed one (offline) is retried on the next reload.
            if not self._latest_core_release:
                self._latest_core_release = _newest_offered_release(fetch_available_versions())
            latest = self._latest_core_release
            self._emit_from_worker("core_badges_ready", json.dumps(
                {d: core_version_badge(pin, unpinned, latest) for d, (pin, unpinned) in cards.items()}))

        threading.Thread(target=_fetch, daemon=True).start()

    @Slot(result=str)
    def list_examples(self) -> str:
        return json.dumps([_example_to_dict(ex) for ex in _discover_examples()])

    @Slot(result=str)
    def get_palette(self) -> str:
        from SciQLop.components.theming.palette import SCIQLOP_PALETTE
        return json.dumps(SCIQLOP_PALETTE)

    @Slot(result=str)
    def list_quickstart_shortcuts(self) -> str:
        from SciQLop.core.sciqlop_application import sciqlop_app
        app = sciqlop_app()
        result = []
        for name in app.quickstart_shortcuts:
            info = app.quickstart_shortcut(name) or {}
            result.append({
                "name": name,
                "description": info.get("description", ""),
                "icon": _icon_to_data_uri(info.get("icon")),
            })
        return json.dumps(result)

    @Slot(result=str)
    def get_hero_workspace(self) -> str:
        workspaces = workspaces_manager_instance().list_workspaces()
        non_default = [ws for ws in workspaces if not ws.default]
        if not non_default:
            return "null"
        non_default.sort(key=lambda ws: WorkspaceManifest.last_used(ws.directory), reverse=True)
        return json.dumps(_workspace_to_dict(non_default[0]))

    @Slot(result=str)
    def list_news(self) -> str:
        return json.dumps([] if WelcomeSettings().dismissed_news == _news_id() else NEWS)

    @Slot()
    def dismiss_news(self) -> None:
        with WelcomeSettings() as s:
            s.dismissed_news = _news_id()

    @Slot(result=str)
    def list_templates(self) -> str:
        from SciQLop.components.plotting.panel_template import list_templates as _list_templates, preview_path
        from pathlib import Path
        results = []
        for t in _list_templates():
            src = Path(t._source_path) if t._source_path else None
            img = ""
            if src:
                pp = preview_path(str(src))
                if pp.exists():
                    img = str(pp)
            results.append({
                "name": t.name,
                "stem": src.stem if src else t.name,
                "description": t.description,
                "image": img,
            })
        return json.dumps(results)

    @Slot(str)
    def load_template(self, name: str) -> None:
        from SciQLop.components.plotting.panel_template import find_template
        from SciQLop.user_api.gui import get_main_window
        t = find_template(name)
        if t:
            _open_once_loaded(t, get_main_window())

    @Slot(str)
    def delete_template(self, name: str) -> None:
        from SciQLop.components.plotting.panel_template import delete_template as _delete
        _delete(name)

    @Slot(str, str)
    def rename_template(self, old_name: str, new_name: str) -> None:
        from SciQLop.components.plotting.panel_template import rename_template as _rename
        _rename(old_name, new_name)

    @Slot()
    def import_template(self) -> None:
        from PySide6.QtWidgets import QFileDialog
        from SciQLop.components.plotting.panel_template import import_template_file, templates_dir
        from SciQLop.components.plotting.template_formats import file_dialog_filter
        from SciQLop.core.ui.failure_dialog import confirm_replace, show_failure
        from pathlib import Path
        path, _ = QFileDialog.getOpenFileName(
            None, "Import template",
            str(Path.home()),
            file_dialog_filter(),
        )
        if not path or not confirm_replace(None, templates_dir() / Path(path).name, "template"):
            return
        try:
            import_template_file(path, templates_dir())
        except Exception as e:
            show_failure(None, "Import template",
                         f"{Path(path).name} could not be read as a SciQLop panel template.", e)

    featured_packages_ready = Signal(str)

    @Slot()
    def fetch_featured_packages(self) -> None:
        def _fetch():
            try:
                req = urllib.request.Request(
                    _APPSTORE_URL,
                    headers={"Accept": "application/json"},
                )
                with urllib.request.urlopen(req, timeout=5) as resp:
                    packages = json.loads(resp.read())
                self._emit_from_worker("featured_packages_ready", json.dumps(packages))
            except Exception as e:
                log.debug(f"Could not fetch featured packages: {e}")
                self._emit_from_worker("featured_packages_ready", json.dumps([]))

        threading.Thread(target=_fetch, daemon=True).start()

    @Slot(result=str)
    def get_current_version(self) -> str:
        from SciQLop import __version__
        return __version__

    @Slot()
    def fetch_latest_release(self) -> None:
        from SciQLop import __version__
        from SciQLop.components.workspaces.backend.workspace_project import fetch_available_versions
        workspace_dir = os.environ.get("SCIQLOP_WORKSPACE_DIR", "")

        def _fetch():
            # PyPI, not GitHub releases: an in-place update installs from PyPI.
            try:
                versions = fetch_available_versions()
                result = json.dumps(release_offer(versions[0], __version__, workspace_dir)) if versions else "null"
            except Exception as e:
                log.debug(f"Could not fetch latest release: {e}")
                result = "null"
            self._emit_from_worker("latest_release_ready", result)

        threading.Thread(target=_fetch, daemon=True).start()

    # --- Action slots ---

    @Slot(str)
    def open_workspace(self, directory: str) -> None:
        from SciQLop.sciqlop_app import switch_workspace
        switch_workspace(directory)

    @Slot(str)
    def create_workspace(self, name: str) -> None:
        name = name.strip()
        if not name:
            raise ValueError("workspace name must not be blank")
        workspaces_manager_instance().create_workspace(name)

    @Slot(str, str, result=bool)
    def delete_workspace(self, directory: str, name: str) -> bool:
        """Ask, then erase the workspace folder. True when it was deleted."""
        if not _confirm_workspace_deletion(name):
            return False
        workspaces_manager_instance().delete_workspace(directory)
        self.workspace_list_changed.emit()
        return True

    @Slot(str)
    def duplicate_workspace(self, directory: str) -> None:
        # copytree over a workspace (which can carry a multi-GB .venv) must
        # not run on the GUI thread -- see workspaces_manager.duplicate_workspace
        # for what gets excluded. The list refreshes once the copy is done.
        def _duplicate():
            try:
                workspaces_manager_instance().duplicate_workspace(directory)
            except Exception as e:
                log.error(f"Failed to duplicate workspace {directory}: {e}")
            self._emit_from_worker("workspace_list_changed")

        threading.Thread(target=_duplicate, daemon=True).start()

    @Slot(result=str)
    def get_active_workspace_dir(self) -> str:
        manager = workspaces_manager_instance()
        if manager.has_workspace:
            return json.dumps(manager.workspace.workspace_dir)
        return json.dumps(None)

    @Slot(str, str, result=str)
    def add_example_to_workspace(self, example_dir: str, workspace_dir: str) -> str:
        result = WorkspaceManager.add_example_to_workspace(example_dir, workspace_dir)
        return json.dumps(result)

    @Slot(str, result=str)
    def get_installed_examples(self, workspace_dir: str) -> str:
        manifest_path = os.path.join(workspace_dir, "workspace.sciqlop")
        if not os.path.exists(manifest_path):
            return json.dumps([])
        from SciQLop.components.workspaces.backend.workspace_manifest import WorkspaceManifest
        manifest = WorkspaceManifest.load_or_repair(manifest_path)
        return json.dumps([{"name": e.name, "version": e.version} for e in manifest.examples])

    @Slot(str, str)
    def add_dependencies_to_workspace(self, workspace_dir: str, dependencies_json: str) -> None:
        from SciQLop.components.workspaces.backend.uv import error_summary, uv_command
        deps = json.loads(dependencies_json)
        manifest_path = os.path.join(workspace_dir, "workspace.sciqlop")
        manifest = WorkspaceManifest.load_or_repair(manifest_path)
        new_deps = [d for d in deps if d not in manifest.requires]
        if not new_deps:
            # The page shows "Installing…" until it hears back: always answer.
            self.dependency_install_finished.emit(json.dumps(
                {"ok": True, "deps": [], "already": deps, "dir": workspace_dir}))
            return

        active_dir = os.environ.get("SCIQLOP_WORKSPACE_DIR", "")
        is_active = os.path.realpath(workspace_dir) == os.path.realpath(active_dir)

        def _install():
            try:
                if is_active:
                    _guarded_install_or_raise(new_deps)
                else:
                    cmd = uv_command("pip", "install", "--dry-run", "--", *new_deps)
                    subprocess.run(cmd, check=True, capture_output=True, text=True)
            except Exception as e:
                log.error(f"Failed to install dependencies: {e}")
                self._emit_from_worker("dependency_install_finished",
                    json.dumps({"ok": False, "deps": new_deps, "dir": workspace_dir, "error": error_summary(e)}))
                return
            with edit_manifest(manifest_path) as current:
                # Same rule as Workspace.add_packages: a newer spec of a package replaces the older one.
                current.requires[:] = _deduplicate_requirements(current.requires + new_deps)
            self._emit_from_worker("dependency_install_finished",
                json.dumps({"ok": True, "deps": new_deps, "dir": workspace_dir}))

        threading.Thread(target=_install, daemon=True).start()

    @Slot(str)
    def open_appstore(self, name: str = "") -> None:
        self.appstore_requested.emit(name or "")

    @Slot()
    def open_appstore_updates(self) -> None:
        self.appstore_updates_requested.emit()

    @Slot()
    def fetch_plugin_updates(self) -> None:
        def _fetch():
            # The index is fetched once per session; installed versions are
            # re-read on every call, so updates done in the store drop out.
            try:
                if self._store_packages is None:
                    self._store_packages = filter_packages(fetch_index(DEFAULT_STORE_URL))
                updates = available_updates(self._store_packages)
            except Exception as e:
                log.debug(f"Could not check plugin updates: {e}")
                updates = []
            self._emit_from_worker("plugin_updates_ready", json.dumps(updates))

        threading.Thread(target=_fetch, daemon=True).start()

    @Slot(str)
    def run_quickstart(self, name: str) -> None:
        from SciQLop.core.sciqlop_application import sciqlop_app
        shortcut = sciqlop_app().quickstart_shortcut(name)
        if shortcut:
            shortcut["callback"]()

    @Slot(str, str)
    def remove_dependency_from_workspace(self, workspace_dir: str, dependency: str) -> None:
        manifest_path = os.path.join(workspace_dir, "workspace.sciqlop")
        try:
            with edit_manifest(manifest_path) as manifest:
                manifest.requires = [d for d in manifest.requires if d != dependency]
        except Exception as e:
            log.error(f"Failed to remove dependency: {e}")

    @Slot(str)
    def fetch_available_core_versions(self, workspace_dir: str) -> None:
        from SciQLop.components.workspaces.backend.workspace_project import fetch_available_versions

        def _fetch():
            try:
                versions = fetch_available_versions()
                self._emit_from_worker("core_versions_ready", json.dumps({
                    "ok": bool(versions),
                    "dir": workspace_dir,
                    "versions": versions,
                }))
            except Exception as e:
                log.error(f"Failed to fetch available SciQLop versions: {e}")
                self._emit_from_worker("core_versions_ready", json.dumps({
                    "ok": False, "dir": workspace_dir, "versions": [],
                }))

        threading.Thread(target=_fetch, daemon=True).start()

    @Slot(str, str)
    def apply_core_version(self, workspace_dir: str, version: str) -> None:
        from SciQLop.components.workspaces.backend import launcher_compat
        from SciQLop.components.workspaces.backend.environment_queue import run_in_turn
        from SciQLop.components.workspaces.backend.uv import error_detail, error_summary
        from SciQLop.components.workspaces.backend.workspace_project import (
            fetch_available_versions, validate_core_version,
        )
        from SciQLop.components.workspaces.backend.workspace_setup import (
            apply_core_version as _apply_core_version,
            dropped_package_names,
            read_dropped_dependencies,
            stage_core_version as _stage_core_version,
        )

        active_dir = os.environ.get("SCIQLOP_WORKSPACE_DIR", "")
        is_active = os.path.realpath(workspace_dir) == os.path.realpath(active_dir)

        def _install():
            try:
                available = fetch_available_versions()
                if not validate_core_version(version, available):
                    self._emit_from_worker("core_update_finished", json.dumps({
                        "ok": False, "dir": workspace_dir, "version": version,
                        "error": f"{version!r} is not an installable SciQLop version",
                    }))
                    return
                if launcher_compat.runs_here(version) is False:
                    self._emit_from_worker("core_update_finished", json.dumps({
                        "ok": False, "dir": workspace_dir, "version": version,
                        "error": f"SciQLop {version} needs a newer SciQLop installer: "
                                 f"download it from {launcher_compat.INSTALLER_DOWNLOAD_URL}",
                    }))
                    return
                try:
                    # The running workspace gets the new version built in its
                    # other venv slot, live after a restart; another one
                    # switches at once (see venv_slots).
                    if is_active:
                        _stage_core_version(workspace_dir, version)
                    else:
                        _apply_core_version(workspace_dir, version)
                    notice = read_dropped_dependencies(workspace_dir)
                    dropped = dropped_package_names(notice["dropped"]) if notice else []
                except Exception as e:
                    log.error(f"Failed to update SciQLop core version: {error_detail(e)}")
                    self._emit_from_worker("core_update_finished", json.dumps({
                        "ok": False, "dir": workspace_dir, "version": version,
                        "error": error_summary(e),
                    }))
                    return
                result = {
                    "ok": True, "dir": workspace_dir, "version": version,
                    "is_active_workspace": is_active,
                }
                result["dropped"] = dropped
                self._emit_from_worker("core_update_finished", json.dumps(result))
            except Exception as e:
                log.error(f"Unexpected error updating SciQLop core version: {e}")
                self._emit_from_worker("core_update_finished", json.dumps({
                    "ok": False, "dir": workspace_dir, "version": version,
                    "error": str(e),
                }))

        run_in_turn(_install)

    @Slot(str)
    def open_url(self, url: str) -> None:
        from PySide6.QtGui import QDesktopServices
        from PySide6.QtCore import QUrl
        QDesktopServices.openUrl(QUrl(url))

    @Slot(str, str)
    def update_workspace_field(self, directory: str, field_json: str) -> None:
        update = json.loads(field_json)
        manifest_path = os.path.join(directory, "workspace.sciqlop")
        try:
            field, value = update["field"], update["value"]
            with edit_manifest(manifest_path) as manifest:
                if hasattr(manifest, field):
                    setattr(manifest, field, value)
        except Exception as e:
            log.error(f"Failed to update workspace field: {e}")
