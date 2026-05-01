"""Tests for compile utilities."""

import platform
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

from harness.compile import (
    get_compiled_and_source_lists,
    get_compiled_lib_dir,
    get_platform_key,
    get_python_tag,
    iter_compiled_artifacts,
)


CURRENT_TAG = f"cpython-{sys.version_info.major}{sys.version_info.minor}"
OTHER_TAG = f"cpython-{sys.version_info.major}{sys.version_info.minor + 1}"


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
        """Returns the lib dir when a .so matching the current ABI tag is present."""
        platform_key = get_platform_key()
        lib_dir = tmp_path / "data" / "compiled" / platform_key / "lib"
        lib_dir.mkdir(parents=True)
        (lib_dir / f"cli.{CURRENT_TAG}-darwin.so").write_bytes(b"\x00")

        with patch("harness.compile.Path") as mock_path_cls:
            mock_path_cls.return_value.parent = tmp_path
            result = get_compiled_lib_dir()
            assert result == lib_dir

    def test_returns_none_when_only_other_python_version(self, tmp_path):
        """A platform-matching dir filled with foreign-ABI .so files must NOT match.

        This is the regression case: Python 3.13 must not adopt cpython-314 artifacts,
        because the import would fail with ModuleNotFoundError at runtime.
        """
        platform_key = get_platform_key()
        lib_dir = tmp_path / "data" / "compiled" / platform_key / "lib"
        lib_dir.mkdir(parents=True)
        (lib_dir / f"cli.{OTHER_TAG}-darwin.so").write_bytes(b"\x00")
        (lib_dir / f"project.{OTHER_TAG}-darwin.so").write_bytes(b"\x00")

        with patch("harness.compile.Path") as mock_path_cls:
            mock_path_cls.return_value.parent = tmp_path
            result = get_compiled_lib_dir()
            assert result is None


class TestGetPythonTag:
    def test_format(self):
        tag = get_python_tag()
        assert tag.startswith("cpython-")
        assert tag == f"cpython-{sys.version_info.major}{sys.version_info.minor}"


class TestIterCompiledArtifacts:
    def test_yields_only_current_version(self, tmp_path):
        (tmp_path / f"cli.{CURRENT_TAG}-darwin.so").write_bytes(b"\x00")
        (tmp_path / f"project.{CURRENT_TAG}-linux.so").write_bytes(b"\x00")
        (tmp_path / f"old.{OTHER_TAG}-darwin.so").write_bytes(b"\x00")
        (tmp_path / "stray.so").write_bytes(b"\x00")  # untagged — must be ignored

        names = sorted(p.name for p in iter_compiled_artifacts(tmp_path))
        assert f"cli.{CURRENT_TAG}-darwin.so" in names
        assert f"project.{CURRENT_TAG}-linux.so" in names
        assert all(OTHER_TAG not in n for n in names)
        assert "stray.so" not in names

    def test_includes_pyd(self, tmp_path):
        (tmp_path / f"cli.{CURRENT_TAG}-win_amd64.pyd").write_bytes(b"\x00")
        names = [p.name for p in iter_compiled_artifacts(tmp_path)]
        assert f"cli.{CURRENT_TAG}-win_amd64.pyd" in names


class TestGetCompiledAndSourceLists:
    def test_splits_correctly(self, tmp_path):
        # Create fake compiled dir with .so files matching the current ABI
        compiled_dir = tmp_path / "compiled"
        compiled_dir.mkdir()
        (compiled_dir / f"cli.{CURRENT_TAG}-darwin.so").write_bytes(b"\x00")
        (compiled_dir / f"project.{CURRENT_TAG}-darwin.so").write_bytes(b"\x00")
        (compiled_dir / f"schemas.{CURRENT_TAG}-darwin.so").write_bytes(b"\x00")

        # Create fake source dir with .py files
        source_dir = tmp_path / "source"
        source_dir.mkdir()
        (source_dir / "__init__.py").write_text("# init\n")
        (source_dir / "cli.py").write_text("# cli\n")
        (source_dir / "project.py").write_text("# project\n")
        (source_dir / "schemas.py").write_text("# schemas\n")
        (source_dir / "resolve.sh").write_text("#!/bin/bash\n")

        compiled, pure = get_compiled_and_source_lists(compiled_dir, source_dir)

        # cli, project, schemas have .so → compiled
        compiled_names = [p.stem for p in compiled]
        assert "cli" in compiled_names
        assert "project" in compiled_names
        assert "schemas" in compiled_names

        # __init__.py is in pure (no .so for it)
        pure_names = [p.stem for p in pure]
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

    def test_other_python_so_treated_as_uncompiled(self, tmp_path):
        """A cpython-XYZ .so for a different Python version must NOT mark its .py as compiled.

        Regression: previously any .so in the dir made the .py "compiled" and the .py
        would not be deployed — leaving the runtime with no usable module.
        """
        compiled_dir = tmp_path / "compiled"
        compiled_dir.mkdir()
        (compiled_dir / f"cli.{OTHER_TAG}-darwin.so").write_bytes(b"\x00")

        source_dir = tmp_path / "source"
        source_dir.mkdir()
        (source_dir / "cli.py").write_text("# cli\n")

        compiled, pure = get_compiled_and_source_lists(compiled_dir, source_dir)
        assert [p.stem for p in compiled] == []
        assert [p.stem for p in pure] == ["cli"]
