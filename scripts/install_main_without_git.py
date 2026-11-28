"""CI check: a workspace that follows SciQLop main installs on a machine with no git program.

uv needs git for ``git+https://`` requirements, and most Windows machines have none.
Run it from a launcher-only install (``pip install .``), with git removed from PATH.
"""
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from SciQLop.components.workspaces.backend.workspace_manifest import WorkspaceManifest
from SciQLop.components.workspaces.backend.workspace_setup import prepare_workspace


def main() -> int:
    if shutil.which("git"):
        print(f"git is still on PATH: {shutil.which('git')}", file=sys.stderr)
        return 1
    workspace = Path(tempfile.mkdtemp()) / "main"
    workspace.mkdir()
    WorkspaceManifest(name="Main", sciqlop_version="main").save(workspace / "workspace.sciqlop")
    python = prepare_workspace(workspace, on_output=print, strict=True)
    subprocess.run([str(python), "-c", "import importlib.metadata as m; print('SciQLop', m.version('sciqlop'))"],
                   check=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
