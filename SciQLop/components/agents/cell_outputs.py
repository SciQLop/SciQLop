"""Reads the outputs of a cell, in the notebook format (https://nbformat.readthedocs.io)."""
from __future__ import annotations

import base64
import re
from typing import Any, Dict, List, Optional

_ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
_RULE_RE = re.compile(r"\A-{70,}\n")


def without_colours(text: str) -> str:
    return _ANSI_RE.sub("", text)


def printed(outputs: List[Dict[str, Any]], stream: str) -> str:
    return "".join(o["text"] for o in outputs if o["output_type"] == "stream" and o["name"] == stream)


def value_text(outputs: List[Dict[str, Any]]) -> Optional[str]:
    """Of the cell's last expression."""
    return next((o["data"].get("text/plain", "") for o in outputs if o["output_type"] == "execute_result"), None)


def last_picture(outputs: List[Dict[str, Any]]) -> Optional[bytes]:
    pictures = [o["data"]["image/png"] for o in outputs if "image/png" in o.get("data", {})]
    return base64.b64decode(pictures[-1]) if pictures else None


def error_text(error: Dict[str, Any]) -> str:
    """With where it comes from, when the kernel says so."""
    traceback = _RULE_RE.sub("", without_colours("\n".join(error["traceback"])))
    return traceback or f"{error['ename']}: {error['evalue']}".rstrip(": ")
