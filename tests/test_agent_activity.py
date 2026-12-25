def test_append_block_merges_result_into_matching_call(qtbot):
    from SciQLop.components.agents.chat_dock import AgentChatDock
    from SciQLop.components.agents.chat import ChatMessage, ToolActivityBlock

    msg = ChatMessage(role="assistant")
    AgentChatDock._append_block(msg, ToolActivityBlock(tool_name="exec_python",
                                                       tool_use_id="t1"))
    AgentChatDock._append_block(msg, ToolActivityBlock(tool_use_id="t1",
                                                       result="1840 rows"))
    assert len(msg.blocks) == 1                         # result merged, not appended
    assert msg.blocks[0].result == "1840 rows"


def test_set_tool_verbosity_clamps(qtbot):
    from SciQLop.components.agents.chat.web_view import WebTranscriptView
    v = WebTranscriptView()
    qtbot.addWidget(v)
    v.set_tool_verbosity(9)
    assert v._tool_verbosity == 3
    v.set_tool_verbosity(0)
    assert v._tool_verbosity == 1


def test_agent_chat_settings_roundtrip(qtbot):
    from SciQLop.components.agents.settings import AgentChatSettings
    assert AgentChatSettings().tool_verbosity in (1, 2, 3)
    with AgentChatSettings() as s:
        s.tool_verbosity = 3
    assert AgentChatSettings().tool_verbosity == 3
    with AgentChatSettings() as s:   # restore default so we don't pollute
        s.tool_verbosity = 1
