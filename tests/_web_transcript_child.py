"""Runs the web transcript in a real QWebEngineView and prints what it did.

Driven by test_web_transcript_browser.py in a subprocess: the test suite
itself runs without WebEngine (SCIQLOP_NO_WEBENGINE=1)."""
import json
import os
import signal
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

from PySide6.QtCore import QCoreApplication, Qt

QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)

from SciQLop.core.sciqlop_application import sciqlop_app  # noqa: E402

app = sciqlop_app()

from SciQLop.components.agents.chat.messages import ChatMessage, TextBlock, ThinkingBlock, ToolActivityBlock  # noqa: E402
from SciQLop.components.agents.chat.web_view import WebTranscriptView  # noqa: E402

remote_hits = []


class _Recorder(BaseHTTPRequestHandler):
    def do_GET(self):
        remote_hits.append(self.path)
        self.send_response(404)
        self.end_headers()

    def log_message(self, *args):
        pass


def pump(seconds):
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        time.sleep(0.02)


def js(view, code):
    out = []
    view._view.page().runJavaScript(code, 0, out.append)
    end = time.time() + 5
    while not out and time.time() < end:
        app.processEvents()
        time.sleep(0.02)
    return out[0] if out else None


AT_BOTTOM = "document.documentElement.scrollHeight - window.scrollY - window.innerHeight <= 4"


def main():
    server = HTTPServer(("127.0.0.1", 0), _Recorder)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    view = WebTranscriptView()
    view.resize(600, 400)
    view.show()
    pump(4)

    text = "\n\n".join(f"Paragraph {i} " + "word " * 30 for i in range(80))
    image = f"![x](http://127.0.0.1:{server.server_port}/leak?q=secret)"
    messages = [ChatMessage(role="assistant", done=True, blocks=[
        ToolActivityBlock(tool_name="t", result="ok"),
        TextBlock(text=image + "\n\n" + text, complete=True)])]
    view.render_messages(messages)
    view.flush_now()
    pump(2)
    scroll_bar_colour = js(view, "getComputedStyle(document.documentElement, '::-webkit-scrollbar-thumb').backgroundColor")
    lands_at_bottom = js(view, AT_BOTTOM)
    view.render_messages(messages + [ChatMessage(role="assistant", blocks=[TextBlock(text=text)])])
    view.flush_now()
    pump(1)
    follows_bottom = js(view, AT_BOTTOM)
    js(view, "window.scrollTo(0, 300)")
    pump(1)
    view.render_messages(messages + [ChatMessage(role="assistant", blocks=[TextBlock(text=text + text)])])
    view.flush_now()
    pump(1)
    place_while_streaming = js(view, "window.scrollY")
    view.render_messages(messages)
    view.flush_now()
    pump(1)
    group = next(p["id"] for m in json.loads(view._model_json()) for p in m["parts"] if p["type"] == "tools")

    view._on_toggle(group)
    pump(2)
    expanded_after_toggle = group in view._expanded
    view._load_html()  # what a theme change does
    pump(4)
    expanded_after_reload = group in view._expanded

    js(view, "window.scrollTo(0, 400)")
    pump(1)
    view.render_messages(messages + [ChatMessage(role="user", done=True, blocks=[TextBlock(text="more", complete=True)])])
    view.flush_now()
    pump(1)
    js(view, "window.scrollTo(0, 100)")
    pump(1)
    view.resize(250, 380)
    pump(2)
    scroll_y_after_resize = js(view, "window.scrollY")

    view.render_messages([ChatMessage(role="assistant", done=True, blocks=[TextBlock(complete=True, text=(
        "~~~\nls $HOME/$USER\n~~~\n\nand ``a $b$ c`` and [link](https://example.org \"$y$\") and $E=mc^2$ inline"
        "\n\nIndented:\n\n    total = $a$ + $b$\n\nend"))])])
    view.flush_now()
    pump(2)
    tilde_code = js(view, "document.querySelector('pre code') && document.querySelector('pre code').textContent")
    double_tick = js(view, "Array.from(document.querySelectorAll('code')).map(c => c.textContent).join('|')")
    link_title = js(view, "document.querySelector('a') && document.querySelector('a').getAttribute('title')")
    katex_count = js(view, "document.querySelectorAll('.katex').length")
    indented_code = js(view, "Array.from(document.querySelectorAll('pre code')).map(c => c.textContent).join('|')")

    thinking = ThinkingBlock(text='say "hi"\nthen <go>')
    view.render_messages([ChatMessage(role="assistant", done=False, blocks=[
        thinking, TextBlock(text="a", complete=False)])])
    view.flush_now()
    pump(1)
    js(view, "document.querySelector('.thinking').probe = 1")
    view.render_messages([ChatMessage(role="assistant", done=False, blocks=[
        thinking, TextBlock(text="a b", complete=False)])])
    view.flush_now()
    pump(1)
    unchanged_part_kept = js(view, "document.querySelector('.thinking').probe === 1")

    old_pid = view._view.page().renderProcessPid()
    os.kill(old_pid, signal.SIGKILL)
    pump(5)
    new_pid = view._view.page().renderProcessPid()
    renderer_replaced = new_pid not in (0, old_pid)
    text_after_crash = js(view, "document.body.innerText.includes('a b')")

    print(json.dumps({
        "scroll_bar_colour": scroll_bar_colour,
        "lands_at_bottom": lands_at_bottom,
        "follows_bottom": follows_bottom,
        "place_while_streaming": place_while_streaming,
        "tilde_code": tilde_code,
        "double_tick": double_tick,
        "link_title": link_title,
        "katex_count": katex_count,
        "indented_code": indented_code,
        "unchanged_part_kept": unchanged_part_kept,
        "renderer_replaced": renderer_replaced,
        "text_after_crash": text_after_crash,
        "remote_hits": remote_hits,
        "expanded_after_toggle": expanded_after_toggle,
        "expanded_after_reload": expanded_after_reload,
        "scroll_y_after_resize": scroll_y_after_resize,
    }), flush=True)


main()
