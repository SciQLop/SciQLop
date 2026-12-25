"""Clicks in the Store page, in a real QWebEngineView, while changes are waiting. Driven by test_store_page_browser.py."""
import json
import os
import signal
import sys
import time

from PySide6.QtCore import QCoreApplication, Qt

QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)

from SciQLop.core.sciqlop_application import sciqlop_app  # noqa: E402

app = sciqlop_app()

from SciQLop.components.appstore import web_appstore_page  # noqa: E402
from SciQLop.components.appstore.backend import AppStoreBackend  # noqa: E402

NAMES = ("A", "B", "C")


class _SlowBackend(AppStoreBackend):
    """Notes what is asked; the test says when each change starts and ends."""

    def __init__(self, parent=None):
        super().__init__(parent, packages=[
            {"name": n, "type": "plugin", "versions": [{"version": "2.0", "pip": f"{n}==2.0", "sciqlop": ">=0"}]}
            for n in NAMES])
        self.asked = []

    def fetch_packages(self):
        self.packages_ready.emit(json.dumps(self._packages))

    def get_installed_versions(self):
        return json.dumps(dict.fromkeys(NAMES, "1.0"))

    def install_package(self, name):
        self.asked.append(name)

    def end(self, name, **result):
        self.install_finished.emit(json.dumps({"name": name, "version": "2.0", **result}))


def pump(seconds=0.3):
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


def main():
    web_appstore_page.AppStoreBackend = _SlowBackend
    page = web_appstore_page.AppStorePage()
    page.resize(900, 700)
    page.show()
    pump(3)
    report = {}

    def js(code):
        out = []
        page._view.page().runJavaScript(code, 0, out.append)
        while not out:
            pump(0.02)
        return out[0]

    def see(name):
        js(f"showPackageDetailsByName('{name}')")
        return js("""[...document.querySelectorAll('.detail-actions button, #install-error, #restart-notice span')]
                     .map(e => e.textContent).join(' | ')""")

    def update(name):
        see(name)
        js("document.getElementById('install-btn').click()")
        pump()

    update("A")
    page.backend.change_started.emit("A")
    update("B")
    report["asked"] = page.backend.asked
    report["during"] = {name: see(name) for name in NAMES}
    page.backend.end("A", ok=False, error="no network")
    pump()
    report["B after A failed"] = see("B")
    report["A after A failed"] = see("A")
    page.backend.change_started.emit("B")
    page.backend.end("B", ok=True, loaded=True, restart_required=True)
    pump()
    report["A after B"] = see("A")
    report["B after B"] = see("B")
    print(json.dumps(report), flush=True)
    os.kill(os.getpid(), signal.SIGKILL)


sys.exit(main())
