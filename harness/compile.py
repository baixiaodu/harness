"""Compile utilities — platform detection and compiled artifact resolution."""

from __future__ import annotations

import platform
import sys
from collections.abc import Iterator
from pathlib import Path

# Subdirectories under .ralph/ that participate in the Cython compile pipeline.
# Anything not listed here is deployed as plain source.
COMPILED_SUBDIRS: tuple[str, ...] = ("lib", "extensions")


def get_python_tag() -> str:
    """Return the CPython ABI tag for the current interpreter, e.g. 'cpython-313'.

    Compiled extension modules embed this tag in their filename
    (`<module>.cpython-313-darwin.so`). Python 3.13 cannot load a
    `cpython-314` module and vice versa — minor versions are not ABI-compatible.
    """
    return f"cpython-{sys.version_info.major}{sys.version_info.minor}"


def iter_compiled_artifacts(compiled_dir: Path) -> Iterator[Path]:
    """Yield .so/.pyd artifacts in `compiled_dir` matching the current Python ABI tag.

    Filters out files compiled for other Python minor versions, which the
    current interpreter cannot load.
    """
    py_tag = get_python_tag()
    yield from compiled_dir.glob(f"*.{py_tag}-*.so")
    yield from compiled_dir.glob(f"*.{py_tag}-*.pyd")


def get_platform_key() -> str:
    """Return a platform key like 'darwin-arm64', 'linux-x86_64'.

    Used to locate pre-compiled .so files in harness/data/compiled/{key}/.
    """
    system = platform.system().lower()
    machine = platform.machine().lower()

    if system == "darwin":
        system = "darwin"
    elif system == "linux":
        system = "linux"
    elif system == "windows":
        system = "windows"

    if machine in ("x86_64", "amd64"):
        machine = "x86_64"
    elif machine in ("arm64", "aarch64"):
        machine = "arm64" if system == "darwin" else "aarch64"

    return f"{system}-{machine}"


def get_compiled_subdir(name: str) -> Path | None:
    """Return ``harness/data/compiled/<platform>/<name>/`` when it holds ABI-compatible artifacts.

    Returns None when the directory does not exist or contains no .so/.pyd
    matching the current Python ABI tag. A None return signals callers to
    fall back to deploying .py source files for that subdir.
    """
    harness_pkg = Path(__file__).parent
    compiled_root = harness_pkg / "data" / "compiled"
    platform_key = get_platform_key()
    platform_dir = compiled_root / platform_key / name

    if not platform_dir.is_dir():
        return None

    if any(iter_compiled_artifacts(platform_dir)):
        return platform_dir

    return None


def get_compiled_lib_dir() -> Path | None:
    """Backward-compat alias for ``get_compiled_subdir('lib')``."""
    return get_compiled_subdir("lib")


def get_compiled_and_source_lists(
    compiled_dir: Path, source_dir: Path
) -> tuple[list[Path], list[Path]]:
    """Split source .py files into compiled (.so exists) and source-only lists.

    Only artifacts matching the current Python's ABI tag count as "compiled" — a
    cpython-314 .so on a 3.13 interpreter is unloadable, so its corresponding
    .py must still be deployed.

    Returns (compiled_sources, pure_sources):
    - compiled_sources: .py files that have a matching, ABI-compatible .so/.pyd
    - pure_sources: .py files without a compatible compiled counterpart
    """
    compiled_so_names: set[str] = set()
    for artifact in iter_compiled_artifacts(compiled_dir):
        compiled_so_names.add(artifact.stem.split(".")[0])  # cli.cpython-313-darwin -> cli

    compiled_sources: list[Path] = []
    pure_sources: list[Path] = []

    for py_file in sorted(source_dir.glob("*.py")):
        module_name = py_file.stem
        if module_name in compiled_so_names:
            compiled_sources.append(py_file)
        elif py_file.name == "__init__.py":
            pure_sources.append(py_file)
        else:
            pure_sources.append(py_file)

    return compiled_sources, pure_sources
