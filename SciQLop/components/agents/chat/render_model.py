"""Turn a conversation into the JSON model its web page (`web_view.py`) draws."""
from __future__ import annotations

import base64
import os
from functools import lru_cache
from itertools import groupby
from typing import Callable, Dict, List, Optional

from PySide6.QtCore import QBuffer, QIODevice, Qt
from PySide6.QtGui import QImage

from .code_blocks import CodeBlock, code_blocks
from .code_runs import Run
from .go_to import is_product
from .messages import ChatMessage, ContentBlock, ImageBlock, PlanBlock, TextBlock, ThinkingBlock, ToolActivityBlock
from .places import Place, places
from .tool_words import arguments_text, problem_of, step_detail, step_label

RunOf = Callable[[str], Optional[Run]]

_IMAGE_MAX_WIDTH_PX = 720
_SHOWN_CHARACTERS = 4000
_STEPS_IN_A_ROW = 3  # more fold into one line once the answer is done


def _image_data_url(path: str) -> Optional[str]:
    """PNG data URL for *path*, encoded once per file version: the transcript
    rebuilds its model on every streaming refresh."""
    try:
        stat = os.stat(path)
    except OSError:
        return None
    return _encoded_image(path, stat.st_mtime_ns, stat.st_size)


# simplify: a fixed-size LRU; a session with more than 64 distinct images
# re-encodes the oldest on each refresh. Raise it (or cache per message) then.
@lru_cache(maxsize=64)
def _encoded_image(path: str, _mtime_ns: int, _size: int) -> Optional[str]:
    image = QImage(path)
    if image.isNull():
        return None
    if image.width() > _IMAGE_MAX_WIDTH_PX:
        image = image.scaledToWidth(
            _IMAGE_MAX_WIDTH_PX, Qt.TransformationMode.SmoothTransformation)
    buf = QBuffer()
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buf, "PNG")
    return "data:image/png;base64," + base64.b64encode(buf.data().data()).decode()


def _capped(text: str) -> str:
    more = len(text) - _SHOWN_CHARACTERS
    return text if more <= 0 else f"{text[:_SHOWN_CHARACTERS]}\n… {more} more characters"


def _state(block: ToolActivityBlock, answering: bool) -> str:
    if block.failed is not None:
        return "failed" if block.failed else "done"
    return "running" if answering and block.result is None else "unknown"


def _step_part(block: ToolActivityBlock, answering: bool, opened: Dict[str, bool]) -> dict:
    state = _state(block, answering)
    part = {
        "type": "step",
        "id": block.id,
        "label": step_label(block.tool_name, state in ("done", "unknown")),
        "detail": step_detail(block.tool_name, block.tool_input),
        "state": state,
        "problem": problem_of(block.result) if state == "failed" else "",
        "open": opened.get(block.id, False),
    }
    if part["open"]:
        part["input"] = _capped(arguments_text(block.tool_input))
        part["result"] = _capped((block.result or "").strip())
    return part


def _thinking_part(block: ThinkingBlock, thinking: bool, opened: Dict[str, bool]) -> dict:
    is_open = opened.get(block.id, thinking)
    return {"type": "thinking", "id": block.id, "label": "Thinking…" if thinking else "Thought",
            "open": is_open, "text": block.text if is_open else ""}


def _group_part(blocks: List[ContentBlock], parts: List[dict], opened: Dict[str, bool]) -> dict:
    group_id = f"group-{blocks[0].id}"
    steps = [part for part in parts if part["type"] == "step"]
    failed = sum(step["state"] == "failed" for step in steps)
    is_open = opened.get(group_id, any(part["open"] for part in parts))
    return {"type": "group", "id": group_id, "open": is_open, "parts": parts if is_open else [],
            "label": f"{len(steps)} steps" + (f", {failed} failed" if failed else "")}


def _image_part(block: ImageBlock) -> dict:
    data_url = _image_data_url(block.path)
    return {"type": "image", "data_url": data_url} if data_url else {"type": "text", "markdown": "*[missing image]*"}


def _plan_part(block: PlanBlock) -> dict:
    return {"type": "plan", "entries": [{"text": entry.text, "status": entry.status} for entry in block.entries]}


def _is_work(block: ContentBlock) -> bool:
    return isinstance(block, (ThinkingBlock, ToolActivityBlock))


def _work_parts(blocks: List[ContentBlock], message: ChatMessage, opened: Dict[str, bool]) -> List[dict]:
    parts = [
        _step_part(block, not message.done, opened) if isinstance(block, ToolActivityBlock)
        else _thinking_part(block, not message.done and block is message.blocks[-1], opened)
        for block in blocks]
    folds = message.done and sum(part["type"] == "step" for part in parts) > _STEPS_IN_A_ROW
    return [_group_part(blocks, parts, opened)] if folds else parts


def code_id(block: TextBlock, index: int) -> str:
    return f"{block.id}:{index}"


def _shown_output(part: dict) -> dict:
    return {**part, "text": _capped(part["text"])} if part["type"] == "text" else part


def _code_part(block: TextBlock, index: int, code: CodeBlock, by_agent: bool, run_of: RunOf) -> dict:
    run = run_of(code_id(block, index))
    return {"id": code_id(block, index), "code": code.code, "language": code.language,
            "runs": by_agent and code.is_python,
            "running": bool(run and run.running), "failed": bool(run and run.failed),
            "ran": bool(run and not run.running), "output": [_shown_output(part) for part in run.output] if run else []}


def _named(block: TextBlock, message: ChatMessage) -> List[Place]:
    """What the page tells about when the mouse is on it; without an address, it isn't a link."""
    if message.role == "user":
        return [Place(mark, "", meaning) for mark, meaning in message.references]
    return places(block.text, is_product) if message.done and message.role == "assistant" else []


def _text_part(block: TextBlock, message: ChatMessage, run_of: RunOf) -> dict:
    codes = code_blocks(block.text) if message.done else ()
    return {"type": "text", "markdown": block.text, "places": [place._asdict() for place in _named(block, message)],
            "codes": [_code_part(block, i, code, message.role == "assistant", run_of) for i, code in enumerate(codes)]}


def _other_part(block: ContentBlock, message: ChatMessage, run_of: RunOf) -> dict:
    if isinstance(block, TextBlock):
        return _text_part(block, message, run_of)
    return _plan_part(block) if isinstance(block, PlanBlock) else _image_part(block)


def _is_empty(block: ContentBlock) -> bool:
    if isinstance(block, PlanBlock):
        return not block.entries
    return isinstance(block, (TextBlock, ThinkingBlock)) and not block.text


def _message_parts(message: ChatMessage, opened: Dict[str, bool], run_of: RunOf) -> List[dict]:
    parts: List[dict] = []
    for is_work, run in groupby((b for b in message.blocks if not _is_empty(b)), _is_work):
        parts += _work_parts(list(run), message, opened) if is_work else [
            _other_part(block, message, run_of) for block in run]
    return parts


def last_change(messages: List[ChatMessage]) -> Optional[ChatMessage]:
    """The one answer whose changes can be undone: the changes before it lie under its own."""
    if not messages or not messages[-1].done:
        return None
    return next((m for m in reversed(messages) if m.changes is not None and m.changes.summary()), None)


def _changes_part(message: ChatMessage, last: Optional[ChatMessage]) -> Optional[dict]:
    if message.undone:
        return {"text": message.undone, "undo": "done", "except": message.not_undone}
    summary = message.changes.summary() if message.done and message.changes is not None else ""
    return {"text": summary, "undo": "possible" if message is last else "", "except": ""} if summary else None


def transcript_model(messages: List[ChatMessage], *, opened: Dict[str, bool],
                     role_labels: Dict[str, str], run_of: RunOf = lambda _id: None) -> List[dict]:
    """``opened``: what the user opened (True) or closed (False), by id. ``run_of``: the run of a code block, by id."""
    last = last_change(messages)
    return [
        {
            "role": message.role,
            "label": role_labels.get(message.role, message.role),
            "done": message.done,
            "note": message.note,
            "retry": message.retry and message is messages[-1],
            "changes": _changes_part(message, last),
            "parts": _message_parts(message, opened, run_of),
        }
        for message in messages
    ]


def find_code(messages: List[ChatMessage], wanted: str) -> Optional[CodeBlock]:
    """The block of code a button of the page is about."""
    return next((code for message in messages for block in message.blocks if isinstance(block, TextBlock)
                 for i, code in enumerate(code_blocks(block.text)) if code_id(block, i) == wanted), None)


def message_text(message: ChatMessage) -> str:
    """What it says, as markdown: no steps, no thinking."""
    return "\n\n".join(block.text.strip() for block in message.blocks if isinstance(block, TextBlock) and block.text)
