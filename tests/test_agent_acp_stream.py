"""`AcpStreamTranslator` converts ACP session updates into the StreamBlocks
the chat consumer expects: text/thought chunks forwarded as incomplete
blocks, closed on interruption or turn end; tool calls and progress mapped
to ToolActivityBlocks correlated by tool_call_id.
"""
import pytest

pytestmark = pytest.mark.skipif(
    pytest.importorskip("acp") is None, reason="agent-client-protocol not installed"
)

from SciQLop.components.agents.acp.stream import AcpStreamTranslator
from SciQLop.components.agents.chat import (
    ImageBlock,
    TextBlock,
    ThinkingBlock,
    ToolActivityBlock,
)


def _text(text):
    from acp.schema import TextContentBlock
    return TextContentBlock(type="text", text=text)


def _text_chunk(text):
    from acp.schema import AgentMessageChunk
    return AgentMessageChunk(session_update="agent_message_chunk", content=_text(text))


def _thought_chunk(text):
    from acp.schema import AgentThoughtChunk
    return AgentThoughtChunk(session_update="agent_thought_chunk", content=_text(text))


def _tool_content(block):
    from acp.schema import ContentToolCallContent
    return ContentToolCallContent(type="content", content=block)


def _feed(stream, update):
    return [b for b in stream.feed(update) if b is not None]


def test_text_chunks_forward_and_close_on_flush(tmp_path):
    stream = AcpStreamTranslator(tmp_path)
    out = _feed(stream, _text_chunk("Hello"))
    out += _feed(stream, _text_chunk(" world"))
    out += [b for b in stream.flush() if b is not None]
    assert out == [
        TextBlock(text="Hello", complete=False),
        TextBlock(text=" world", complete=False),
        TextBlock(text="", complete=True),
    ]


def test_thought_and_text_interleave_close_each_other(tmp_path):
    stream = AcpStreamTranslator(tmp_path)
    out = _feed(stream, _thought_chunk("hmm"))
    out += _feed(stream, _text_chunk("answer"))
    out += [b for b in stream.flush() if b is not None]
    assert out == [
        ThinkingBlock(text="hmm", complete=False),
        ThinkingBlock(text="", complete=True),
        TextBlock(text="answer", complete=False),
        TextBlock(text="", complete=True),
    ]


def _activity(block):
    """ToolActivityBlock carries a random uuid id — compare the stable fields."""
    assert isinstance(block, ToolActivityBlock)
    return (block.tool_name, block.tool_input, block.result, block.tool_use_id)


def test_tool_call_start_closes_text_and_emits_activity(tmp_path):
    from acp.schema import ToolCallStart
    stream = AcpStreamTranslator(tmp_path)
    out = _feed(stream, _text_chunk("Working"))
    out += _feed(stream, ToolCallStart(
        session_update="tool_call", tool_call_id="tc1",
        title="sciqlop_screenshot_panel", raw_input={"name": "P1"},
    ))
    assert out[:2] == [
        TextBlock(text="Working", complete=False),
        TextBlock(text="", complete=True),
    ]
    assert _activity(out[2]) == (
        "sciqlop_screenshot_panel", {"name": "P1"}, None, "tc1")


def test_tool_progress_emits_result_only_block(tmp_path):
    from acp.schema import ToolCallProgress
    stream = AcpStreamTranslator(tmp_path)
    out = _feed(stream, ToolCallProgress(
        session_update="tool_call_update", tool_call_id="tc1",
        status="completed", raw_output="panel PNG captured",
    ))
    assert len(out) == 1
    assert _activity(out[0]) == ("", {}, "panel PNG captured", "tc1")


def test_tool_progress_with_image_writes_image_block(tmp_path):
    from acp.schema import ImageContentBlock, ToolCallProgress
    stream = AcpStreamTranslator(tmp_path)
    out = _feed(stream, ToolCallProgress(
        session_update="tool_call_update", tool_call_id="tc1",
        content=[_tool_content(_text("screenshot")),
                 _tool_content(ImageContentBlock(type="image", data="QUJD", mime_type="image/png"))],
    ))
    images = [b for b in out if isinstance(b, ImageBlock)]
    assert images
    for b in images:
        assert (tmp_path / b.path.split("/")[-1]).exists()
    activities = [b for b in out if isinstance(b, ToolActivityBlock)]
    assert activities and _activity(activities[0]) == ("", {}, "screenshot", "tc1")


def test_untracked_updates_emit_nothing(tmp_path):
    from acp.schema import CurrentModeUpdate
    stream = AcpStreamTranslator(tmp_path)
    assert _feed(stream, CurrentModeUpdate(session_update="current_mode_update",
                                           current_mode_id="yolo")) == []


def test_end_to_end_against_consumer_contract(tmp_path):
    """The translator's deltas, added to a message as the chat does, make up the text with no duplication."""
    from SciQLop.components.agents.chat import ChatMessage
    from SciQLop.components.agents.chat.messages import append_block
    stream, message = AcpStreamTranslator(tmp_path), ChatMessage("assistant")
    for block in [b for delta in ("Hello", " world", ", plotting now.") for b in _feed(stream, _text_chunk(delta))]:
        append_block(message, block)
    assert [b.text for b in message.blocks] == ["Hello world, plotting now."]


def test_a_chunk_without_text_is_skipped():
    from pathlib import Path
    from acp.schema import AgentMessageChunk, ImageContentBlock
    from SciQLop.components.agents.acp.stream import AcpStreamTranslator
    chunk = AgentMessageChunk(session_update="agent_message_chunk",
                              content=ImageContentBlock(type="image", data="", mime_type="image/png"))
    blocks = AcpStreamTranslator(Path(".")).feed(chunk)
    assert not any(getattr(b, "text", "") for b in blocks if b is not None)


_PNG = "cGl4ZWxz"  # b"pixels"


def _tool_ended(call_id, *pictures, content=None):
    """What Vibe sends: text only as content, and the pictures in the raw result, with their data removed."""
    from acp.schema import ToolCallProgress
    return ToolCallProgress(session_update="tool_call_update", tool_call_id=call_id, status="completed", content=content,
                            raw_output={"content": [{"type": "text", "text": "ok"}, *(
                                {"type": "image", "data": data, "mimeType": "image/png"} for data in pictures)]})


def _pictures(blocks):
    return [open(b.path, "rb").read() for b in blocks if isinstance(b, ImageBlock)]


def _tools_that_draw(*pictures):
    import asyncio
    from SciQLop.components.agents.acp.tool_server import SciqlopToolServer
    left = list(pictures)
    server = SciqlopToolServer(
        [{"name": "shot", "handler": lambda _: {"content": [
            {"type": "text", "text": "ok"}, {"type": "image", "data": left.pop(0), "mimeType": "image/png"}]}}],
        set(), lambda: "yolo", None)
    for _ in pictures:
        asyncio.run(server._dispatch("shot", {}))
    return server


def test_a_picture_the_agent_emptied_comes_from_the_tool_that_made_it(tmp_path):
    """Vibe removes the data of pictures from what it tells: the chat never showed one."""
    server = _tools_that_draw(_PNG, "c2Vjb25k")
    stream = AcpStreamTranslator(tmp_path, server.take_picture)
    assert _pictures(_feed(stream, _tool_ended("t1", ""))) == [b"pixels"]
    assert _pictures(_feed(stream, _tool_ended("t1", ""))) == [], "told twice, shown once"
    assert _pictures(_feed(stream, _tool_ended("t2", ""))) == [b"second"]
    assert _pictures(_feed(stream, _tool_ended("t3", ""))) == [], "nothing left to show"


def test_a_picture_in_the_raw_result_is_shown(tmp_path):
    assert _pictures(_feed(AcpStreamTranslator(tmp_path), _tool_ended("t1", _PNG))) == [b"pixels"]


def test_a_picture_sent_both_ways_is_shown_once(tmp_path):
    from acp.schema import ImageContentBlock
    sent = [_tool_content(ImageContentBlock(type="image", data=_PNG, mime_type="image/png"))]
    server = _tools_that_draw(_PNG)
    stream = AcpStreamTranslator(tmp_path, server.take_picture)
    assert _pictures(_feed(stream, _tool_ended("t1", "", content=sent))) == [b"pixels"]


def test_a_picture_in_the_agent_s_own_message_is_shown(tmp_path):
    from acp.schema import AgentMessageChunk, ImageContentBlock
    stream = AcpStreamTranslator(tmp_path)
    _feed(stream, _text_chunk("Look:"))
    out = _feed(stream, AgentMessageChunk(session_update="agent_message_chunk", content=ImageContentBlock(
        type="image", data=_PNG, mime_type="image/png")))
    assert out[0] == TextBlock(text="", complete=True) and _pictures(out) == [b"pixels"]
