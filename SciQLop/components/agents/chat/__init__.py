"""Chat UI primitives: typed message/block model and Qt widgets.

`ChatMessage`, `TextBlock`, `ThinkingBlock`, `ImageBlock` are the data model
shared across backends; `web_view.WebTranscriptView` draws them. `ChatInput` handles image paste into a dock-owned tempdir.
"""
from ._images import write_b64_image
from .input_box import ChatInput
from .messages import (
    ChatMessage,
    ImageBlock,
    PlanBlock,
    PlanEntry,
    SlashCommand,
    TextBlock,
    ThinkingBlock,
    ToolActivityBlock,
)

__all__ = [
    "ChatInput",
    "ChatMessage",
    "ImageBlock",
    "PlanBlock",
    "PlanEntry",
    "SlashCommand",
    "TextBlock",
    "ThinkingBlock",
    "ToolActivityBlock",
    "write_b64_image",
]
