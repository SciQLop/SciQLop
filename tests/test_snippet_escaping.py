"""Names in a copied snippet (curve, product, plot labels) are data: they can never end a comment or a string
and inject code into what the user pastes and runs."""
import ast

import pytest

from SciQLop.core.graph_context import GraphContext

NASTY = [
    'x")\nimport os; os.system("boom")  #',
    "a\rb c\x85d",
    'quote " and backslash \\ and tab\t',
    "accents é and emoji 😀",
]


def _names(snippet):
    return {n.id for n in ast.walk(ast.parse(snippet)) if isinstance(n, ast.Name)}


def _string_args(snippet, func):
    return [call.args[0].value for call in ast.walk(ast.parse(snippet))
            if isinstance(call, ast.Call) and getattr(call.func, "attr", getattr(call.func, "id", None)) == func]


@pytest.mark.parametrize("text", NASTY)
def test_py_str_is_a_literal_of_the_same_text(text):
    from SciQLop.core.snippets import py_str
    literal = py_str(text)
    assert ast.literal_eval(literal) == text
    assert len(literal.splitlines()) == 1


@pytest.mark.parametrize("text", NASTY)
def test_comment_text_stays_on_one_line(text):
    from SciQLop.core.snippets import comment_text
    assert len(f"# {comment_text(text)}".splitlines()) == 1


@pytest.mark.parametrize("text", NASTY)
def test_notebook_slot_label_cannot_inject_code(text):
    from SciQLop.core.snippets import NotebookPart, render_notebook
    part = NotebookPart(lines=["ax.plot([0, 1])"])
    snippet = render_notebook([(text, None), ("ok", part)], "2020-01-01", "2020-01-02")
    assert "os" not in _names(snippet)


@pytest.mark.parametrize("text", NASTY)
def test_reproducer_product_path_and_skip_note_cannot_inject_code(text):
    from SciQLop.components.plotting.panel_template import ProductModel
    from SciQLop.components.plotting.ui.graph_context_snippets import _plot_product_lines
    from SciQLop.core.snippets import render_snippet
    lines, skipped = _plot_product_lines([ProductModel(path=text, label=text, kind="sciqlop.speasy"),
                                          ProductModel(path="", label=text)], plot_index=0)
    snippet = render_snippet("plot_reproducer.j2", start_iso="2020-01-01", stop_iso="2020-01-02",
                             setup_lines=[], plot_lines=lines, skipped=skipped)
    assert "os" not in _names(snippet)
    assert _string_args(snippet, "plot_product") == [text]


@pytest.mark.parametrize("text", NASTY)
def test_speasy_snippets_quote_the_product(text):
    from SciQLop.plugins.speasy_provider.speasy_provider import SpeasyPlugin
    p = SpeasyPlugin.__new__(SpeasyPlugin)
    p._name = "Speasy"
    ctx = GraphContext(kind="speasy", graph_id="g", panel_name="P", plot_index=0, graph_type="Line",
                       speasy_id=text, provider_name="Speasy", product_path=[text])
    snippets = p.python_snippets(ctx)
    assert _string_args(snippets["Notebook (matplotlib)"], "get_data") == [text]
    assert _string_args(snippets["Reproduce in SciQLop"], "plot_product") == [text]
    assert "os" not in _names(snippets["Notebook (matplotlib)"]) | _names(snippets["Reproduce in SciQLop"])


@pytest.mark.parametrize("text", NASTY)
def test_vp_snippet_quotes_the_product_and_its_comment(text):
    from SciQLop.components.plotting.backend.easy_provider import EasyProvider
    p = EasyProvider.__new__(EasyProvider)
    p._path = ["root", text]
    p._callback = lambda s, e: None
    p._knobs_kwarg_name = "knobs"
    ctx = GraphContext(kind="vp", graph_id="g", panel_name="P", plot_index=0, graph_type="Line",
                       vp_path="root/x", provider_name="x-1", product_path=["root", text])
    snippet = p.python_snippets(ctx)["Reproduce in SciQLop"]
    assert "os" not in _names(snippet)
    assert _string_args(snippet, "plot_product") == [text]
