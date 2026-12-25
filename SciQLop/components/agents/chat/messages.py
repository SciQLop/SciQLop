"""What a conversation is made of: messages and their blocks. No Qt here."""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, List, Literal, Optional, Union

if TYPE_CHECKING:
    from ..panel_changes import PanelChanges


def _new_id() -> str:
    return uuid.uuid4().hex


@dataclass
class TextBlock:
    """Markdown text. ``complete=True`` marks a self-contained markdown unit
    (a whole assistant message); ``False`` marks a streaming delta that the
    dock may merge with the next one."""
    text: str = ""
    complete: bool = False
    id: str = field(default_factory=_new_id, compare=False)


@dataclass
class ThinkingBlock:
    """Model thinking, folded once the answer goes on."""
    text: str = ""
    complete: bool = False
    id: str = field(default_factory=_new_id, compare=False)


@dataclass
class ImageBlock:
    path: str


@dataclass
class ToolActivityBlock:
    """One tool call the agent made. A block with the ``tool_use_id`` of an earlier one completes it: what it says
    replaces what was known. ``failed`` stays None for an agent that doesn't tell. ``id`` is stable across
    re-renders, so an open step stays open."""
    tool_name: str = ""
    tool_input: dict = field(default_factory=dict)
    result: Optional[str] = None
    tool_use_id: str = ""
    id: str = field(default_factory=_new_id)
    failed: Optional[bool] = None


@dataclass
class PlanEntry:
    text: str
    status: Literal["pending", "in_progress", "completed"] = "pending"


@dataclass
class PlanBlock:
    """What the agent plans to do, whole: it replaces the message's earlier plan."""
    entries: List[PlanEntry] = field(default_factory=list)


ContentBlock = Union[TextBlock, ThinkingBlock, ImageBlock, ToolActivityBlock, PlanBlock]


@dataclass
class ChatMessage:
    role: Literal["user", "assistant", "error"]
    blocks: List[ContentBlock] = field(default_factory=list)
    done: bool = False
    note: str = ""  # a last word from SciQLop: "Stopped."
    retry: bool = False  # the question before it can be asked again
    references: tuple = ()  # what the names in a question stand for
    changes: Optional[PanelChanges] = None  # what the answer did to the panels
    undone: str = ""  # its summary, once taken back
    not_undone: str = ""  # what could not be


DEFAULT_ROLE_LABELS = {"user": "You", "assistant": "Assistant", "error": "Error"}


class SlashCommand(str):
    """A command of the agent, with what it does; a plain string for whoever only wants its name."""

    def __new__(cls, name: str, description: str = ""):
        command = super().__new__(cls, name)
        command.description = description
        return command


def append_block(message: ChatMessage, block: ContentBlock) -> None:
    """Add what an agent just said to its message: text goes on, steps and plans are completed in place."""
    if isinstance(block, (TextBlock, ThinkingBlock)):
        _continue_text(message, block)
    elif isinstance(block, ToolActivityBlock):
        _complete_step(message, block)
    elif isinstance(block, PlanBlock):
        _replace_plan(message, block)
    else:
        message.blocks.append(block)


def _continue_text(message: ChatMessage, block: Union[TextBlock, ThinkingBlock]) -> None:
    last = message.blocks[-1] if message.blocks else None
    if type(last) is type(block) and not last.complete:
        last.text += block.text
        last.complete = block.complete
    elif block.text:
        message.blocks.append(block)


def _complete_step(message: ChatMessage, block: ToolActivityBlock) -> None:
    known = next((b for b in message.blocks if isinstance(b, ToolActivityBlock)
                  and block.tool_use_id and b.tool_use_id == block.tool_use_id), None)
    if known is None:
        message.blocks.append(block)
        return
    if block.tool_name or block.tool_input:
        known.tool_name = block.tool_name or known.tool_name
        known.tool_input = block.tool_input
    if block.result is not None:
        known.result = block.result
    if block.failed is not None:
        known.failed = block.failed


def _replace_plan(message: ChatMessage, block: PlanBlock) -> None:
    known = next((b for b in message.blocks if isinstance(b, PlanBlock)), None)
    if known is None:
        message.blocks.append(block)
    else:
        known.entries = block.entries
