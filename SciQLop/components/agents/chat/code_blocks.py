"""The code of an answer, and what a run of it printed or drew."""
from __future__ import annotations

import re
from functools import lru_cache
from typing import Any, Dict, List, NamedTuple, Tuple

from jupyqt.cells import CellResult
from markdown_it import MarkdownIt

from SciQLop.components.agents.cell_outputs import error_text, without_colours

_PYTHON = {"python", "py", "python3", "ipython", "ipython3"}
_BASE64_RE = re.compile(r"[A-Za-z0-9+/=\s]+")
_parser = MarkdownIt("commonmark")


class CodeBlock(NamedTuple):
    language: str
    code: str

    @property
    def is_python(self) -> bool:
        return self.language in _PYTHON


@lru_cache(maxsize=512)
def code_blocks(markdown: str) -> Tuple[CodeBlock, ...]:
    """The fenced ones, in the order the page finds them: its parser is the original of this one."""
    if "```" not in markdown and "~~~" not in markdown:
        return ()
    return tuple(CodeBlock((token.info.split() or [""])[0].lower(), token.content)
                 for token in _parser.parse(markdown) if token.type == "fence")


def _text(text: str) -> List[dict]:
    text = without_colours(text).strip("\n")
    return [{"type": "text", "text": text}] if text.strip() else []


def _display(data: Dict[str, Any]) -> List[dict]:
    png = data.get("image/png", "")
    if isinstance(png, str) and _BASE64_RE.fullmatch(png):
        return [{"type": "image", "data_url": "data:image/png;base64," + "".join(png.split())}]
    return _text(str(data.get("text/plain", "")))


def _shown(output: Dict[str, Any]) -> List[dict]:
    kind = output["output_type"]
    if kind == "stream":
        return _text(output["text"])
    if kind == "error":
        return _text(error_text(output))
    return _display(output["data"]) if kind == "display_data" else _text(output["data"].get("text/plain", ""))


def shown_output(result: CellResult, stopped: bool = False) -> List[dict]:
    """*stopped*: by the user, who knows why it ended."""
    outputs = [o for o in result.outputs if not (stopped and o["output_type"] == "error")]
    return [part for output in outputs for part in _shown(output)] + (_text("Stopped.") if stopped else [])
