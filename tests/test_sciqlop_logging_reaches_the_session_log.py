"""The session log is the app's stdout and stderr, which the launcher copies: SciQLop's own
log lines must be there too, or a crash report misses every warning and the memory lines."""
from SciQLop.components.sciqlop_logging import getLogger


def test_a_sciqlop_log_line_goes_to_stderr_at_once(qtbot, capfd):
    getLogger("sciqlop.test.session_log").warning("the archive server did not answer")
    assert "the archive server did not answer" in capfd.readouterr().err


def test_a_line_under_the_logger_level_stays_out(qtbot, capfd):
    logger = getLogger("sciqlop.test.session_log.quiet")
    logger.level = "WARNING"
    logger.info("chatter")
    assert "chatter" not in capfd.readouterr().err
