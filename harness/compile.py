"""Compile utilities — platform detection and compiled artifact resolution."""

from __future__ import annotations

import platform
import sys
from pathlib import Path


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


def get_compiled_lib_dir() -> Path | None:
    """Return the pre-compiled .ralph/lib/ directory for the current platform.

    Returns None if no compiled artifacts exist for this platform.
    """
    harness_pkg = Path(__file__).parent
    compiled_root = harness_pkg / "data" / "compiled"
    platform_key = get_platform_key()
    platform_dir = compiled_root / platform_key / "lib"

    if platform_dir.is_dir():
        so_files = list(platform_dir.glob("*.so")) + list(platform_dir.glob("*.pyd"))
        if so_files:
            return platform_dir

    return None


def get_pydantic_fallback_modules() -> set[str]:
    """Modules that should stay as .py due to Pydantic compatibility issues."""
    return {"schemas", "state"}


def get_compiled_and_source_lists(
    compiled_dir: Path, source_dir: Path
) -> tuple[list[Path], list[Path]]:
    """Split source .py files into compiled (.so exists) and source-only lists.

    Returns (compiled_sources, pure_sources):
    - compiled_sources: .py files that have a matching .so/.pyd in compiled_dir
    - pure_sources: .py files without a compiled counterpart (copy as-is)
    """
    fallback = get_pydantic_fallback_modules()
    compiled_so_names: set[str] = set()
    for so in compiled_dir.glob("*.so"):
        compiled_so_names.add(so.stem.split(".")[0])  # cli.cpython-314-darwin -> cli
    for pyd in compiled_dir.glob("*.pyd"):
        compiled_so_names.add(pyd.stem.split(".")[0])

    compiled_sources: list[Path] = []
    pure_sources: list[Path] = []

    for py_file in sorted(source_dir.glob("*.py")):
        if py_file.name == "__init__.py":
            pure_sources.append(py_file)
            continue

        module_name = py_file.stem
        if module_name in fallback:
            pure_sources.append(py_file)
        elif module_name in compiled_so_names:
            compiled_sources.append(py_file)
        else:
            pure_sources.append(py_file)

    return compiled_sources, pure_sources
