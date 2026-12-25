"""Live-streamed agent messages must render the same markdown as session replay.

Backends that emit complete per-message texts (e.g. Claude: one AssistantMessage
per API round) had every text glued onto the previous one with no separator
("…done.## Results"), corrupting markdown during live streaming — while session
replay (one TextBlock per stored block, each rendered as its own markdown
document) was fine. Stream blocks now carry a ``complete`` flag: complete
blocks stay separate, delta blocks keep merging. ThinkingBlock surfaces the
model's thinking in the transcript instead of dropping it.
"""
import pytest

from .fixtures import qapp_cls, sciqlop_resources  # noqa: F401 — fixtures


@pytest.fixture
def append_block(qapp):
    from SciQLop.components.agents.chat_dock import AgentChatDock

    return AgentChatDock._append_block


@pytest.fixture
def assistant_message():
    from SciQLop.components.agents.chat import ChatMessage

    return ChatMessage(role="assistant", blocks=[])


def test_complete_text_blocks_stay_separate(append_block, assistant_message):
    from SciQLop.components.agents.chat import TextBlock

    append_block(assistant_message, TextBlock(text="Done.", complete=True))
    append_block(assistant_message, TextBlock(text="## Results", complete=True))
    assert [b.text for b in assistant_message.blocks] == ["Done.", "## Results"]


def test_delta_text_blocks_merge(append_block, assistant_message):
    from SciQLop.components.agents.chat import TextBlock

    append_block(assistant_message, TextBlock(text="Hel"))
    append_block(assistant_message, TextBlock(text="lo"))
    assert [b.text for b in assistant_message.blocks] == ["Hello"]


def test_delta_after_complete_block_starts_a_new_block(append_block, assistant_message):
    from SciQLop.components.agents.chat import TextBlock

    append_block(assistant_message, TextBlock(text="first", complete=True))
    append_block(assistant_message, TextBlock(text="second"))
    assert [b.text for b in assistant_message.blocks] == ["first", "second"]


def test_thinking_blocks_merge_but_never_mix_with_text(append_block, assistant_message):
    from SciQLop.components.agents.chat import TextBlock, ThinkingBlock

    append_block(assistant_message, ThinkingBlock(text="hmm "))
    append_block(assistant_message, ThinkingBlock(text="ok", complete=True))
    append_block(assistant_message, TextBlock(text="Answer", complete=True))
    thinking, text = assistant_message.blocks
    assert isinstance(thinking, ThinkingBlock) and thinking.text == "hmm ok"
    assert isinstance(text, TextBlock) and text.text == "Answer"
