"""The box at the bottom of the chat: the message being written, and who gets it, with which rights."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtGui import QPalette
from PySide6.QtWidgets import QFileDialog, QFrame, QHBoxLayout, QMenu, QToolButton, QVBoxLayout

from SciQLop.core.ui.tooltips import rich_tooltip

from ..settings import AgentWriteMode
from .agent_menu import AgentMenu
from .buttons import ShrinkingButton, tool_button
from .choices import Choices
from .image_strip import ImageStrip
from .info_bar import UsageBadge
from .input_box import ChatInput
from .popup_placement import place_popup

MODES = (("Read-only", AgentWriteMode.NONE), ("Asks first", AgentWriteMode.CONFIRM),
         ("Auto-approve", AgentWriteMode.YOLO))
_WHAT_MODES_DO = {
    AgentWriteMode.NONE: "Every change the agent asks for is refused.",
    AgentWriteMode.CONFIRM: "You are asked before each change.",
    AgentWriteMode.YOLO: "Every change is made without asking you.",
}
_NOT_ASKED = ("SciQLop decides on what the agent asks for. An agent set up elsewhere not to ask, in its own "
              "configuration, still acts alone with its own tools.")


class Composer(QFrame):
    send_requested = Signal()
    stop_requested = Signal()

    def __init__(self, tempdir: Path, agents: Choices, models: Choices, efforts: Choices, modes: Choices, parent=None):
        super().__init__(parent)
        self.setObjectName("agentComposer")
        self._agents, self._models, self._efforts, self._modes = agents, models, efforts, modes
        self.input = ChatInput(tempdir, self)
        self.images = ImageStrip(self)
        self.usage = UsageBadge(self)
        self.agent_menu = AgentMenu(agents, models, efforts, self)
        self._make_buttons()
        column = QVBoxLayout(self)
        column.setSpacing(0)
        column.addWidget(self.images)
        column.addWidget(self.input)
        column.addLayout(self._make_bar())
        self.input.images_changed.connect(self.images.set_images)
        self.images.removed.connect(self.input.remove_image)
        self.input.send_requested.connect(self.send_requested)
        for choices in (agents, models, efforts):
            choices.listed.connect(self._name_agent)
        modes.listed.connect(self._name_mode)
        self._name_agent()
        self._name_mode()

    def _make_buttons(self) -> None:
        self.attach_button = tool_button("add", "Add to the message", rich_tooltip(
            "Add to the message", "An image, a product, a catalogue, a file, or what is on screen."))
        self.attach_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.attach_button.setMenu(self._make_attach_menu())
        self.agent_button = ShrinkingButton(rich_tooltip(
            "Agent and model", "Who answers, with which model and how much effort."), self)
        self.agent_button.clicked.connect(lambda _checked=False: place_popup(self.agent_menu, self.agent_button))
        self.mode_button = ShrinkingButton("", self, can_shrink=False)
        self.mode_button.setObjectName("agentModeButton")
        self.mode_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.mode_button.setMenu(QMenu(self))
        self.send_button = tool_button("arrow_upward", "Send", rich_tooltip("Send", shortcut="Return"),
                                       self.send_requested.emit, QPalette.ColorRole.HighlightedText)
        self.stop_button = tool_button("stop", "Stop", rich_tooltip("Stop the answer"),
                                       self.stop_requested.emit, QPalette.ColorRole.HighlightedText)
        self.send_button.setObjectName("agentSendButton")
        self.stop_button.setObjectName("agentSendButton")
        self.stop_button.hide()

    def _make_bar(self) -> QHBoxLayout:
        bar = QHBoxLayout()
        bar.setSpacing(0)
        for widget in (self.attach_button, self.agent_button, self.mode_button):
            bar.addWidget(widget)
        bar.addStretch(1)
        for widget in (self.usage, self.stop_button, self.send_button):
            bar.addWidget(widget)
        return bar

    def _make_attach_menu(self) -> QMenu:
        menu = QMenu(self)
        menu.addAction("Image…", self._pick_images)
        menu.addAction("Product, catalogue or file\t@", lambda: self.input.type_trigger("@"))
        menu.addAction("What is on screen\t#", lambda: self.input.type_trigger("#"))
        menu.addAction("Command of the agent\t/", lambda: self.input.type_trigger("/"))
        return menu

    def _pick_images(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(
            self, "Add images", "", "Images (*.png *.jpg *.jpeg *.bmp *.gif *.webp)")
        for path in paths:
            self.input.attach_file(path)

    def _name_agent(self) -> None:
        effort = self._efforts.label if self._efforts.value is not None else ""
        named = [part for part in (self._agents.label, self._models.label, effort) if part]
        self.agent_button.set_full_text(f"{' · '.join(named)} ▾" if named else "No agent")
        self.agent_button.setEnabled(bool(self._agents.entries))

    def _name_mode(self) -> None:
        mode = self._modes.value
        self.mode_button.set_full_text(f"{self._modes.label} ▾")
        self.mode_button.setToolTip(rich_tooltip(self._modes.label, f"{_WHAT_MODES_DO[mode]} {_NOT_ASKED}"))
        self.mode_button.setProperty("warning", mode == AgentWriteMode.YOLO)
        self.mode_button.style().unpolish(self.mode_button)
        self.mode_button.style().polish(self.mode_button)
        self._fill_mode_menu(self.mode_button.menu())

    def _fill_mode_menu(self, menu: QMenu) -> None:
        menu.clear()
        for label, mode in self._modes.entries:
            action = menu.addAction(f"{label}: {_WHAT_MODES_DO[mode][0].lower()}{_WHAT_MODES_DO[mode][1:-1]}")
            action.setCheckable(True)
            action.setChecked(mode == self._modes.value)
            action.triggered.connect(lambda _checked=False, m=mode: self._modes.select(m))

    def set_usable(self, usable: bool) -> None:
        """Without an agent there is nobody to write to; another one can still be chosen."""
        for widget in (self.input, self.attach_button, self.mode_button, self.send_button):
            widget.setEnabled(usable)

    def show_answering(self, answering: bool) -> None:
        """Both buttons with a text typed during an answer: it can be sent, and the answer still stopped."""
        self.stop_button.setVisible(answering)
        self.send_button.setVisible(not answering or bool(self.input.payload()))
