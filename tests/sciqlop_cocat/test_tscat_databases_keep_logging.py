"""Writing a tscat database in the test process must not silence the loggers that exist already."""
import logging

from .tscat_databases import hours, tscat_at


def test_a_tscat_database_leaves_existing_loggers_enabled(tmp_path):
    logger = logging.getLogger("SciQLop.tests.tscat_keeps_logging")
    with tscat_at(tmp_path) as tscat:
        tscat.create_event(hours(0), hours(1), "me")
    assert not logger.disabled
