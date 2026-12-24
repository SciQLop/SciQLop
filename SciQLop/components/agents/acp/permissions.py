"""Whose tool is an ACP agent asking permission for?

The model can write a call's title (opencode shows a shell command's description there), so a title is a
label for people. The agent program itself sets the name and the kind: only those are evidence.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Dict, Optional

_SEPARATORS = re.compile(r"__|[./]")


@dataclass(frozen=True)
class ToolCall:
    title: str = ""
    name: str = ""
    kind: Optional[str] = None
    raw_input: Optional[dict] = None


def _known_fields(update) -> Dict[str, Any]:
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

    def remember(self, update) -> None:
        self._fields.setdefault(update.tool_call_id, {}).update(_known_fields(update))

    def complete(self, request) -> ToolCall:
        announced = self._fields.get(getattr(request, "tool_call_id", None), {})
        return ToolCall(**{**announced, **_known_fields(request)})


def _last_part(name: str) -> str:
    return _SEPARATORS.split(name)[-1]


def sciqlop_tool(call: ToolCall, tools: Dict[str, dict]) -> Optional[str]:
    """The SciQLop tool this call is for, or None unless that is certain."""
    if call.name:
        name = _last_part(call.name)
        return name if name in tools else None
    name = _last_part(call.title)
    tool = tools.get(name)
    if tool is None or tool.get("gated") or call.kind not in (None, "other") or call.raw_input is None:
        return None
    return name if call.raw_input.keys() <= tool["input_schema"].get("properties", {}).keys() else None
