"""The prompts typed in the agent chat: where they are kept, and that a failed save loses none."""
import json

import pytest

from SciQLop.components.agents.chat import history
from SciQLop.components.agents.chat.history import PromptHistory


def test_it_lives_with_the_settings_so_tests_never_touch_the_users_file():
    from SciQLop.components.settings.backend.entry import SCIQLOP_CONFIG_DIR

    assert str(PromptHistory().path.parent) == str(SCIQLOP_CONFIG_DIR)


def test_a_save_that_fails_leaves_the_file_as_it_was(tmp_path, monkeypatch):
    monkeypatch.setattr(history, "_OLD_PATH", tmp_path / "none.json")
    path = tmp_path / "history.json"
    PromptHistory(path).add("kept")

    def full_disk(*_args, **_kwargs):
        raise OSError(122, "Disk quota exceeded")

    monkeypatch.setattr(history.os, "replace", full_disk)
    with pytest.raises(OSError):
        PromptHistory(path).add("new")
    assert json.loads(path.read_text()) == ["kept"]


def test_prompts_kept_at_the_old_place_are_found(tmp_path, monkeypatch):
    """~/.config on macOS and Windows, where the settings are elsewhere."""
    old = tmp_path / "old.json"
    old.write_text('["from before"]')
    monkeypatch.setattr(history, "_OLD_PATH", old)
    prompts = PromptHistory(tmp_path / "new.json")
    prompts.add("new")
    assert PromptHistory(tmp_path / "new.json").entries() == ["new", "from before"]
