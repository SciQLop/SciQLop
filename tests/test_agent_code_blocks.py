"""The buttons on the code of an answer, and what an empty conversation offers."""
import json
from concurrent.futures import Future
from datetime import datetime, timezone

import pytest

from .cell_results import cell_result, display, failure, stream, value
from .fixtures import qapp_cls, sciqlop_resources  # noqa: F401 — fixtures

from SciQLop.components.agents.chat import ChatMessage, TextBlock
from SciQLop.components.agents.chat.code_blocks import code_blocks, shown_output
from SciQLop.components.agents.chat.render_model import transcript_model

_ANSWER = "Try:\n\n1. this\n   ```python\n   a = 1\n   ```\n2. that\n\n```sh\nls\n```\n\n```\nplain\n```\n"


def _codes(message, runs=lambda _id: None):
    model = transcript_model([message], opened={}, role_labels={}, run_of=runs)
    return [code for part in model[0]["parts"] for code in part.get("codes", ())]


def test_the_code_blocks_of_an_answer_also_in_a_list():
    blocks = code_blocks(_ANSWER)
    assert [(b.language, b.code) for b in blocks] == [("python", "a = 1\n"), ("sh", "ls\n"), ("", "plain\n")]
    assert [b.is_python for b in blocks] == [True, False, False]


def test_only_a_finished_answer_has_buttons_and_only_python_of_the_agent_runs():
    answer = ChatMessage(role="assistant", blocks=[TextBlock(_ANSWER)])
    assert _codes(answer) == []
    answer.done = True
    codes = _codes(answer)
    assert [code["runs"] for code in codes] == [True, False, False]
    assert len({code["id"] for code in codes}) == 3
    asked = ChatMessage(role="user", blocks=[TextBlock(_ANSWER)], done=True)
    assert [code["runs"] for code in _codes(asked)] == [False] * 3


def test_two_answers_with_the_same_code_have_their_own_buttons():
    first, second = (ChatMessage(role="assistant", blocks=[TextBlock(_ANSWER)], done=True) for _ in range(2))
    assert not {c["id"] for c in _codes(first)} & {c["id"] for c in _codes(second)}


def test_the_output_reads_without_the_colours_of_the_terminal():
    assert shown_output(cell_result(stream("\x1b[31mred\x1b[39m\n"), value("3"))) == [
        {"type": "text", "text": "red"}, {"type": "text", "text": "3"}]


def test_a_picture_is_shown_where_it_was_drawn_and_its_text_is_not():
    out = shown_output(cell_result(stream("before\n"), display(image_png="QUJD", text_plain="<Figure>"),
                                   stream("after\n"), display(text_plain="a table")))
    assert out == [{"type": "text", "text": "before"}, {"type": "image", "data_url": "data:image/png;base64,QUJD"},
                   {"type": "text", "text": "after"}, {"type": "text", "text": "a table"}]


def test_a_picture_cannot_leave_its_attribute():
    out = shown_output(cell_result(display(image_png='"><script>', text_plain="x")))
    assert out == [{"type": "text", "text": "x"}]


def test_an_error_is_told_once_with_where_it_comes_from():
    raised = failure("ZeroDivisionError", "division by zero",
                     ["-" * 75, "\x1b[31mZeroDivisionError\x1b[39m  Traceback (most recent call last)", "----> 1 1/0"])
    assert shown_output(cell_result(raised)) == [
        {"type": "text", "text": "ZeroDivisionError  Traceback (most recent call last)\n----> 1 1/0"}]
    assert shown_output(cell_result(failure("ValueError"))) == [{"type": "text", "text": "ValueError"}]


def test_a_stopped_run_keeps_what_it_printed_without_a_traceback():
    stopped = cell_result(stream("step 1\n"), failure("KeyboardInterrupt", "", ["KeyboardInterrupt  Traceback", "…"]))
    assert shown_output(stopped, stopped=True) == [{"type": "text", "text": "step 1"},
                                                   {"type": "text", "text": "Stopped."}]


# ---------------------------------------------------------------- runs

class _Kernel:
    def __init__(self):
        self.cells, self.interrupted = [], 0

    def run_cell(self, code, on_start=None):
        future = Future()
        self.cells.append((code, future, on_start))
        return future

    def interrupt(self, _cell):
        self.interrupted += 1


@pytest.fixture
def kernel():
    return _Kernel()


@pytest.fixture
def runs(qtbot, kernel):
    from SciQLop.components.agents.chat.code_runs import CodeRuns
    return CodeRuns(lambda: kernel)


def test_a_run_shows_that_it_runs_then_its_output(qtbot, runs, kernel):
    runs.toggle("c1", "1+1")
    assert runs.of("c1").running and runs.of("c2") is None
    with qtbot.waitSignal(runs.changed):
        kernel.cells[0][1].set_result(cell_result(value("2")))
    run = runs.of("c1")
    assert (run.running, run.failed, run.output) == (False, False, [{"type": "text", "text": "2"}])


def test_stop_interrupts_only_a_cell_that_started(qtbot, runs, kernel):
    """The kernel may be busy with a cell of the agent or of a notebook: that one must go on."""
    runs.toggle("c1", "sleep()")
    with qtbot.waitSignal(runs.changed):
        runs.toggle("c1", "sleep()")
    assert kernel.interrupted == 0 and kernel.cells[0][1].cancelled() and not runs.of("c1").running

    runs.toggle("c2", "sleep()")
    kernel.cells[1][2]()
    runs.toggle("c2", "sleep()")
    assert kernel.interrupted == 1 and len(kernel.cells) == 2
    with qtbot.waitSignal(runs.changed):  # a cell that awaited ends without an error
        kernel.cells[1][1].set_result(cell_result())
    assert runs.of("c2").output == [{"type": "text", "text": "Stopped."}] and not runs.of("c2").failed


class _StartingKernel:
    def run_cell(self, code, on_start=None):
        raise RuntimeError("kernel thread is not running")


@pytest.mark.parametrize("kernel", [None, _StartingKernel()])
def test_without_a_running_kernel_a_run_says_so(qtbot, kernel):
    from SciQLop.components.agents.chat.code_runs import CodeRuns
    runs = CodeRuns(lambda: kernel)
    runs.toggle("c1", "1")
    assert runs.of("c1").failed and "Python session" in runs.of("c1").output[0]["text"]


# ---------------------------------------------------------------- the page's slots

@pytest.fixture
def view(qtbot, sciqlop_resources, kernel):  # noqa: F811
    from SciQLop.components.agents.chat.web_view import WebTranscriptView
    view = WebTranscriptView(kernel=lambda: kernel)
    qtbot.addWidget(view)
    view.render_messages([ChatMessage(role="assistant", blocks=[TextBlock(_ANSWER)], done=True)])
    view.flush_now()
    return view


def _shown_codes(view):
    return json.loads(view.backend.current_state())["messages"][0]["parts"][0]["codes"]


def test_the_page_names_a_block_and_python_knows_its_code(qtbot, view, kernel):
    from PySide6.QtGui import QGuiApplication
    python, shell, _plain = (code["id"] for code in _shown_codes(view))
    view.backend.copy_code(shell)
    assert QGuiApplication.clipboard().text() == "ls\n"
    view.backend.run_code(python)
    assert [cell[0] for cell in kernel.cells] == ["a = 1\n"]
    assert _shown_codes(view)[0]["running"]
    with qtbot.waitSignal(view.notebook_requested) as asked:
        view.backend.code_to_notebook(python)
    assert asked.args == ["a = 1\n"]


def test_the_page_cannot_run_what_has_no_run_button(view, kernel):
    view.backend.run_code(_shown_codes(view)[1]["id"])
    view.backend.run_code("made up")
    assert kernel.cells == []


# ---------------------------------------------------------------- notebooks

@pytest.fixture
def workspace(tmp_path, monkeypatch):
    monkeypatch.setenv("SCIQLOP_WORKSPACE_DIR", str(tmp_path))
    return tmp_path


def _sources(path):
    import nbformat
    return [cell.source for cell in nbformat.read(str(path), as_version=4).cells]


class _Lab:
    """What the kernel manager says of a notebook in JupyterLab."""

    def __init__(self, has_it):
        self.has_it, self.added = has_it, []

    def add_cell_in_lab(self, rel_path, code, answer):
        if self.has_it:
            self.added.append((rel_path, code))
        answer(self.has_it)


def test_the_last_used_notebook_comes_first_then_the_newest(workspace):
    import os
    from SciQLop.components.agents.chat.to_notebook import notebooks
    from SciQLop.components.agents.tools.notebooks import create_notebook
    for age, name in enumerate(("a.ipynb", "sub/b.ipynb", "c.ipynb")):
        create_notebook(name)
        os.utime(workspace / name, (1000 - age, 1000 - age))
    assert notebooks() == ["a.ipynb", "sub/b.ipynb", "c.ipynb"]
    assert notebooks(last="c.ipynb") == ["c.ipynb", "a.ipynb", "sub/b.ipynb"]
    assert notebooks(last="gone.ipynb") == ["a.ipynb", "sub/b.ipynb", "c.ipynb"]


def test_a_notebook_closed_in_lab_gets_the_cell_in_its_file(workspace):
    from SciQLop.components.agents.chat.to_notebook import add_code
    from SciQLop.components.agents.tools.notebooks import create_notebook
    create_notebook("n.ipynb")
    answers = []
    add_code(_Lab(False), "n.ipynb", "a = 1\n", answers.append)
    add_code(None, "n.ipynb", "b = 2\n", answers.append)
    assert _sources(workspace / "n.ipynb") == ["a = 1", "b = 2"] and answers == ["", ""]


def test_a_notebook_open_in_lab_gets_the_cell_there(workspace):
    from SciQLop.components.agents.chat.to_notebook import add_code
    from SciQLop.components.agents.tools.notebooks import create_notebook
    create_notebook("n.ipynb")
    lab, answers = _Lab(True), []
    add_code(lab, "n.ipynb", "a = 1\n", answers.append)
    assert lab.added == [("n.ipynb", "a = 1")] and _sources(workspace / "n.ipynb") == [] and answers == [""]


def test_a_broken_notebook_is_told_and_left_alone(workspace):
    from SciQLop.components.agents.chat.to_notebook import add_code
    (workspace / "n.ipynb").write_text("not json")
    answers = []
    add_code(None, "n.ipynb", "a = 1", answers.append)
    add_code(None, "gone.ipynb", "a = 1", answers.append)
    assert (workspace / "n.ipynb").read_text() == "not json"
    assert all("ipynb" in answer for answer in answers) and len(answers) == 2


# ---------------------------------------------------------------- the start of a conversation

def _on_screen():
    from SciQLop.components.agents.chat.suggestions import Screen, screen_suggestions
    at = datetime(2020, 1, 1, tzinfo=timezone.utc)
    return screen_suggestions(Screen(panels=["Panel0"], current="Panel0", time_range=(at, at.replace(hour=2)),
                                     event=(at, at.replace(hour=1), "Shocks", "u1"), variables={"x": "int"}))


def test_the_start_offers_what_fits_the_screen():
    from SciQLop.components.agents.chat.starters import starters
    offered = starters(_on_screen())
    assert len(offered) == 4
    assert "#event 2020-01-01 00:00:00" in offered[0].label and "#Panel0" in offered[1].label
    assert len({s.label for s in offered}) == 4


def test_with_nothing_open_the_start_offers_something_too():
    from SciQLop.components.agents.chat.starters import starters
    offered = starters([])
    assert 2 <= len(offered) <= 4 and all(s.suggestion is None and "{" not in s.label for s in offered)


def test_a_braced_name_is_only_a_name():
    from SciQLop.components.agents.chat.starters import starters
    from SciQLop.components.agents.chat.suggestions import Screen, screen_suggestions
    assert any("#{0}{x}" in s.label for s in starters(screen_suggestions(Screen(panels=["{0}{x}"], current="{0}{x}"))))


def test_starters_show_only_while_nothing_was_said(view):
    from SciQLop.components.agents.chat.starters import starters
    view.set_starters(starters([]))
    assert json.loads(view.backend.current_state())["starters"] == []
    view.render_messages([])
    view.flush_now()
    assert json.loads(view.backend.current_state())["starters"] == [s.label for s in starters([])]
