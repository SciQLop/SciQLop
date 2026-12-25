def test_append_block_merges_result_into_matching_call(qtbot):
    from SciQLop.components.agents.chat.messages import append_block
    from SciQLop.components.agents.chat import ChatMessage, ToolActivityBlock

    msg = ChatMessage(role="assistant")
    append_block(msg, ToolActivityBlock(tool_name="exec_python", tool_use_id="t1"))
    append_block(msg, ToolActivityBlock(tool_use_id="t1", result="1840 rows"))
    assert len(msg.blocks) == 1                         # result merged, not appended
    assert msg.blocks[0].result == "1840 rows"


def test_settings_of_an_older_sciqlop_still_load():
    from SciQLop.components.agents.settings import AgentChatSettings
    assert AgentChatSettings(tool_verbosity=3).write_mode
