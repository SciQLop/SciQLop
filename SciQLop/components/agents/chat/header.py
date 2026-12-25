"""The line above the conversation: its list, its name, a new one, and the rest in a menu."""
from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QHBoxLayout, QMenu, QToolButton, QWidget

from SciQLop.core.ui.tooltips import rich_tooltip

from .buttons import ShrinkingButton, tool_button

NEW_CONVERSATION = "New conversation"


class ConversationHeader(QWidget):
    list_requested = Signal()
    rename_requested = Signal()
    new_requested = Signal()
    export_requested = Signal()
    settings_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("agentHeader")
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        self.list_button = tool_button("menu", "Conversations", rich_tooltip(
            "Conversations", "Shows or hides the list of your conversations with this agent."), self.list_requested.emit)
        self._title_button = ShrinkingButton(rich_tooltip("Conversation", "Click to rename it."), self)
        self._title_button.clicked.connect(lambda _checked=False: self.rename_requested.emit())
        self.new_button = tool_button("add", NEW_CONVERSATION, rich_tooltip(
            NEW_CONVERSATION, "This one stays in the list, and goes on if the agent is answering."),
            self.new_requested.emit)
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

    @property
    def title(self) -> str:
        return self._title_button.full_text

    def set_title(self, title: str, can_rename: bool) -> None:
        self._title_button.set_full_text(title or NEW_CONVERSATION)
        self._title_button.setEnabled(can_rename)
        self._rename_action.setEnabled(can_rename)
