import os
import re
import shutil
import subprocess
import sys
from functools import lru_cache
from typing import List, Optional


def _find_bundled_uv() -> Optional[str]:
    """Check known bundled locations for uv (AppImage, MSIX)."""
    # AppImage: $APPDIR/opt/uv/uv
    appdir = os.environ.get("APPDIR")
    if appdir:
        candidate = os.path.join(appdir, "opt", "uv", "uv")
        if os.path.exists(candidate):
            return candidate
    # MSIX / Windows bundle: <package_root>/uv/uv.exe (sibling of python/)
    # sys.executable = <root>/python/python.exe → two dirname calls
    if os.environ.get("SCIQLOP_BUNDLED"):
        package_root = os.path.dirname(os.path.dirname(sys.executable))
        candidate = os.path.join(package_root, "uv", "uv.exe" if sys.platform == "win32" else "uv")
        if os.path.exists(candidate):
            return candidate
    return None


def _find_installed_uv() -> Optional[str]:
    """The uv pip installed with SciQLop. It is not on PATH when its venv isn't activated."""
    try:
        from uv import find_uv_bin
        return find_uv_bin()
    except (ImportError, FileNotFoundError):
        return None


def find_uv() -> Optional[str]:
    """Resolve the uv binary path.

    Checks bundled locations first (AppImage, MSIX), then PATH, then the uv
    installed beside SciQLop.  Returns None if uv cannot be found.
    """
    return _find_bundled_uv() or shutil.which("uv") or _find_installed_uv()


def _uv_version(uv_path: str) -> Optional[tuple[int, int]]:
    try:
        said = subprocess.run([uv_path, "--version"], capture_output=True, text=True, timeout=30,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    found = re.match(r"uv (\d+)\.(\d+)", said)
    return (int(found[1]), int(found[2])) if found else None


@lru_cache
def _system_certs_option(uv_path: str) -> str:
    """The option that makes uv trust the system's certificates. uv 0.11 renamed it and uv 0.14 refuses the old
    name; the uv on PATH is the user's, of any version."""
    version = _uv_version(uv_path)
    return "--native-tls" if version is not None and version < (0, 11) else "--system-certs"


def uv_command(*args: str) -> List[str]:
    """Build a command list for invoking uv with the given arguments.

    uv always trusts the system's certificates: a company proxy signs its traffic with its own root certificate,
    which is only there. Without it uv refuses the connection.

    Raises RuntimeError if uv cannot be found.
    """
    uv_path = find_uv()
    if uv_path is None:
        raise RuntimeError("Could not find uv executable")
    return [uv_path, _system_certs_option(uv_path), *args]


def error_detail(exc: Exception) -> str:
    """Human-readable cause for a failed uv run.

    ``str(CalledProcessError)`` is only "… returned non-zero exit status N";
    the actual reason (proxy/TLS/auth) is in ``.stderr``. Prefer it so the
    failure is diagnosable instead of a bare "Failed".
    """
    stderr = (getattr(exc, "stderr", None) or "").strip()
    return stderr or str(exc)
