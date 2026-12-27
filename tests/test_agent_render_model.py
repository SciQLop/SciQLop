"""The conversation's web page draws a JSON model built from the messages and
their blocks. These tests pin down its shape without touching any Qt widget."""
import json

from .fixtures import qapp_cls, sciqlop_resources  # noqa: F401 — fixtures


def _model(messages, opened=None):
    from SciQLop.components.agents.chat.render_model import transcript_model
    return transcript_model(
        messages, opened=opened or {},
        role_labels={"user": "You", "assistant": "Assistant", "error": "Error"})


def test_text_thinking_and_tool_parts_in_order():
    from SciQLop.components.agents.chat import (
        ChatMessage, TextBlock, ThinkingBlock, ToolActivityBlock)

    message = ChatMessage(role="assistant", blocks=[
        ThinkingBlock(text="pondering", complete=True),
        TextBlock(text="Hello **world**", complete=True),
        ToolActivityBlock(tool_name="exec_python", tool_input={"code": "1+1"},
                          result="2", id="g1"),
    ], done=True)

    [entry] = _model([message])
    assert entry["role"] == "assistant"
    assert entry["label"] == "Assistant"
    assert entry["done"] is True
    types = [p["type"] for p in entry["parts"]]
    assert types == ["thinking", "text", "step"]
    assert entry["parts"][1]["markdown"] == "Hello **world**"


def test_empty_text_and_thinking_blocks_are_skipped():
    from SciQLop.components.agents.chat import ChatMessage, TextBlock, ThinkingBlock

    message = ChatMessage(role="assistant", blocks=[
        TextBlock(text="", complete=True),
        ThinkingBlock(text="", complete=True),
        TextBlock(text="real content", complete=True),
    ], done=True)

    [entry] = _model([message])
    assert len(entry["parts"]) == 1
    assert entry["parts"][0]["markdown"] == "real content"


def test_missing_image_path_yields_a_placeholder_text_part(tmp_path):
    from SciQLop.components.agents.chat import ChatMessage, ImageBlock

    message = ChatMessage(
        role="assistant",
        blocks=[ImageBlock(path=str(tmp_path / "does_not_exist.png"))], done=True)

    [entry] = _model([message])
    assert entry["parts"] == [{"type": "text", "markdown": "*[missing image]*"}]


def test_a_real_image_becomes_a_png_data_url(tmp_path):
    from PySide6.QtGui import QImage

    from SciQLop.components.agents.chat import ChatMessage, ImageBlock

    path = tmp_path / "shot.png"
    image = QImage(4, 4, QImage.Format.Format_RGB32)
    image.fill(0xFF0000)
    assert image.save(str(path), "PNG")

    message = ChatMessage(role="assistant", blocks=[ImageBlock(path=str(path))], done=True)
    [entry] = _model([message])
    [part] = entry["parts"]
    assert part["type"] == "image"
    assert part["data_url"].startswith("data:image/png;base64,")


def test_model_output_survives_json_dumps():
    from SciQLop.components.agents.chat import ChatMessage, TextBlock, ToolActivityBlock

    messages = [
        ChatMessage(role="user", blocks=[TextBlock(text="hi", complete=True)], done=True),
        ChatMessage(role="assistant", blocks=[
            ToolActivityBlock(tool_name="a", tool_input={"x": 1}, result="ok", id="g1"),
            TextBlock(text="done", complete=True),
        ], done=True),
    ]
    serialized = json.dumps(_model(messages, opened={"g1": True}))
    restored = json.loads(serialized)
    assert restored[0]["role"] == "user"
    assert restored[1]["parts"][0]["open"] is True


def test_an_image_is_encoded_once_not_on_every_refresh(tmp_path, monkeypatch):
    """The transcript rebuilds its whole model every 80 ms while a reply
    streams; re-decoding and re-encoding every screenshot each time stutters
    the GUI. An image is encoded again only when its file changes."""
    import os
    from PySide6.QtGui import QImage
    from SciQLop.components.agents.chat import ChatMessage, ImageBlock
    from SciQLop.components.agents.chat import render_model

    path = tmp_path / "shot.png"
    image = QImage(4, 4, QImage.Format.Format_RGB32)
    image.fill(0xFF0000)
    assert image.save(str(path), "PNG")
    decoded = []

    class CountingImage(QImage):
        def __init__(self, *args):
            decoded.append(args)
            super().__init__(*args)

    monkeypatch.setattr(render_model, "QImage", CountingImage)
    message = ChatMessage(role="assistant", blocks=[ImageBlock(path=str(path))], done=True)

    first = _model([message])
    assert _model([message]) == first
    assert len(decoded) == 1

    image.fill(0x00FF00)
    assert image.save(str(path), "PNG")
    stat = os.stat(path)
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000_000))
    assert _model([message]) != first
    assert len(decoded) == 2


def test_a_name_in_a_question_says_what_it_stands_for():
    from SciQLop.components.agents.chat import ChatMessage, TextBlock

    file = ("@notes.md", 'the file "/home/me/notes.md", outside the workspace')
    [entry] = _model([ChatMessage(role="user", done=True, references=(file,),
                                  blocks=[TextBlock(text="look at @notes.md", complete=True)])])
    assert entry["parts"][0]["places"] == [{"text": file[0], "href": "", "tip": file[1]}]
