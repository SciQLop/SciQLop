"""Generate a pyproject.toml for a SciQLop workspace virtual environment.

The generated file merges plugin ``python_dependencies`` with workspace
``requires`` from the manifest so that ``uv sync`` can resolve them all
into one coherent environment.
"""

from __future__ import annotations

import hashlib
import importlib.metadata
import json
import logging
import os
import re
import sys
import tomllib
import urllib.request
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Optional, List, Sequence, Union

import packaging.version

from SciQLop.components.workspaces.backend import github_archive
from SciQLop.components.workspaces.backend.workspace_manifest import WorkspaceManifest
from SciQLop.core.common.files import write_text_atomic

log = logging.getLogger(__name__)

# Packages whose version must match the base Python environment exactly.
# These are C extensions or tightly coupled libraries that break if the
# workspace venv installs a different version via transitive dependencies.
#
# ``ipython`` is here because jupyqt drives ``InteractiveShell`` internals:
# IPython 9.16 turned ``run_cell_async(transformed_cell=None)`` into a hard
# TypeError, which kills the jupyverse kernel module on the first execute and
# surfaces as "connection to the Jupyter server could not be established".
_PINNED_BASE_PACKAGES = (
    "PySide6",
    "PySide6-Essentials",
    "PySide6-Addons",
    "PySide6-QtAds",
    "shiboken6",
    "SciQLopPlots",
    "speasy",
    "jupyqt",
    "jupyverse",
    "ipython",
)

# Where a dev (`.dev`) build's workspace venv gets SciQLop from: there is no
# such thing as a released `.dev` version, so a bare "sciqlop[all]" would
# resolve the latest actual release from PyPI instead — silently testing the
# installer against old code. Installing from the tip of main instead lets a
# pre-release build exercise the workspace/install flow against the code it
# was actually built from. From main's current commit as a zip, not
# ``git+``: uv needs the git program for that, and Windows rarely has it.
_SCIQLOP_REPO = ("SciQLop", "SciQLop")

# The pin a user picks to follow main. Not "": an empty pin means "no pin,
# follow the launcher" -- what workspaces created before pinning existed hold.
MAIN_PIN = "main"

# Source of truth for what SciQLop version a workspace can actually install
# -- GitHub release tags (used by the read-only "update available" banner in
# the welcome pane) are not assumed to correspond 1:1 with PyPI releases.
_PYPI_JSON_URL = "https://pypi.org/pypi/SciQLop/json"
_MAX_LISTED_VERSIONS = 15

# Distribution-name prefixes of the embedded Jupyter server stack. jupyqt is
# pinned to the host version, so the fps/jupyverse release train it drives must
# be pinned with it — these ship as one coordinated set and a workspace venv
# that re-resolves only part of it gets a kernel that cannot start.
_PINNED_BASE_TRAINS = ("fps", "jupyverse")

# Packages the workspace requirement list already owns (sciqlop_requirement)
# or the dev launcher's environment provides. Plugins declare "SciQLop>=X"
# in plugin.json for the loader's compat gate, not as an install request:
# that line must never reach uv, where it would replace the [all] pin or,
# for a .dev host, demand a version no index has.
_HOST_PROVIDED_PACKAGES = frozenset({"sciqlop"})

# PEP 508 package name: letters, digits, hyphens, underscores, dots.
# We capture the base name (before any extras bracket or version specifier).
_PKG_NAME_RE = re.compile(r"^([A-Za-z0-9]([A-Za-z0-9._-]*[A-Za-z0-9])?)")
_URL_RE = re.compile(r"^(https?://|git\+https?://)")
_GITHUB_REPO_RE = re.compile(r"github\.com/[^/]+/([^/]+)")
_RELEASE_VERSION_RE = re.compile(r"^\d+(\.\d+){0,3}((a|b|rc)\d+)?$")  # a release or a pre-release


def _canonical(name: str) -> str:
    """Return the PEP 503 canonical form of a distribution name."""
    return re.sub(r"[-_.]+", "-", name).lower()


def _installed_train_packages() -> List[str]:
    """Return installed distributions belonging to a pinned release train."""
    found = {}
    for dist in importlib.metadata.distributions():
        name = dist.metadata["Name"]
        if not name:
            continue
        canonical = _canonical(name)
        if canonical.split("-")[0] in _PINNED_BASE_TRAINS:
            found[canonical] = name
    return sorted(found.values())


def _base_constraints() -> List[str]:
    """Return ``name==version`` pins for base packages present in the running Python."""
    constraints = []
    seen = set()
    for pkg in list(_PINNED_BASE_PACKAGES) + _installed_train_packages():
        canonical = _canonical(pkg)
        if canonical in seen:
            continue
        try:
            version = importlib.metadata.version(pkg)
        except importlib.metadata.PackageNotFoundError:
            continue
        seen.add(canonical)
        constraints.append(f"{pkg}=={version}")
    return constraints


def host_provided_overrides() -> List[str]:
    """Return ``override-dependencies`` entries that neutralise host-provided packages.

    A requirement carrying an always-false environment marker is dropped from
    resolution entirely. We use it to remove *transitive* ``SciQLop`` requirements
    that plugin wheels declare (``Requires-Dist: SciQLop>=X``): the host install
    provides SciQLop through ``--system-site-packages``, and dev-cycle ``.dev``
    versions don't exist on PyPI, so letting uv resolve them pulls a mismatched
    SciQLop (plus its whole pyside6/speasy/shiboken6 stack) into the venv — which
    either shadows the host binaries or makes resolution unsatisfiable.

    Stripping direct deps (``_HOST_PROVIDED_PACKAGES`` above) only covers
    manifest/plugin declarations, not the transitive wheel requirements; this
    override closes that gap and is shared with the appstore install path.
    """
    return [f"{pkg} ; python_version < '0'" for pkg in sorted(_HOST_PROVIDED_PACKAGES)]


def running_sciqlop_version() -> str:
    """Version of the SciQLop the launcher itself came from, or ""."""
    try:
        return importlib.metadata.version("SciQLop")
    except importlib.metadata.PackageNotFoundError:
        return ""


def installed_sciqlop_version(workspace_dir: Path | str) -> str:
    """Version of SciQLop installed in *workspace_dir*'s live venv, or "" before its first sync."""
    from SciQLop.components.workspaces.backend.venv_slots import active_venv_dir
    venv = active_venv_dir(workspace_dir)
    site_dirs = [*venv.glob("lib/python*/site-packages"), venv / "Lib" / "site-packages"]
    paths = [str(d) for d in site_dirs if d.is_dir()]
    if not paths:
        return ""
    return next((d.version for d in importlib.metadata.distributions(name="sciqlop", path=paths)), "")


def is_dev_build_version(pinned_version: str) -> bool:
    """Whether *pinned_version* resolves to the git-main dev-build requirement.

    An empty version (no pin, and a dev launcher), one containing ``.dev``, or
    the explicit ``MAIN_PIN`` all mean the workspace has no real PyPI release
    to install, so it installs main's current commit instead -- see
    ``sciqlop_requirement``.
    """
    return not pinned_version or ".dev" in pinned_version or pinned_version == MAIN_PIN


def sciqlop_requirement(pinned_version: str = "", previous: str | None = None) -> str:
    """The workspace's SciQLop dependency.

    ``[all]`` because the bare package is only the launcher — a workspace venv
    that installed it would have nothing to run.

    A development version installs from the tip of ``main`` instead of being
    pinned: ``0.13.0.dev0`` does not exist on PyPI, and leaving it unpinned
    would silently resolve the latest *released* version, which defeats using
    a dev build to test the installer/workspace flow ahead of a release.
    Released versions pin exactly, which is what makes a workspace
    reproducible.

    *previous* is the workspace's current SciQLop dependency: following main
    while GitHub cannot be reached keeps it.
    """
    version = pinned_version or running_sciqlop_version()
    if is_dev_build_version(version):
        return _main_requirement(previous)
    return f"sciqlop[all]=={version}"


def _main_requirement(previous: str | None) -> str:
    try:
        return github_archive.archive_requirement("sciqlop[all]", *_SCIQLOP_REPO, "main")
    except github_archive.GitHubUnreachable as error:
        if previous:
            log.warning("%s; keeping %s", error, previous)
            return previous
        raise github_archive.GitHubUnreachable(
            f"SciQLop main is installed from GitHub, which cannot be reached ({error}). "
            "Check the network connection, or choose a released SciQLop version.") from error


def _current_sciqlop_requirement(pyproject_path: Path) -> str | None:
    """The SciQLop dependency of the pyproject already at *pyproject_path*, if any."""
    try:
        deps = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))["project"]["dependencies"]
    except (OSError, tomllib.TOMLDecodeError, KeyError, TypeError):
        return None
    return next((dep for dep in deps if _extract_package_name(dep) == "sciqlop"), None)


def _toml_string(value: str) -> str:
    """A TOML basic string: JSON's escapes are valid TOML, so a quote or newline
    in a requirement (from a manifest, %install or a notebook stamp) stays inside it."""
    return json.dumps(value)


def _slugify(name: str) -> str:
    """Convert a human-readable name to a URL/package-safe slug.

    >>> _slugify("My Study")
    'my-study'
    """
    slug = name.lower()
    slug = slug.replace("_", "-")
    slug = re.sub(r"[^a-z0-9-]", "-", slug)
    slug = slug.strip("-")
    return slug


def _project_slug(name: str) -> str:
    """Slug used in the generated PEP 508 project name; never empty.

    `_slugify` only keeps a-z0-9-, so a name that is entirely non-ASCII
    (CJK, Cyrillic, ...) strips to "", producing the invalid project name
    "sciqlop-workspace-" that uv rejects outright. Fall back to a short
    hash of the original name so the workspace can still start.
    """
    slug = _slugify(name)
    if slug:
        return slug
    return "ws-" + hashlib.sha1(name.encode()).hexdigest()[:8]


def _name_from_wheel_url(url: str) -> str | None:
    """Extract the package name from a wheel filename at the end of a URL or a path (/ or \\)."""
    filename = re.split(r"[/\\]", url.split("?")[0].split("#")[0])[-1]
    if filename.endswith(".whl"):
        return filename.split("-")[0].replace("_", "-").lower()
    return None


def _file_uri(path: str) -> str:
    """The file:// URI of a path written for either system, whichever one this is."""
    if path.startswith("file:"):
        return path
    if re.match(r"^[A-Za-z]:[\\/]", path):
        return PureWindowsPath(path).as_uri()
    return (PurePosixPath(path) if path.startswith("/") else Path(path).resolve()).as_uri()


def _local_wheel_requirement(req: str) -> str | None:
    """``name @ file://…`` for a wheel given by its bare path, which pip and uv accept on a command
    line but a pyproject's dependency list does not. None when *req* is not one."""
    name = None if " @ " in req else _name_from_wheel_url(req)
    return f"{name} @ {_file_uri(req)}" if name else None


def _normalize_url_requirement(req: str) -> str:
    """Convert a raw URL to PEP 508 ``name @ url`` format if possible.

    If *req* is already a valid PEP 508 string or the package name cannot be
    guessed, it is returned unchanged.
    """
    stripped = req.strip()
    if not _URL_RE.match(stripped):
        return _local_wheel_requirement(stripped) or stripped
    # For wheel URLs, the filename is the authoritative source for the name
    whl_name = _name_from_wheel_url(stripped)
    if whl_name:
        return f"{whl_name} @ {stripped}"
    m = _GITHUB_REPO_RE.search(stripped)
    if m is None:
        return stripped
    name = m.group(1)
    # Strip common archive suffixes so "spok.git" or "spok/archive/..." → "spok"
    name = re.sub(r"(\.git|/archive/.*)$", "", name)
    return f"{name} @ {stripped}"


def _extract_package_name(req: str) -> str:
    """Return the normalised base package name of a requirement: PEP 508 (``name>=1``, ``name @ url``), a
    wheel given by path or URL (named by its file), or a GitHub URL (named by its repository). Otherwise
    the regex below would name a local wheel by its whole path, a wheel URL "https" and a git URL "git"."""
    wheel = _name_from_wheel_url(req.strip())
    if wheel:
        return wheel
    m = _PKG_NAME_RE.match(_normalize_url_requirement(req))
    if m is None:
        return req.strip().lower()
    return m.group(1).lower().replace("_", "-").replace(".", "-")


def strip_host_provided(reqs: Sequence[str]) -> List[str]:
    """Drop the SciQLop lines plugins/manifests declare (see _HOST_PROVIDED_PACKAGES).

    Used by both the workspace pyproject generator (where the workspace's own
    ``sciqlop[all]`` requirement is authoritative) and the dev launcher's
    pip-install path (where the editable checkout is).
    """
    kept: list[str] = []
    for r in reqs:
        if _extract_package_name(r) in _HOST_PROVIDED_PACKAGES:
            log.debug("Dropping plugin-declared SciQLop requirement %r", r)
            continue
        kept.append(r)
    return kept


def _deduplicate_requirements(reqs: Sequence[str]) -> List[str]:
    """De-duplicate requirements by package name, keeping the *last* occurrence."""
    seen: dict[str, int] = {}
    result: list[str] = []
    for req in reqs:
        key = _extract_package_name(req)
        if key in seen:
            # Remove the earlier entry
            result.pop(seen[key])
            # Adjust indices for entries that shifted
            seen = {k: (v if v < seen[key] else v - 1) for k, v in seen.items() if k != key}
        seen[key] = len(result)
        result.append(req)
    return result


def generate_pyproject_toml(
    manifest: WorkspaceManifest,
    plugin_deps: Sequence[str],
    output_path: Union[str, os.PathLike[str]],
) -> None:
    """Write a ``pyproject.toml`` that merges *manifest* requires and *plugin_deps*.

    Parameters
    ----------
    manifest:
        The parsed workspace manifest (must have ``name`` and ``requires``).
    plugin_deps:
        Additional Python dependency strings contributed by plugins.
    output_path:
        Filesystem path where the generated ``pyproject.toml`` will be written.
    """
    # jupyqt must be installed in the workspace venv (not just inherited from
    # base) so that the lab data files (share/jupyter/lab/) are present under
    # sys.prefix, which is the venv directory at runtime. jupyqt provides them
    # via jupyverse → fps-jupyterlab → jupyterlab-js. Do NOT add the real
    # "jupyterlab" here: it ships the exact same data file paths, and uv's
    # RECORD-based uninstall (no refcounting) means removing or upgrading
    # either package guts the other's files (see lab_assets.repair_lab_assets,
    # which heals venvs already damaged in the field).
    core_requirement = sciqlop_requirement(manifest.sciqlop_version,
                                           previous=_current_sciqlop_requirement(Path(output_path)))
    implicit_deps = [core_requirement, "jupyqt"]
    # Strip the SciQLop lines plugins declare for the loader's compat gate:
    # dedup keeps the last entry per package, so an unstripped
    # "SciQLop>=X" would replace the workspace's own [all] requirement.
    user_deps = strip_host_provided(list(manifest.requires) + list(plugin_deps))
    raw_deps = [_normalize_url_requirement(r) for r in implicit_deps + user_deps]
    all_deps = _deduplicate_requirements(raw_deps)
    slug = _project_slug(manifest.name)

    # Format the dependencies list
    if all_deps:
        deps_lines = "\n".join(f'    {_toml_string(dep)},' for dep in all_deps)
        deps_block = f"dependencies = [\n{deps_lines}\n]"
    else:
        deps_block = "dependencies = [\n]"

    # No constraint block: the workspace owns its whole stack, there is no host
    # environment to pin against. The override keeps uv from enforcing the
    # `SciQLop>=X,<Y` a plugin wheel declares for the loader's compat gate:
    # PEP 440 sorts 0.13.0.dev0 *below* the 0.13.0 floor it targets, so a dev
    # workspace could otherwise never resolve a plugin built for the release
    # being developed. It must repeat the extras: an override without [all]
    # silently drops them from the resolution.
    constraint_block = ""
    override_block = f'override-dependencies = [{_toml_string(core_requirement)}]'

    # Restrict uv resolution to platforms SciQLop actually targets so that
    # marker splits like sys_platform == 'emscripten' (which has no wheels for
    # SciQLop or many native deps) don't break workspace dependency sync.
    environments_block = (
        "environments = [\n"
        "    \"sys_platform == 'linux'\",\n"
        "    \"sys_platform == 'darwin'\",\n"
        "    \"sys_platform == 'win32'\",\n"
        "]"
    )

    content = f"""\
# Auto-generated by SciQLop launcher. Do not edit manually.
# Source of truth: workspace.sciqlop manifest

[project]
name = "sciqlop-workspace-{slug}"
version = "0.0.0"
requires-python = ">={sys.version_info.major}.{sys.version_info.minor}"
{deps_block}

[tool.uv]
package = false
{environments_block}
{override_block}
{constraint_block}
"""

    # Idempotent write: only touch the file when the content actually
    # changes, so its mtime can be used downstream to detect stale lockfiles.
    output = Path(output_path)
    if not output.exists() or output.read_text() != content:
        write_text_atomic(output, content)


def installable_versions(releases: dict, release_candidates: bool) -> List[str]:
    """The PyPI *releases* a workspace may pin, newest first.

    Never yanked or ``.dev`` releases: a ``.dev`` version is a build of main, not a
    release, and pinning it means following main (``is_dev_build_version``).
    Pre-releases (``a``/``b``/``rc``) only with *release_candidates*, and only those
    newer than the latest release: once ``0.15.0`` is out, ``0.15.0rc2`` is noise.
    Both kinds are immutable on PyPI, so either pins as reproducibly.
    """
    versions = []
    for raw, files in releases.items():
        if not files or all(f.get("yanked", False) for f in files):
            continue
        try:
            parsed = packaging.version.Version(raw)
        except packaging.version.InvalidVersion:
            continue
        if not parsed.is_devrelease:
            versions.append(parsed)
    finals = [v for v in versions if v.pre is None]
    newest_final = max(finals, default=None)
    candidates = [v for v in versions if v.pre is not None and (newest_final is None or v > newest_final)]
    listed = sorted(finals + (candidates if release_candidates else []), reverse=True)
    return [str(v) for v in listed[:_MAX_LISTED_VERSIONS]]


def fetch_available_versions(*, timeout: float = 5.0, release_candidates: Optional[bool] = None) -> List[str]:
    """Recent installable SciQLop releases from PyPI, newest first (see ``installable_versions``).

    *release_candidates* defaults to the "SciQLop version" setting. Returns an
    empty list on any network/parsing failure -- callers decide the UI fallback.
    """
    if release_candidates is None:
        from .settings import follows_release_candidates
        release_candidates = follows_release_candidates()
    req = urllib.request.Request(_PYPI_JSON_URL, headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read())
        return installable_versions(data.get("releases", {}), release_candidates)
    except Exception as exc:
        log.debug("Could not fetch PyPI release list: %s", exc)
        return []


def _is_older(version: str, latest: Optional[str]) -> bool:
    if not latest:
        return False
    try:
        return packaging.version.Version(version) < packaging.version.Version(latest)
    except packaging.version.InvalidVersion:
        return False


def core_version_badge(pin: str, running: str, latest: Optional[str]) -> dict:
    """What a workspace card shows about the SciQLop it runs.

    *pin* is the manifest's ``sciqlop_version`` ("" follows the launcher,
    ``MAIN_PIN`` or a ``.dev`` pin follows main), *running* what an unpinned
    workspace runs (its installed version when known), *latest* the newest
    installable release (None until fetched).
    Only a release older than *latest* is outdated; main never is.
    """
    effective = pin or running
    if is_dev_build_version(effective):
        return {"label": "main", "outdated": False,
                "tooltip": "Follows the latest development code (main)."}
    outdated = _is_older(effective, latest)
    follows = "" if pin else " (not pinned)"
    tooltip = f"SciQLop {effective}{follows}."
    if outdated:
        tooltip += f" {latest} is available: open the workspace details to update."
    return {"label": effective, "outdated": outdated, "tooltip": tooltip}


def validate_core_version(version: str, available: Sequence[str]) -> bool:
    """True if *version* is safe to write into a workspace manifest.

    Accepts the empty string (no pin: follow the launcher's version),
    ``MAIN_PIN`` (install from main), an exact match against *available* (which
    should come from ``fetch_available_versions()``), or any string shaped
    like a bare release version (digits and dots, optionally a/b/rc and digits) even when it isn't
    in *available* -- covers a workspace whose pin is older than the
    recent-N window, or a PyPI fetch that failed entirely. This is the real
    security boundary: the dropdown a user picks from in the UI is not one,
    since a QWebChannel caller can invoke the backend slot with an
    arbitrary string, and the value is later interpolated into
    ``sciqlop_requirement()``'s output -- nothing containing whitespace,
    quotes, ``@``, ``/``, or PEP 440 specifier/URL/VCS syntax can match the
    bare-version pattern.
    """
    if version in ("", MAIN_PIN):
        return True
    if version in available:
        return True
    return bool(_RELEASE_VERSION_RE.match(version))
