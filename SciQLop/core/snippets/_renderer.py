"""Jinja2 environment for snippet templates.

Templates live next to this module under ``templates/``. Same convention as
``SciQLop/components/theming/stylesheet.py`` and ``core/web_channel_page.py``.
"""
from __future__ import annotations

import os
from typing import Any

from jinja2 import Environment, FileSystemLoader, StrictUndefined

_TEMPLATES_DIR = os.path.join(os.path.dirname(__file__), "templates")


def py_str(text: str) -> str:
    """A double-quoted Python literal of ``text`` on one line: names in a snippet never end the string."""
    return '"' + "".join(c if c.isprintable() and c not in '"\\' else _escaped(c) for c in str(text)) + '"'


def _escaped(c: str) -> str:
    if c in '"\\':
        return "\\" + c
    return f"\\u{ord(c):04x}" if ord(c) < 0x10000 else f"\\U{ord(c):08x}"


def comment_text(text: str) -> str:
    """``text`` for a ``#`` comment: line breaks and other control characters become spaces, so a name never
    ends the comment."""
    return "".join(c if c.isprintable() else " " for c in str(text))


_env = Environment(
    loader=FileSystemLoader(_TEMPLATES_DIR),
    keep_trailing_newline=True,
    trim_blocks=True,
    lstrip_blocks=True,
    undefined=StrictUndefined,
)
_env.filters.update(pystr=py_str, comment=comment_text)


def render_snippet(template_name: str, **variables: Any) -> str:
    """Render a template under ``SciQLop/core/snippets/templates/``."""
    return _env.get_template(template_name).render(**variables)
