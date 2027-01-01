"""Runs the web transcript in a real QWebEngineView and prints what it did.

Driven by test_web_transcript_browser.py in a subprocess: the test suite
itself runs without WebEngine (SCIQLOP_NO_WEBENGINE=1)."""
import json
import os
import signal
import sys
import threading
import time
from concurrent.futures import Future
from http.server import BaseHTTPRequestHandler, HTTPServer

from jupyqt.cells import CellResult
from PySide6.QtCore import QCoreApplication, Qt

QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)

from SciQLop.core.sciqlop_application import sciqlop_app  # noqa: E402

app = sciqlop_app()

from SciQLop.components.agents.chat.messages import (  # noqa: E402
    ChatMessage, PlanBlock, PlanEntry, TextBlock, ThinkingBlock, ToolActivityBlock)
from SciQLop.components.agents.chat.starters import Starter  # noqa: E402
from SciQLop.components.agents.chat.web_view import WebTranscriptView  # noqa: E402

DOT = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="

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


class _Kernel:
    def __init__(self):
        self.cells = []

    def run_cell(self, code, on_start=None):
        self.cells.append(code)
        future = Future()
        future.set_result(CellResult([
            {"output_type": "stream", "name": "stdout", "text": "<i>out</i>\n"},
            {"output_type": "display_data", "data": {"image/png": DOT}, "metadata": {}},
            {"output_type": "execute_result", "data": {"text/plain": "2"}, "metadata": {}, "execution_count": 1},
        ], None, 1))
        return future


def check_code_and_starters(view):
    answer = ("$a$ then\n\n1. one\n   ```python\n   x = '$HOME $b$'\n   ```\n2. two\n\n```sh\nls\n```\n\n"
              "```python\n1+1\n```\n")
    view.render_messages([ChatMessage(role="assistant", done=True, blocks=[TextBlock(text=answer)])])
    view.flush_now()
    pump(1)
    buttons = js(view, "Array.from(document.querySelectorAll('.code-bar')).map(b => b.innerText.split(/\\s+/).join(' ')).join('|')")
    to_notebook = []
    view.notebook_requested.connect(to_notebook.append)
    js(view, "document.querySelectorAll('button.code-notebook')[0].click(); document.querySelectorAll('button.code-run')[1].click()")
    pump(1)
    output = js(view, "document.querySelector('.code-output').innerText")
    pictures = js(view, "Array.from(document.querySelectorAll('.code-output img')).filter(i => i.naturalWidth > 0).length")
    picked = []
    view.starter_picked.connect(lambda starter: picked.append(starter.label))
    view.set_starters([Starter("One"), Starter("Two <b>")])
    hidden = js(view, "document.querySelectorAll('.starter').length")
    view.render_messages([])
    view.flush_now()
    pump(1)
    js(view, "document.querySelectorAll('.starter')[1].click()")
    pump(1)
    return {"code_buttons": buttons, "ran": view.kernel.cells, "output": output, "pictures": pictures,
            "to_notebook": to_notebook, "starters_after_a_message": hidden, "picked": picked}


def check_places(view):
    from SciQLop.components.agents.chat import web_view
    followed = []
    web_view.open_link = lambda url: followed.append(url)
    text = ("At 2015-10-16T13:05 (not 2015-10-16T13:05:30x), 2015-10-16 13:00–13:10, "
            "[2015-10-16T13:05](https://x.org) and `2015-10-16T13:05`\n\n```\n2015-10-16T13:05\n```")
    view.render_messages([ChatMessage(role="assistant", done=True, blocks=[TextBlock(text=text)])])
    view.flush_now()
    pump(1)
    linked = js(view, "Array.from(document.querySelectorAll('a.place')).map(a => a.textContent).join('|')")
    js(view, "document.querySelectorAll('a.place')[1].click()")
    pump(1)
    undone = []
    view.undo_requested.connect(lambda message: undone.append(message.changes.summary()))

    class _Changes:
        def summary(self):
            return "Changed <b>Panel0</b>"

    view.render_messages([ChatMessage(role="user", done=True, blocks=[TextBlock(text="q")]),
                          ChatMessage(role="assistant", done=True, blocks=[TextBlock(text="a")], changes=_Changes())])
    view.flush_now()
    pump(1)
    changes = js(view, "document.querySelector('.changes').innerText")
    js(view, "document.querySelector('button.undo').click()")
    pump(1)
    return {"places": linked, "followed": followed, "changes": changes, "undone": undone}


def answers():
    kernel = _Kernel()
    view = WebTranscriptView(kernel=lambda: kernel)
    view.kernel = kernel
    view.resize(600, 400)
    view.show()
    pump(4)
    print(json.dumps({**check_places(view), **check_code_and_starters(view)}), flush=True)


def page():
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
    from PySide6.QtWidgets import QWidget
    takes_drops = [type(w).__name__ for w in [view._view, *view._view.findChildren(QWidget)] if w.acceptDrops()]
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
    group = next(p["id"] for m in json.loads(view._model_json())["messages"] for p in m["parts"] if p["type"] == "step")

    is_open = "document.querySelector('details.step').open && document.querySelector('.step-result').textContent === 'ok'"
    js(view, "document.querySelector('details.step > summary').click()")
    pump(2)
    expanded_after_toggle = view._opened.get(group) is True and js(view, is_open)
    view._load_html()  # what a theme change does
    pump(4)
    expanded_after_reload = js(view, is_open)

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
    js(view, "document.querySelector('.thinking').probe = 1; document.querySelector('.text').probe = 1")
    view.render_messages([ChatMessage(role="assistant", done=False, blocks=[
        thinking, TextBlock(text="a b", complete=False)])])
    view.flush_now()
    pump(1)
    unchanged_part_kept = js(view, "document.querySelector('.thinking').probe === 1")

    asked = []
    view.retry_requested.connect(lambda: asked.append(1))
    step = ToolActivityBlock(tool_name="shell", tool_input={"command": "echo '<b>'"}, result="<b>bold</b>", failed=True)
    view.render_messages([
        ChatMessage(role="user", done=True, blocks=[TextBlock(text="q")]),
        ChatMessage(role="assistant", done=True, note="Stopped.", blocks=[
            PlanBlock([PlanEntry("look <i>", "completed"), PlanEntry("probe")]), step, TextBlock(text="**told**")]),
        ChatMessage(role="error", done=True, retry=True, blocks=[TextBlock(text="no network")])])
    view.flush_now()
    pump(1)
    js(view, "document.querySelector('.step > summary').click()")
    pump(1)
    shown = js(view, "document.body.innerText")
    injected = js(view, "document.querySelectorAll('.step b, .plan i').length")
    js(view, "document.querySelector('button.retry').click(); document.querySelectorAll('button.copy')[1].click()")
    pump(1)
    copied = app.clipboard().text()
    view.render_messages([ChatMessage(role="assistant", done=False, blocks=[
        thinking, TextBlock(text="a b", complete=False)])])
    view.flush_now()
    pump(1)

    old_pid = view._view.page().renderProcessPid()
    os.kill(old_pid, signal.SIGKILL)
    pump(5)
    new_pid = view._view.page().renderProcessPid()
    renderer_replaced = new_pid not in (0, old_pid)
    takes_drops += [type(w).__name__ for w in [view._view, *view._view.findChildren(QWidget)] if w.acceptDrops()]
    text_after_crash = js(view, "document.body.innerText.includes('a b')")

    print(json.dumps({
        "takes_drops": takes_drops,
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
        "shown": shown,
        "injected": injected,
        "retries": len(asked),
        "copied": copied,
        "renderer_replaced": renderer_replaced,
        "text_after_crash": text_after_crash,
        "remote_hits": remote_hits,
        "expanded_after_toggle": expanded_after_toggle,
        "expanded_after_reload": expanded_after_reload,
        "scroll_y_after_resize": scroll_y_after_resize,
    }), flush=True)


{"answers": answers, "page": page}[sys.argv[1]]()
