"""The web transcript's JavaScript, run in a real browser (opt-in: it starts
Chromium). Set SCIQLOP_WEBENGINE_TESTS=1 to run it."""
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(os.environ.get("SCIQLOP_WEBENGINE_TESTS") != "1",
                                reason="starts Chromium; set SCIQLOP_WEBENGINE_TESTS=1")


@pytest.fixture(scope="module")
def report():
    env = {k: v for k, v in os.environ.items() if k != "SCIQLOP_NO_WEBENGINE"} | {"PYTHONFAULTHANDLER": "1"}
    child = Path(__file__).with_name("_web_transcript_child.py")

    def run_part(part):
        run = subprocess.run([sys.executable, str(child), part], env=env, capture_output=True,
                             text=True, timeout=120, cwd=Path(__file__).parent.parent)
        lines = [line for line in run.stdout.splitlines() if line.startswith("{")]
        assert lines, f"{part}: exit code {run.returncode}\n{run.stdout}{run.stderr}"
        return json.loads(lines[-1])

    with ThreadPoolExecutor() as pool:
        page, answers = pool.map(run_part, ("page", "answers"))
    return page | answers


def test_a_markdown_image_does_not_fetch_a_remote_url(report):
    assert report["remote_hits"] == []


def test_the_scroll_bar_follows_the_theme(report):
    """The browser's own bar is bright grey, also in the dark themes."""
    assert report["scroll_bar_colour"] not in ("", "rgba(0, 0, 0, 0)")


def test_a_conversation_opens_at_its_end(report):
    assert report["lands_at_bottom"]


def test_the_view_follows_an_answer_as_it_comes(report):
    assert report["follows_bottom"]


def test_a_reader_who_scrolled_back_keeps_their_place_during_an_answer(report):
    assert report["place_while_streaming"] == 300


def test_an_expanded_tool_group_stays_expanded(report):
    assert report["expanded_after_toggle"] is True


def test_a_theme_reload_keeps_expanded_tool_groups(report):
    assert report["expanded_after_reload"] is True


def test_a_resize_keeps_the_readers_scroll_position(report):
    assert report["scroll_y_after_resize"] == 100


def test_dollars_in_a_tilde_fence_stay_code(report):
    assert report["tilde_code"].strip() == "ls $HOME/$USER"


def test_dollars_in_a_double_backtick_span_stay_code(report):
    assert "a $b$ c" in report["double_tick"]


def test_math_in_a_link_title_does_not_break_the_link(report):
    assert report["link_title"] == "$y$"


def test_ordinary_math_still_renders_with_katex(report):
    assert report["katex_count"] == 1


def test_dollars_in_an_indented_code_block_stay_code(report):
    assert "total = $a$ + $b$" in report["indented_code"]


def test_an_unchanged_part_is_not_rebuilt_when_its_message_changes(report):
    """Parts were compared by outerHTML, which the browser normalises (<br/>
    becomes <br>, quotes in text are re-escaped), so thinking parts never
    matched and were rebuilt on every streamed tick."""
    assert report["unchanged_part_kept"] is True


def test_steps_plan_and_stop_are_shown_as_text(report):
    for text in ("Run a shell command: echo '<b>'", "<b>bold</b>", "look <i>", "Stopped.", "Try again"):
        assert text in report["shown"], text
    assert report["injected"] == 0


def test_the_buttons_of_a_message_work(report):
    assert report["retries"] == 1 and report["copied"] == "**told**"


def test_a_killed_renderer_comes_back_with_the_transcript(report):
    """Without a reload, a dead renderer leaves a blank (or sad-face) page
    until the user restarts SciQLop."""
    assert report["renderer_replaced"] is True
    assert report["text_after_crash"] is True


def test_each_code_block_has_its_buttons_and_math_does_not_shift_them(report):
    assert report["code_buttons"] == "python Run To notebook Copy|sh Copy|python Run To notebook Copy"
    assert report["to_notebook"] == ["x = '$HOME $b$'\n"]


def test_a_run_shows_its_output_under_the_block_as_text(report):
    assert report["ran"] == ["1+1\n"]
    assert report["output"].split() == ["<i>out</i>", "2"]
    assert report["pictures"] == 1


def test_the_starters_of_an_empty_conversation_can_be_picked(report):
    assert report["starters_after_a_message"] == 0
    assert report["picked"] == ["Two <b>"]


def test_times_in_an_answer_are_links_but_not_in_code_or_other_links(report):
    assert report["places"] == "2015-10-16T13:05|2015-10-16 13:00–13:10|2015-10-16T13:05"
    assert report["followed"] == ["sciqlop:time?start=2015-10-16T13:00:00Z&stop=2015-10-16T13:10:00Z"]


def test_an_answer_that_changed_a_panel_can_be_undone(report):
    assert report["changes"].split("\n")[0].startswith("Changed <b>Panel0</b>")
    assert report["undone"] == ["Changed <b>Panel0</b>"]


def test_the_page_leaves_drops_to_the_chat(report):
    """A page would open a dropped file in place of the conversation."""
    assert report["takes_drops"] == []
