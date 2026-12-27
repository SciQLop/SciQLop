"""The desktop's notices over a real message bus, with a service that only stands for the desktop's."""
import shutil
import subprocess
import sys
import threading

import pytest

pytestmark = pytest.mark.skipif(not (sys.platform.startswith("linux") and shutil.which("dbus-daemon")),
                                reason="needs dbus-daemon")

_SERVICE = "org.freedesktop.Notifications"


@pytest.fixture
def bus(monkeypatch):
    daemon = subprocess.Popen(["dbus-daemon", "--session", "--nofork", "--print-address"], stdout=subprocess.PIPE,
                              text=True)
    monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", daemon.stdout.readline().strip())
    yield
    daemon.terminate()
    daemon.wait(5)


@pytest.fixture
def desktop(bus):
    """Shows nothing; remembers what it was asked and clicks on it."""
    from jeepney import DBusAddress, HeaderFields, new_method_return, new_signal
    from jeepney.bus_messages import message_bus
    from jeepney.io.blocking import open_dbus_connection
    conn = open_dbus_connection("SESSION")
    conn.send_and_get_reply(message_bus.RequestName(_SERVICE))
    here = DBusAddress("/org/freedesktop/Notifications", bus_name=_SERVICE, interface=_SERVICE)
    asked = []

    def serve():
        while len(asked) < 1:
            message = conn.receive(timeout=20)
            name = message.header.fields.get(HeaderFields.member)
            if name == "GetCapabilities":
                conn.send(new_method_return(message, "as", (["body", "body-markup", "actions"],)))
            elif name == "Notify":
                asked.append((message.header.fields[HeaderFields.signature], message.body))
                conn.send(new_method_return(message, "u", (7,)))
                conn.send(new_signal(here, "ActionInvoked", "us", (6, "default")))  # another application's
                conn.send(new_signal(here, "ActivationToken", "us", (7, "a-token")))
                conn.send(new_signal(here, "ActionInvoked", "us", (7, "default")))

    server = threading.Thread(target=serve, daemon=True)
    server.start()
    yield asked
    server.join(5)
    conn.close()


def test_the_desktop_is_told_and_its_click_comes_back(desktop):
    from SciQLop.components.agents.chat.desktop_notice import _notify_over_dbus
    opened = []
    _notify_over_dbus("Claude has answered", "Is <B> north?", opened.append)
    [(signature, body)] = desktop
    assert signature == "susssasa{sv}i"
    assert body[3:6] == ("Claude has answered", "Is &lt;B&gt; north?", ["default", "Show"])
    assert opened == ["a-token"]
