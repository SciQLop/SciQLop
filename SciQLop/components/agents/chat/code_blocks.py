"""The code of an answer, and what a run of it printed or drew."""
from __future__ import annotations

import re
from functools import lru_cache
from typing import Any, Dict, List, NamedTuple, Tuple

from markdown_it import MarkdownIt

_PYTHON = {"python", "py", "python3", "ipython", "ipython3"}
_ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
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
    text = _ANSI_RE.sub("", text).strip("\n")
    return [{"type": "text", "text": text}] if text.strip() else []


def _display(data: Dict[str, Any]) -> List[dict]:
    png = data.get("image/png", "")
    if isinstance(png, str) and _BASE64_RE.fullmatch(png):
        return [{"type": "image", "data_url": "data:image/png;base64," + "".join(png.split())}]
    return _text(str(data.get("text/plain", "")))


_BEFORE_A_TRACEBACK_RE = re.compile(r"^-{70,}$\n?", re.MULTILINE)


def _untold_error(captured: Dict[str, Any], printed: str) -> str:
    """IPython prints most errors itself, with where they come from."""
    error = "" if captured["success"] else (captured.get("error") or "").strip().rstrip(":")
    return "" if error.partition(":")[0] in printed else error


def shown_output(captured: Dict[str, Any], stopped: bool = False) -> List[dict]:
    """From what ``KernelManager.run_cell_capture`` gives. *stopped*: by the user, who knows why it ended."""
    printed = _ANSI_RE.sub("", captured["stdout"] + captured["stderr"])
    if stopped:
        return [*_text(_BEFORE_A_TRACEBACK_RE.split(printed)[0]), *_text("Stopped.")]
    printed = _BEFORE_A_TRACEBACK_RE.sub("", printed)
    drawn = [part for display in captured["displays"] for part in _display(display["data"])]
    return [*_text(printed), *drawn, *_text(captured["result"] or ""), *_text(_untold_error(captured, printed))]
