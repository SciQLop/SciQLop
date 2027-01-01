import nbformat
import pytest

OUTPUTS = [{"output_type": "execute_result", "execution_count": 7, "data": {"text/plain": "2"}, "metadata": {}}]


@pytest.fixture
def notebook(tmp_path, qtbot):
    # qtbot provides a QApplication so importing the agents.tools package
    # (which transitively loads SciQLopPlots bindings) does not abort.
    path = tmp_path / "n.ipynb"

    def write(*cells):
        nbformat.write(nbformat.v4.new_notebook(cells=list(cells)), str(path))
        return path
    return write


def _write_outputs(path, index, ran):
    from SciQLop.components.agents.tools._notebook_sink import DiskNotebookSink
    # explicit resolve avoids depending on _resolve_notebook's workspace path logic
    return DiskNotebookSink(resolve=lambda rel: path).write_outputs(str(path), index, ran, OUTPUTS, 7)


def _counts(path):
    return [cell.get("execution_count") for cell in nbformat.read(str(path), as_version=4).cells]


code = nbformat.v4.new_code_cell
text = nbformat.v4.new_markdown_cell


def test_disk_sink_writes_outputs_and_count(notebook):
    ran = code("1+1")
    path = notebook(ran)
    assert _write_outputs(path, 0, ran)
    cell = nbformat.read(str(path), as_version=4).cells[0]
    assert cell["execution_count"] == 7
    assert cell["outputs"][0]["data"]["text/plain"] == "2"


def test_outputs_follow_a_cell_that_moved_while_it_ran(notebook):
    ran = code("1+1")
    path = notebook(code("new"), text("a title"), ran)
    assert _write_outputs(path, 0, ran)
    assert _counts(path) == [None, None, 7]


def test_outputs_follow_the_cell_that_ran_not_its_twin(notebook):
    twin, ran = code("1+1"), code("1+1")
    path = notebook(code("new"), twin, ran)
    assert _write_outputs(path, 1, ran)
    assert _counts(path) == [None, None, 7]


def test_outputs_find_the_cell_when_another_program_gave_it_a_new_id(notebook):
    path = notebook(code("new"), code("1+1"))
    assert _write_outputs(path, 0, code("1+1"))
    assert _counts(path) == [None, 7]


@pytest.mark.parametrize("left", [[], [code("other")], [text("1+1")]], ids=["deleted", "replaced", "now text"])
def test_outputs_of_a_cell_that_is_gone_go_nowhere(notebook, left):
    path = notebook(*left)
    before = path.read_bytes()
    assert not _write_outputs(path, 0, code("1+1"))
    assert path.read_bytes() == before


def test_outputs_do_not_land_under_code_changed_while_it_ran(notebook):
    ran = code("1+1")
    path = notebook(code("1+2", id=ran["id"]))
    assert not _write_outputs(path, 0, ran)
    assert _counts(path) == [None]
