"""Each line of the log names the file and line that logged it, and finding them must stay cheap: SciQLop logs
several lines for each panel, and reading the whole stack took 7 ms a line in a full session."""
import sys
import time

import pytest

from SciQLop.components.sciqlop_logging.logger import SciQLopLogger


@pytest.fixture
def logger(qapp, capsys):
    logger = SciQLopLogger("caller-test")
    logger.level = "DEBUG"
    return logger


def _records(logger, monkeypatch):
    records = []
    monkeypatch.setattr(logger._formater, "format", lambda record: records.append(record) or "")
    return records


def _through_a_deep_stack(call, depth):
    return call() if depth == 0 else _through_a_deep_stack(call, depth - 1)


@pytest.mark.parametrize("call", [
    lambda logger: logger.debug("x"),
    lambda logger: logger.error("x"),
    lambda logger: logger.log(20, "x"),
], ids=["debug", "error", "log"])
def test_a_line_names_who_logged_it(logger, monkeypatch, call):
    records = _records(logger, monkeypatch)
    call(logger)
    assert (records[0].filename, records[0].lineno) == (__file__, call.__code__.co_firstlineno)


def test_a_line_logged_from_deep_down_does_not_read_the_whole_stack(logger, monkeypatch):
    _records(logger, monkeypatch)

    def cost(depth):
        start = time.perf_counter()
        for _ in range(20):
            _through_a_deep_stack(lambda: logger.debug("x"), depth)
        return time.perf_counter() - start

    cost(1)
    assert cost(300) < 0.05, sys.version
