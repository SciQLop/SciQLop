"""Notices from the desktop, for when SciQLop is not the application in use."""
from __future__ import annotations

import html
import os
import sys
import threading
from typing import Callable, Dict, List

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import QApplication, QSystemTrayIcon

from ...sciqlop_logging import getLogger

log = getLogger(__name__)

_BUS_NAME = "org.freedesktop.Notifications"
_OBJECT = "/org/freedesktop/Notifications"
_CLICK_WAIT_S = 600


def _body(text: str, capabilities: List[str]) -> str:
    return html.escape(text) if "body-markup" in capabilities else text


def _notify_over_dbus(title: str, text: str, opened: Callable[[str], None]) -> None:
    """https://specifications.freedesktop.org/notification-spec — blocks until the notice is clicked or gone.

    Not QSystemTrayIcon: it needs a tray, which GNOME has none of. Not QtDBus: Python integers go out signed, and
    the service refuses them."""
    from jeepney import DBusAddress, MatchRule, message_bus, new_method_call
    from jeepney.io.blocking import open_dbus_connection
    service = DBusAddress(_OBJECT, bus_name=_BUS_NAME, interface=_BUS_NAME)
    signals = MatchRule(type="signal", interface=_BUS_NAME, path=_OBJECT)
    with open_dbus_connection("SESSION") as bus:
        bus.send_and_get_reply(message_bus.AddMatch(signals))
        with bus.filter(signals, bufsize=32) as heard:
            capabilities = bus.send_and_get_reply(new_method_call(service, "GetCapabilities")).body[0]
            sent = bus.send_and_get_reply(new_method_call(service, "Notify", "susssasa{sv}i", (
                "SciQLop", 0, "sciqlop", title, _body(text, capabilities), ["default", "Show"], {}, -1)))
            notice, token = sent.body[0], ""
            while True:
                signal = bus.recv_until_filtered(heard, timeout=_CLICK_WAIT_S)
                kind, body = signal.header.fields[3], signal.body  # 3: the name of the signal
                if body[0] != notice:
                    continue
                if kind == "ActivationToken":
                    token = body[1]
                elif kind == "ActionInvoked":
                    return opened(token)
                elif kind == "NotificationClosed":
                    return None


class _LinuxNotices(QObject):
    _clicked = Signal(int, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._on_open: Dict[int, Callable[[], None]] = {}
        self._told = 0
        self._clicked.connect(self._opened, Qt.ConnectionType.QueuedConnection)

    def tell(self, title: str, text: str, on_open: Callable[[], None]) -> None:
        self._told += 1
        self._on_open[self._told] = on_open
        threading.Thread(target=self._wait_for_click, args=(self._told, title, text), daemon=True,
                         name="desktop-notice").start()

    def _wait_for_click(self, number: int, title: str, text: str) -> None:
        try:
            _notify_over_dbus(title, text, lambda token: self._clicked.emit(number, token))
        except TimeoutError:
            pass  # left in the notification list, never clicked
        except Exception as error:  # no session bus, no notification service
            log.info("the desktop could not show a notice: %r", error)

    def _opened(self, number: int, token: str) -> None:
        on_open = self._on_open.pop(number, None)
        if token:
            os.environ["XDG_ACTIVATION_TOKEN"] = token  # Wayland lets a window come to the front only with it
        if on_open is not None:
            on_open()


class _TrayNotices(QObject):
    """Windows and macOS. The tray icon is there only as long as its notice."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._on_open = None
        self._tray = QSystemTrayIcon(QApplication.windowIcon(), self)
        self._tray.setToolTip("SciQLop")
        self._tray.messageClicked.connect(self._opened)
        self._tray.activated.connect(self._opened)
        QApplication.instance().applicationStateChanged.connect(self._on_state)

    def tell(self, title: str, text: str, on_open: Callable[[], None]) -> None:
        self._on_open = on_open
        self._tray.show()
        self._tray.showMessage(title, text, QSystemTrayIcon.MessageIcon.NoIcon)

    def _on_state(self, state) -> None:
        if state == Qt.ApplicationState.ApplicationActive:
            QTimer.singleShot(1000, self._tray, self._tray.hide)  # a click on the notice comes just after

    def _opened(self, *_reason) -> None:
        on_open, self._on_open = self._on_open, None
        self._tray.hide()
        if on_open is not None:
            on_open()


def desktop_notices(parent: QObject) -> QObject:
    return (_LinuxNotices if sys.platform.startswith("linux") else _TrayNotices)(parent)
