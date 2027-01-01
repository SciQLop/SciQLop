"""Tests for the new jupyqt-based KernelManager."""


def test_kernel_manager_has_shell(qapp):
    from SciQLop.components.jupyter.kernel.manager import KernelManager
    km = KernelManager()
    assert km.shell is not None


def test_kernel_manager_push_before_start(qapp):
    from SciQLop.components.jupyter.kernel.manager import KernelManager
    km = KernelManager()
    km.push_variables({"test_var": 42})
    assert km.shell.user_ns["test_var"] == 42


def test_kernel_manager_wrap_qt(qapp):
    from SciQLop.components.jupyter.kernel.manager import KernelManager
    from PySide6.QtWidgets import QLabel
    km = KernelManager()
    label = QLabel("test")
    proxy = km.wrap_qt(label)
    assert proxy is not None


class _Jupyter:
    """jupyqt, as far as the theme goes."""
    def __init__(self):
        self.themes = []

    def set_theme(self, theme):
        self.themes.append(theme)

    def start(self, port, cwd):
        self.started_with = list(self.themes)

    def widget(self):
        return "lab"


def _with_palette(monkeypatch, window):
    from SciQLop.components.theming import palette
    monkeypatch.setattr(palette, "SCIQLOP_PALETTE", {"Window": window})


def test_lab_starts_with_the_theme_and_follows_a_change(qapp, monkeypatch):
    from SciQLop.components.jupyter.kernel.manager import KernelManager
    km = KernelManager()
    km._jupyter = jupyter = _Jupyter()
    _with_palette(monkeypatch, "#101010")
    km.start()
    assert jupyter.started_with == ["JupyterLab Dark"]
    km.widget()
    assert jupyter.themes == ["JupyterLab Dark"]  # a theme chosen in Lab since then stays
    _with_palette(monkeypatch, "#fafafa")
    km.widget()
    assert jupyter.themes == ["JupyterLab Dark", "JupyterLab Light"]


def test_kernel_manager_shutdown(qapp):
    from SciQLop.components.jupyter.kernel.manager import KernelManager
    km = KernelManager()
    km.start()
    km.shutdown()
    # Should not raise — clean shutdown
