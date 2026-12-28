"""Translate ACP session updates into SciQLop chat StreamBlocks.

Chunks are already incremental deltas; they forward as incomplete blocks,
closed when the other kind interrupts or the turn ends. Every update about a
tool call yields an activity block with its id, which completes the first one
(`append_block`), plus ImageBlocks for inline screenshots.

Note: chunks are deltas on the wire for both kimi and opencode (verified
2026-08-10 against `opencode acp` 1.18.15 — the accumulation the old
opencode-agent-sdk exposed was its own `_text_buffer`, not the protocol). An
agent that ever streams *accumulated snapshots* needs a diffing translator —
subclass or wrap this one rather than piling a mode flag in here.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from ..backend import StreamBlock
from ..chat import (
    ImageBlock,
    PlanBlock,
    PlanEntry,
    TextBlock,
    ThinkingBlock,
    ToolActivityBlock,
    write_b64_image,
)
from ..chat.tool_words import bare_name
from .permissions import ToolCall, announced

try:
    from acp.schema import (
        AgentMessageChunk,
        AgentPlanUpdate,
        AgentThoughtChunk,
        ToolCallProgress,
        ToolCallStart,
    )
    _ACP_AVAILABLE = True
except Exception:  # pragma: no cover
    _ACP_AVAILABLE = False

    class AgentMessageChunk:  # type: ignore[no-redef]
        pass

    class AgentPlanUpdate:  # type: ignore[no-redef]
        pass

    class AgentThoughtChunk:  # type: ignore[no-redef]
        pass

    class ToolCallProgress:  # type: ignore[no-redef]
        pass

    class ToolCallStart:  # type: ignore[no-redef]
        pass


Picture = Tuple[str, str]  # base64 data, type
_BY_KIND = {"execute": "shell", "read": "read", "edit": "edit", "search": "grep", "fetch": "webfetch"}
_FAILED = {"failed": True, "completed": False}


class AcpStreamTranslator:
    """Feed it session updates; it yields the blocks to append to the chat."""

    def __init__(self, tempdir: Path, take_picture: Callable[[], Optional[Picture]] = lambda: None):
        """``take_picture``: the next picture SciQLop's own tools made, for the agents that empty them (Vibe).
        simplify: they are taken in order, so two calls ending at once may swap theirs; both are shown."""
        self._tempdir = tempdir
        self._take_picture = take_picture
        self._pictured: Set[str] = set()  # calls
        self._open: Optional[type] = None  # TextBlock | ThinkingBlock | None

    def feed(self, update) -> List[StreamBlock]:
        if isinstance(update, AgentMessageChunk) and getattr(update.content, "data", None):
            return [self._close(), *self._image_blocks([_picture(update.content)])]
        if isinstance(update, AgentMessageChunk):
            return [self._switch(TextBlock),
                    TextBlock(text=getattr(update.content, "text", ""), complete=False)]
        if isinstance(update, AgentThoughtChunk):
            return [self._switch(ThinkingBlock),
                    ThinkingBlock(text=getattr(update.content, "text", ""), complete=False)]
        if isinstance(update, ToolActivityBlock):  # SciQLop's own word on a call: refused
            return [self._close(), update]
        if isinstance(update, AgentPlanUpdate):
            return [self._close(), PlanBlock([PlanEntry(e.content, e.status) for e in update.entries])]
        if isinstance(update, ToolCallStart):
            return [self._close(), *self._call_blocks(update, *step_name(ToolCall(**announced(update))))]
        if isinstance(update, ToolCallProgress):
            raw_input = raw_input_dict(update.raw_input)
            return self._call_blocks(update, "", raw_input)
        return []

    def flush(self) -> List[StreamBlock]:
        return [self._close()]

    def _call_blocks(self, update, name: str, arguments: dict) -> List[StreamBlock]:
        text, images = tool_output(update)
        step = ToolActivityBlock(tool_name=name, tool_input=arguments, tool_use_id=update.tool_call_id or "",
                                 result=text or None, failed=_FAILED.get(update.status))
        steps = script_steps(step, update) or [step]
        return [*self._image_blocks(images or self._pictures_of_raw_result(update)), *filter(_says_something, steps)]

    def _pictures_of_raw_result(self, update) -> List[Picture]:
        pictures = raw_pictures(update.raw_output)
        if not pictures or update.tool_call_id in self._pictured:
            return []
        self._pictured.add(update.tool_call_id)
        found = ((data, mime) if data else self._take_picture() for data, mime in pictures)
        return [picture for picture in found if picture is not None]

    def _image_blocks(self, pictures: List[Picture]) -> List[ImageBlock]:
        paths = [write_b64_image(data, mime, self._tempdir, prefix="tool") for data, mime in pictures]
        return [ImageBlock(path=path) for path in paths if path]

    def _switch(self, kind: type) -> Optional[StreamBlock]:
        closing = None
        if self._open is not None and self._open is not kind:
            closing = self._close()
        self._open = kind
        return closing

    def _close(self) -> Optional[StreamBlock]:
        if self._open is not None:
            cls = self._open
            self._open = None
            return cls(text="", complete=True)
        return None


def _says_something(step: ToolActivityBlock) -> bool:
    return bool(step.tool_name or step.tool_input or step.result or step.failed is not None)


def step_name(call: ToolCall) -> Tuple[str, dict]:
    """(tool, arguments). A title written by the model is no name: then the kind of call is, and the title its input."""
    arguments = call.raw_input or {}
    if call.name:
        return bare_name(call.name), arguments
    if " " in call.title and call.kind in _BY_KIND:
        return _BY_KIND[call.kind], arguments or {"title": call.title}
    return bare_name(call.title), arguments


def script_steps(step: ToolActivityBlock, update) -> List[ToolActivityBlock]:
    """opencode's `execute` runs a script that calls the tools, and tells which it called: one step for each."""
    calls = _calls_of_script(update)
    steps = [ToolActivityBlock(tool_name=bare_name(call["tool"]), tool_input=raw_input_dict(call.get("input")),
                               tool_use_id=f"{step.tool_use_id}/{i}" if i else step.tool_use_id,
                               failed=_FAILED.get(call.get("status"))) for i, call in enumerate(calls)]
    if steps:
        steps[-1].result = step.result
        steps[-1].failed = steps[-1].failed or step.failed
    return steps


def _calls_of_script(update) -> List[Dict[str, Any]]:
    raw = update.raw_output if isinstance(update.raw_output, dict) else {}
    metadata = raw.get("metadata")
    calls = metadata.get("toolCalls") if isinstance(metadata, dict) else None
    return [call for call in calls or [] if isinstance(call, dict) and call.get("tool", "search") != "search"]


def raw_input_dict(raw_input: Any) -> dict:
    return raw_input if isinstance(raw_input, dict) else {}


def raw_pictures(raw: Any) -> List[Picture]:
    """The pictures of an MCP result; Vibe leaves them there with no data."""
    content = raw.get("content") if isinstance(raw, dict) else None
    return [(item.get("data") or "", item.get("mimeType") or "image/png")
            for item in (content if isinstance(content, list) else [])
            if isinstance(item, dict) and item.get("type") == "image"]


def _picture(block) -> Picture:
    return block.data, getattr(block, "mime_type", None) or "image/png"


def tool_output(update) -> Tuple[str, List[Picture]]:
    """Extract (text, [(b64 data, mime)]) from an update about a tool call."""
    texts: List[str] = []
    images: List[Picture] = []
    for content in update.content or []:
        inner = getattr(content, "content", None)
        items = inner if isinstance(inner, list) else [inner]
        for item in items:
            if item is None:
                continue
            text = getattr(item, "text", None)
            if text is not None:
                texts.append(text)
                continue
            if getattr(item, "data", None) is not None:
                images.append(_picture(item))
    raw = update.raw_output
    if not texts and isinstance(raw, str):
        texts.append(raw)
    if not texts and isinstance(raw, dict):
        texts += [raw[name] for name in ("stdout", "stderr") if isinstance(raw.get(name), str)]
    return "\n".join(t for t in texts if t), images
