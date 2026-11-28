"""`sciqlop` from a pip or dev install must start.

Both checks run in a fresh interpreter: they are about what a module does the
first time it is imported, which the test process has long done.
"""

import os
import subprocess
import sys
import textwrap

# PySide 6.12's import hook reads every newly imported module's source, which
# touches the module's ``__getattr__``. A pydantic half-loaded before PySide6
# answers that with an import of its own and fails as circular.
_IMPORT_ORDER_PROBE = textwrap.dedent(
    """
    import SciQLop.sciqlop_launcher as launcher

    def splash_like_session(workspace_name, sciqlop_file, reset_environment=False):
        from PySide6.QtWidgets import QApplication  # noqa: F401
        launcher._apply_proxy_settings()
        return 0, None

    launcher._choose_run_session = lambda: splash_like_session
    raise SystemExit(launcher.main([]))
    """
)

# Any entry point reaching the workspace code (pydantic) before Qt: a script, a test.
_WORKSPACE_FIRST_PROBE = textwrap.dedent(
    """
    from SciQLop.components.workspaces.backend.workspace_manifest import WorkspaceManifest  # noqa: F401
    from SciQLop.components.workspaces.backend.workspace_setup import prepare_workspace  # noqa: F401
    """
)

# The splash prepares the workspace on a worker thread. Its first import of a
# settings class registers it, which only the main thread may do.
_WORKER_PREPARATION_PROBE = textwrap.dedent(
    """
    import sys
    from pathlib import Path
    from PySide6.QtWidgets import QApplication
    import SciQLop.sciqlop_launcher as launcher

    app = QApplication([])

    def prepare(on_output):
        from SciQLop.components.workspaces.backend.workspace_setup import get_globally_enabled_plugins
        get_globally_enabled_plugins()

    _, error = launcher._prepare_on_worker_thread(prepare, Path(sys.executable), print)
    if error:
        print(error, file=sys.stderr)
    raise SystemExit(1 if error else 0)
    """
)


def _run(probe: str) -> subprocess.CompletedProcess:
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen"}
    return subprocess.run([sys.executable, "-c", probe], capture_output=True, text=True, timeout=120, env=env)


def test_launcher_main_survives_pyside_import_hook():
    result = _run(_IMPORT_ORDER_PROBE)
    assert result.returncode == 0, result.stderr[-3000:]


def test_workspace_code_imports_before_qt():
    result = _run(_WORKSPACE_FIRST_PROBE)
    assert result.returncode == 0, result.stderr[-3000:]


def test_splash_worker_can_import_settings():
    result = _run(_WORKER_PREPARATION_PROBE)
    assert result.returncode == 0, result.stderr[-3000:]
