"""The ACP layer imports with every supported agent-client-protocol release,
and turns a chat prompt (text + attached images) into ACP content blocks.

agent-client-protocol 1.0 removed `acp.helpers`, which the layer used to build
those blocks: the opencode dock then failed at plugin load.
"""
import pytest

pytestmark = pytest.mark.skipif(
    pytest.importorskip("acp") is None, reason="agent-client-protocol not installed"
)

from SciQLop.components.agents.acp.backend import acp_available, prompt_blocks


def test_acp_layer_imports():
    assert acp_available() == (True, None)


def test_prompt_with_an_image_becomes_text_and_image_blocks(tmp_path):
    from acp.schema import ImageContentBlock, TextContentBlock
    image = tmp_path / "shot.jpg"
    image.write_bytes(b"ABC")
    blocks = prompt_blocks("look", [str(image), str(tmp_path / "gone.png")])
    assert blocks == [
        TextContentBlock(type="text", text="look"),
        ImageContentBlock(type="image", data="QUJD", mime_type="image/jpeg"),
    ]
