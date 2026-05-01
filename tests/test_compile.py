"""Tests for compile utilities."""

import platform
from pathlib import Path
from unittest.mock import patch

import pytest

from harness.compile import (
    get_compiled_and_source_lists,
    get_compiled_lib_dir,
    get_pydantic_fallback_modules,
    get_platform_key,
)


class TestPlatformKey:
    def test_returns_string(self):
        key = get_platform_key()
        assert isinstance(key, str)
        assert "-" in key

    @patch("harness.compile.platform.system", return_value="Darwin")
    @patch("harness.compile.platform.machine", return_value="arm64")
    def test_darwin_arm64(self, mock_machine, mock_system):
        assert get_platform_key() == "darwin-arm64"

    @patch("harness.compile.platform.system", return_value="Linux")
    @patch("harness.compile.platform.machine", return_value="x86_64")
    def test_linux_x86_64(self, mock_machine, mock_system):
        assert get_platform_key() == "linux-x86_64"

    @patch("harness.compile.platform.system", return_value="Windows")
    @patch("harness.compile.platform.machine", return_value="AMD64")
    def test_windows_amd64(self, mock_machine, mock_system):
        assert get_platform_key() == "windows-x86_64"

    @patch("harness.compile.platform.system", return_value="Linux")
    @patch("harness.compile.platform.machine", return_value="aarch64")
    def test_linux_aarch64(self, mock_machine, mock_system):
        assert get_platform_key() == "linux-aarch64"


class TestGetCompiledLibDir:
    def test_returns_none_or_path(self):
        """get_compiled_lib_dir returns None or a Path — no crash."""
        result = get_compiled_lib_dir()
        assert result is None or isinstance(result, Path)

    def test_returns_none_for_nonexistent(self, tmp_path):
        """With a fake harness package that has no compiled/ dir."""
        with patch("harness.compile.Path") as mock_path_cls:
            # Path(__file__).parent → tmp_path
            mock_path_cls.return_value.parent = tmp_path
            result = get_compiled_lib_dir()
            assert result is None

    def test_returns_path_when_so_exists(self, tmp_path):
        """Returns the lib dir when .so files are present."""
        platform_key = get_platform_key()
        lib_dir = tmp_path / "data" / "compiled" / platform_key / "lib"
        lib_dir.mkdir(parents=True)
        (lib_dir / "cli.cpython-314-darwin.so").write_bytes(b"\x00")

        with patch("harness.compile.Path") as mock_path_cls:
            mock_path_cls.return_value.parent = tmp_path
            result = get_compiled_lib_dir()
            assert result == lib_dir


class TestPydanticFallback:
    def test_fallback_modules(self):
        fallback = get_pydantic_fallback_modules()
        assert "schemas" in fallback
        assert "state" in fallback

    def test_fallback_is_set(self):
        fallback = get_pydantic_fallback_modules()
        assert isinstance(fallback, set)


class TestGetCompiledAndSourceLists:
    def test_splits_correctly(self, tmp_path):
        # Create fake compiled dir with .so files
        compiled_dir = tmp_path / "compiled"
        compiled_dir.mkdir()
        (compiled_dir / "cli.cpython-314-darwin.so").write_bytes(b"\x00")
        (compiled_dir / "project.cpython-314-darwin.so").write_bytes(b"\x00")
        (compiled_dir / "schemas.cpython-314-darwin.so").write_bytes(b"\x00")

        # Create fake source dir with .py files
        source_dir = tmp_path / "source"
        source_dir.mkdir()
        (source_dir / "__init__.py").write_text("# init\n")
        (source_dir / "cli.py").write_text("# cli\n")
        (source_dir / "project.py").write_text("# project\n")
        (source_dir / "schemas.py").write_text("# schemas\n")
        (source_dir / "resolve.sh").write_text("#!/bin/bash\n")

        compiled, pure = get_compiled_and_source_lists(compiled_dir, source_dir)

        # cli and project have .so → compiled
        compiled_names = [p.stem for p in compiled]
        assert "cli" in compiled_names
        assert "project" in compiled_names

        # schemas is in pydantic fallback → pure
        pure_names = [p.stem for p in pure]
        assert "schemas" in pure_names
        assert "__init__" in pure_names

        # Non-.py files are not in either list
        assert not any(p.suffix == ".sh" for p in compiled + pure)

    def test_no_compiled_dir(self, tmp_path):
        compiled_dir = tmp_path / "empty_compiled"
        compiled_dir.mkdir()

        source_dir = tmp_path / "source"
        source_dir.mkdir()
        (source_dir / "cli.py").write_text("# cli\n")

        compiled, pure = get_compiled_and_source_lists(compiled_dir, source_dir)
        assert len(compiled) == 0
        assert len(pure) == 1
