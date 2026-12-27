"""The line above the conversation: its list, its name, a new one, and the rest in a menu."""
from __future__ import annotations

from typing import List

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QHBoxLayout, QMenu, QToolButton, QWidget

from SciQLop.core.ui.tooltips import rich_tooltip

from .buttons import ShrinkingButton, tool_button

NEW_CONVERSATION = "New conversation"


class ConversationHeader(QWidget):
    list_requested = Signal()
    rename_requested = Signal()
    new_requested = Signal(str)  # with this agent
    export_requested = Signal()
    settings_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("agentHeader")
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        self.list_button = tool_button("menu", "Conversations", rich_tooltip(
            "Conversations", "Shows or hides the list of your conversations, with every agent."), self.list_requested.emit)
        self._title_button = ShrinkingButton(rich_tooltip("Conversation", "Click to rename it."), self)
        self._title_button.clicked.connect(lambda _checked=False: self.rename_requested.emit())
        self.new_button = tool_button("add", NEW_CONVERSATION, rich_tooltip(
            NEW_CONVERSATION, "Opens in a tab of its own. This one stays, and goes on if the agent is answering."),
            self._ask_for_the_only_agent)
        self.new_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self._agents: List[str] = []
        self._agents_menu = QMenu(self)
        self.menu_button = tool_button("more_horiz", "More", "Rename, export, settings")
        self.menu_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.menu_button.setMenu(self._make_menu())
        row.addWidget(self.list_button)
        row.addWidget(self._title_button)
        row.addStretch(1)
        row.addWidget(self.new_button)
        row.addWidget(self.menu_button)
        self.set_title("", can_rename=False)

    def _make_menu(self) -> QMenu:
        menu = QMenu(self)
        self._rename_action = menu.addAction("Rename…", self.rename_requested.emit)
        menu.addAction("Export as Markdown…", self.export_requested.emit)
        menu.addSeparator()
        menu.addAction("Chat settings…", self.settings_requested.emit)
        return menu

    def set_agents(self, agents: List[str]) -> None:
        """With several of them, a new conversation asks which one."""
        self._agents = list(agents)
        self._agents_menu.clear()
        for agent in agents:
            self._agents_menu.addAction(agent.replace("&", "&&"), lambda agent=agent: self.new_requested.emit(agent))
        self.new_button.setMenu(self._agents_menu if len(agents) > 1 else None)

    def _ask_for_the_only_agent(self) -> None:
        for agent in self._agents[:1]:
            self.new_requested.emit(agent)

    @property
    def title(self) -> str:
        return self._title_button.full_text

    def set_title(self, title: str, can_rename: bool) -> None:
        self._title_button.set_full_text(title or NEW_CONVERSATION)
        self._title_button.setEnabled(can_rename)
        self._rename_action.setEnabled(can_rename)
