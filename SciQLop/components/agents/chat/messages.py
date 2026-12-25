"""What a conversation is made of: messages and their blocks. No Qt here."""
from __future__ import annotations

import uuid as _uuid
from dataclasses import dataclass, field
from typing import List, Literal, Optional, Union


@dataclass
class TextBlock:
    """Markdown text. ``complete=True`` marks a self-contained markdown unit
    (a whole assistant message); ``False`` marks a streaming delta that the
    dock may merge with the next one."""
    text: str = ""
    complete: bool = False


@dataclass
class ThinkingBlock:
    """Model thinking, rendered dimmed instead of as markdown."""
    text: str = ""
    complete: bool = False


@dataclass
class ImageBlock:
    path: str


@dataclass
class ToolActivityBlock:
    """One tool call the agent made. ``result`` is filled in when the matching
    tool_result arrives (correlated by ``tool_use_id``). ``id`` is stable across
    re-renders so the collapse state survives."""
    tool_name: str = ""
    tool_input: dict = field(default_factory=dict)
    result: Optional[str] = None
    tool_use_id: str = ""
    id: str = field(default_factory=lambda: _uuid.uuid4().hex)


ContentBlock = Union[TextBlock, ThinkingBlock, ImageBlock, ToolActivityBlock]


@dataclass
class ChatMessage:
    role: Literal["user", "assistant", "error"]
    blocks: List[ContentBlock] = field(default_factory=list)
    done: bool = False

DEFAULT_ROLE_LABELS = {"user": "You", "assistant": "Assistant", "error": "Error"}
