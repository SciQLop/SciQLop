"""What is kept of a conversation while another one is on screen. No widget here."""
from SciQLop.components.agents.chat.conversation import Conversations, Message


def test_a_message_without_text_nor_image_is_nothing():
    assert not Message()
    assert Message("text")
    assert Message(images=("a.png",))


def test_each_conversation_is_found_again():
    conversations = Conversations()
    a = conversations.of("Claude", "a")
    assert conversations.of("Claude", "a") is a
    assert conversations.of("Claude", "b") is not a
    assert conversations.of("Vibe", "a") is not a


def test_a_new_conversation_is_kept_until_its_first_message():
    conversations = Conversations()
    new = conversations.of("Claude", None)
    assert conversations.of("Claude", None) is new
    conversations.started("Claude", new)
    assert conversations.of("Claude", None) is not new


def test_a_started_conversation_is_found_under_the_id_it_got():
    conversations = Conversations()
    new = conversations.of("Claude", None)
    conversations.started("Claude", new)
    conversations.identify("Claude", "a", new)
    assert conversations.of("Claude", "a") is new


def test_a_forgotten_conversation_starts_again_empty():
    conversations = Conversations()
    a = conversations.of("Claude", "a")
    conversations.forget("Claude", "a")
    conversations.forget("Claude", "never seen")
    assert conversations.of("Claude", "a") is not a


def test_unsent_text_is_the_queues_then_the_draft():
    conversations = Conversations()
    a = conversations.of("Claude", "a")
    a.queue += [Message("first"), Message("second", ("x.png",))]
    a.draft = Message("third")
    conversations.of("Vibe", None).draft = Message(images=("only.png",))
    assert conversations.unsent() == ["first", "second", "third"]


def test_recalling_a_prompt_in_one_conversation_leaves_the_draft_of_the_next(qtbot, tmp_path):
    from SciQLop.components.agents.chat.view import ChatInput

    box = ChatInput(tmp_path)
    qtbot.addWidget(box)
    box.remember(["older"])
    box.setPlainText("typed in A")
    box._navigate_history(1)
    assert box.toPlainText() == "older"
    box.set_payload(Message("draft of B"))
    box._navigate_history(-1)
    assert box.toPlainText() == "draft of B"
