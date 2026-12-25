"""Whose tool is an ACP agent asking permission for?

The model can write a call's title (opencode shows a shell command's description there), so a title is a
label for people. The agent program itself sets the name and the kind: only those are evidence.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Dict, Optional, Set

_SERVER = {"mcp", "sciqlop"}  # what agents put before a tool's name: mcp__sciqlop__x, mcp_sciqlop.x, sciqlop_x
_PREFIX_WORDS = re.compile(r"[_./]+")


@dataclass(frozen=True)
class ToolCall:
    title: str = ""
    name: str = ""
    kind: Optional[str] = None
    raw_input: Optional[dict] = None


def announced(update) -> Dict[str, Any]:
    """What an update says about a call; what it leaves out keeps its earlier value."""
    meta = getattr(update, "field_meta", None) or {}
    raw_input = getattr(update, "raw_input", None)
    fields = {
        "title": getattr(update, "title", None),
        "name": getattr(update, "name", None) or meta.get("tool_name"),
        "kind": getattr(update, "kind", None),
        "raw_input": raw_input if isinstance(raw_input, dict) else None,
    }
    return {key: value for key, value in fields.items() if value is not None}


class ToolCalls:
    """The calls an agent announced: a permission request may carry nothing but the call's id (Vibe)."""

    def __init__(self):
        self._fields: Dict[str, Dict[str, Any]] = {}
        self.refused: Set[str] = set()

    def remember(self, update) -> None:
        self._fields.setdefault(update.tool_call_id, {}).update(announced(update))

    def complete(self, request) -> ToolCall:
        known = self._fields.get(getattr(request, "tool_call_id", None), {})
        return ToolCall(**{**known, **announced(request)})


def _named_tool(name: str, tools: Dict[str, dict]) -> Optional[str]:
    for tool in tools:
        prefix = name.removesuffix(tool)
        if name == tool or (prefix != name and prefix[-1] in "_./"
                            and set(_PREFIX_WORDS.split(prefix)) - {""} <= _SERVER):
            return tool
    return None


def sciqlop_tool(call: ToolCall, tools: Dict[str, dict]) -> Optional[str]:
    """The SciQLop tool this call is for, or None unless that is certain."""
    if call.name:
        return _named_tool(call.name, tools)
    name = _named_tool(call.title, tools)
    if name is None or tools[name].get("gated") or call.kind != "other" or call.raw_input is None:
        return None
    return name if call.raw_input.keys() <= tools[name]["input_schema"].get("properties", {}).keys() else None
