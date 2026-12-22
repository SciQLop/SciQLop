import os
import shutil
from unittest.mock import Mock, patch

import pytest

from SciQLop.components.workspaces.backend.uv import _system_certs_option, find_uv, uv_command

MODULE = "SciQLop.components.workspaces.backend.uv"


class TestFindUv:
    def test_find_uv_on_path(self):
        """If uv is on PATH, find_uv should return its path."""
        uv_path = shutil.which("uv")
        if uv_path is None:
            pytest.skip("uv not found on PATH")
        with patch.dict(os.environ, {}, clear=False):
            # Remove APPDIR so it falls through to PATH lookup
            os.environ.pop("APPDIR", None)
            result = find_uv()
        assert result is not None
        assert "uv" in os.path.basename(result)

    def test_find_uv_appdir(self, tmp_path):
        """When APPDIR is set, find_uv should return the bundled uv path."""
        uv_dir = tmp_path / "opt" / "uv"
        uv_dir.mkdir(parents=True)
        uv_bin = uv_dir / "uv"
        uv_bin.touch()
        uv_bin.chmod(0o755)

        with patch.dict(os.environ, {"APPDIR": str(tmp_path)}):
            result = find_uv()
        assert result == str(uv_bin)

    def test_find_uv_appdir_missing_binary(self, tmp_path):
        """When APPDIR is set but uv binary doesn't exist, fall back to PATH."""
        with patch.dict(os.environ, {"APPDIR": str(tmp_path)}):
            with patch("shutil.which", return_value="/usr/bin/uv"):
                result = find_uv()
        assert result == "/usr/bin/uv"

    def test_find_uv_returns_none_when_not_found(self):
        """When uv is not available anywhere, find_uv should return None."""
        env = os.environ.copy()
        env.pop("APPDIR", None)
        with patch.dict(os.environ, env, clear=True):
            with patch("shutil.which", return_value=None), patch("uv.find_uv_bin", side_effect=FileNotFoundError):
                result = find_uv()
        assert result is None

    def test_find_uv_beside_the_running_python(self, monkeypatch):
        """`venv/bin/sciqlop` started without activating the venv: its bin folder is not on PATH, uv is in it."""
        monkeypatch.delenv("APPDIR", raising=False)
        monkeypatch.setattr("shutil.which", lambda name: None)
        monkeypatch.setattr("uv.find_uv_bin", lambda: "/venv/bin/uv")
        assert find_uv() == "/venv/bin/uv"


class TestUvCommand:
    @pytest.mark.parametrize("version, option", [
        ("uv 0.4.30", "--native-tls"),
        ("uv 0.10.9 (abc 2026-01-01)", "--native-tls"),
        ("uv 0.11.0 (x86_64-unknown-linux-gnu)", "--system-certs"),
        ("uv 0.14.0 (x86_64-unknown-linux-gnu)", "--system-certs"),
        ("uv 1.0.0", "--system-certs"),
        ("something else", "--system-certs"),
    ])
    def test_uv_command_trusts_the_system_certificates_whatever_the_uv(self, version, option):
        """A company proxy's certificate is in the system store. uv 0.11 renamed the option, uv 0.14 refuses the
        old name, and the uv on PATH can be any version."""
        _system_certs_option.cache_clear()
        with patch(f"{MODULE}.find_uv", return_value="/usr/bin/uv"), \
                patch(f"{MODULE}.subprocess.run", return_value=Mock(stdout=version)):
            result = uv_command("venv", "--python", "3.12")
        _system_certs_option.cache_clear()
        assert result == ["/usr/bin/uv", option, "venv", "--python", "3.12"]

    def test_uv_command_when_uv_cannot_say_its_version(self):
        _system_certs_option.cache_clear()
        with patch(f"{MODULE}.find_uv", return_value="/no/such/uv"):
            assert uv_command("sync") == ["/no/such/uv", "--system-certs", "sync"]
        _system_certs_option.cache_clear()

    def test_uv_command_raises_when_not_found(self):
        """uv_command should raise RuntimeError when uv is not found."""
        with patch("SciQLop.components.workspaces.backend.uv.find_uv", return_value=None):
            with pytest.raises(RuntimeError, match="Could not find uv"):
                uv_command("sync")


class TestErrorDetail:
    def test_prefers_subprocess_stderr(self):
        import subprocess
        from SciQLop.components.workspaces.backend.uv import error_detail

        exc = subprocess.CalledProcessError(
            1, ["uv", "pip", "install"],
            stderr="error: TLS connect: certificate verify failed (proxy CA)",
        )
        detail = error_detail(exc)
        assert "certificate verify failed" in detail
        assert "returned non-zero exit status" not in detail

    def test_falls_back_to_str_when_no_stderr(self):
        from SciQLop.components.workspaces.backend.uv import error_detail

        assert "boom" in error_detail(RuntimeError("boom"))

    def test_ignores_empty_stderr(self):
        import subprocess
        from SciQLop.components.workspaces.backend.uv import error_detail

        exc = subprocess.CalledProcessError(1, ["uv"], stderr="")
        assert error_detail(exc).strip() != ""
