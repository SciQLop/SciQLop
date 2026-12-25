"""Serialize a chat transcript (list of ChatMessage) to Markdown.

Pure rendering of the in-memory message/block model, so a saved .md mirrors the
in-app transcript: role headings, assistant text as-is, thinking as a blockquote,
images as links, plans as check lists and steps as list items.
"""
from __future__ import annotations

from typing import Any, List

from .messages import (
    DEFAULT_ROLE_LABELS,
    ChatMessage,
    ImageBlock,
    PlanBlock,
    TextBlock,
    ThinkingBlock,
    ToolActivityBlock,
)
from .tool_words import shortened, step_detail, step_label

def _block_md(block: Any) -> List[str]:
    if isinstance(block, ThinkingBlock):
        text = (block.text or "").strip()
        if not text:
            return []
        return ["> " + line for line in text.splitlines()]
    if isinstance(block, TextBlock):
        return [(block.text or "").rstrip()]
    if isinstance(block, ImageBlock):
        return [f"![image]({block.path})"]
    if isinstance(block, PlanBlock):
        return [f"- [{'x' if entry.status == 'completed' else ' '}] {entry.text}" for entry in block.entries]
    if isinstance(block, ToolActivityBlock):
        return _step_md(block)
    return []


def _step_md(block: ToolActivityBlock) -> List[str]:
    detail = step_detail(block.tool_name, block.tool_input)
    line = f"- {'✗ ' if block.failed else ''}{step_label(block.tool_name, not block.failed)}"
    result = shortened(" ".join((block.result or "").split()), 200)
    return [f"{line}: `{detail}`" if detail else line, *([f"  - ↳ {result}"] if result else [])]


def transcript_to_markdown(messages: List[ChatMessage], title: str = "SciQLop chat",
                           assistant: str = "Assistant") -> str:
    roles = {**DEFAULT_ROLE_LABELS, "assistant": assistant}
    lines: List[str] = [f"# {title}", ""]
    for msg in messages:
        role = roles.get(getattr(msg, "role", ""), getattr(msg, "role", "?"))
        lines.append(f"## {role}")
        lines.append("")
        for block in getattr(msg, "blocks", []) or []:
            rendered = _block_md(block)
            if rendered:
                lines.extend(rendered)
                lines.append("")
        if getattr(msg, "note", ""):
            lines += [f"*{msg.note}*", ""]
    return "\n".join(lines).rstrip() + "\n"
