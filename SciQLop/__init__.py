from importlib.metadata import PackageNotFoundError, version as _pkg_version


def _import_pyside_before_pydantic() -> None:
    """PySide 6.12's import hook reads each new module's source, which touches its
    ``__getattr__``; a pydantic half-loaded before PySide6 answers with an import of
    its own and fails as circular. Loading PySide6 first keeps every later pydantic
    import out of that path. A thin launcher install has no PySide6, and no hook."""
    try:
        import PySide6  # noqa: F401
    except ImportError:
        pass


_import_pyside_before_pydantic()

try:
    __version__ = _pkg_version("SciQLop")
except PackageNotFoundError:
    __version__ = "0.0.0+unknown"

__author__ = 'Alexis Jeandet'
__author_email__ = 'alexis.jeandet@member.fsf.org'
__url__ = 'https://github.com/SciQLop/SciQLop'
__description__ = 'SciQLop is a scientific data analysis and visualization platform'
__license__ = 'GPL-3.0'
__keywords__ = 'scientific data analysis visualization'

import os

sciqlop_root = os.path.dirname(os.path.abspath(__file__))
