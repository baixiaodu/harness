"""Compile utilities — platform detection, compiled artifact resolution, and runtime Cython compilation."""

from __future__ import annotations

import platform
import re
import shutil
import subprocess
import sys
import tempfile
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


# ---------------------------------------------------------------------------
# Runtime Cython compilation — compile .py → .so in the target workspace
# ---------------------------------------------------------------------------

# Modules with Pydantic BaseModel methods that need ClassVar fix
_PYDANTIC_MODULES = {"schemas"}


def _convert_relative_imports(lines: list[str]) -> list[str]:
    """Convert relative imports to absolute imports for standalone .so loading."""
    result = []
    for line in lines:
        m = re.match(r'^(\s*)from \.(\w+)\s+(import .+?)$', line)
        if m:
            indent, module, rest = m.groups()
            result.append(f'{indent}from {module} {rest}\n')
            continue
        m = re.match(r'^(\s*)from \.\s+(import .+?)$', line)
        if m:
            indent, rest = m.groups()
            result.append(f'{indent}{rest}\n')
            continue
        result.append(line)
    return result


def _ensure_stdlib_imports(lines: list[str], src: str) -> list[str]:
    """Add missing top-level stdlib imports for Cython compatibility."""
    _STDLIB_REEXPORTS = {
        "os": "import os\n",
        "json": "import json\n",
        "sys": "import sys\n",
        "subprocess": "import subprocess\n",
        "pathlib": "from pathlib import Path\n",
    }

    existing_imports = set()
    for line in lines:
        stripped = line.strip()
        if stripped.startswith(("import ", "from ")):
            for key in _STDLIB_REEXPORTS:
                if key in stripped:
                    existing_imports.add(key)
        elif not stripped or stripped.startswith("#") or stripped.startswith('"""') or stripped.startswith("'''"):
            continue
        else:
            break

    needed = {k for k in _STDLIB_REEXPORTS if k not in existing_imports and re.search(rf'\b{k}\b', src)}
    if not needed:
        return lines

    insert_idx = 0
    in_docstring = False
    for i, line in enumerate(lines):
        stripped = line.strip()
        if not in_docstring:
            if stripped.startswith('"""') or stripped.startswith("'''"):
                if stripped.count('"""') >= 2 or stripped.count("'''") >= 2:
                    insert_idx = i + 1
                    break
                in_docstring = True
            elif not stripped or stripped.startswith("#"):
                continue
            else:
                insert_idx = i
                break
        else:
            if '"""' in stripped or "'''" in stripped:
                insert_idx = i + 1
                break

    for key in sorted(needed):
        lines.insert(insert_idx, _STDLIB_REEXPORTS[key])
        insert_idx += 1
    return lines


def _fix_pydantic_methods(lines: list[str], module_name: str) -> None:
    """Add ClassVar annotations for instance methods in Pydantic BaseModel classes."""
    if module_name not in _PYDANTIC_MODULES:
        return

    classvar_imported = any('ClassVar' in line for line in lines)
    if not classvar_imported:
        for i, line in enumerate(lines):
            stripped = line.strip()
            if stripped.startswith('from typing import'):
                if stripped.endswith(')'):
                    lines[i] = line.rstrip().rstrip(')') + ', ClassVar)\n'
                else:
                    lines[i] = line.rstrip() + ', ClassVar\n'
                classvar_imported = True
                break
        if not classvar_imported:
            for i, line in enumerate(lines):
                stripped = line.strip()
                if stripped.startswith('from ') or stripped.startswith('import '):
                    lines.insert(i, 'from typing import ClassVar\n')
                    break

    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        if re.match(r'^class\s+\w+\(.*(?:BaseModel|AtomicModel)', stripped):
            class_indent = len(line) - len(line.lstrip())
            body_indent = class_indent + 4
            methods_to_annotate = []

            j = i + 1
            while j < len(lines):
                body_line = lines[j]
                body_stripped = body_line.strip()
                if (body_line.strip()
                        and not body_stripped.startswith('#')
                        and len(body_line) - len(body_line.lstrip()) <= class_indent
                        and not body_stripped.startswith('@')):
                    break
                if body_stripped.startswith('@classmethod') or body_stripped.startswith('@staticmethod'):
                    while j < len(lines) and not lines[j].strip().startswith('def '):
                        j += 1
                    j += 1
                    continue
                m = re.match(r'^(\s*)def\s+(\w+)\(self', body_line)
                if m:
                    method_name = m.group(2)
                    if not method_name.startswith('__'):
                        methods_to_annotate.append(method_name)
                j += 1

            if methods_to_annotate:
                insert_pos = i + 1
                indent = ' ' * body_indent
                for method_name in methods_to_annotate:
                    lines.insert(insert_pos, f'{indent}{method_name}: ClassVar\n')
                    insert_pos += 1
                i += len(methods_to_annotate)
        i += 1


def _preprocess_for_cython(py_file: Path) -> Path:
    """Preprocess a .py file for Cython compilation. Returns temp file path."""
    src = py_file.read_text(encoding="utf-8")
    lines = src.splitlines(keepends=True)

    module_name = py_file.stem

    lines = [l for l in lines if not l.strip().startswith("from __future__ import annotations")]
    lines = _convert_relative_imports(lines)
    lines = _ensure_stdlib_imports(lines, src)
    _fix_pydantic_methods(lines, module_name)

    temp_dir = py_file.parent / "_preprocessed"
    temp_dir.mkdir(exist_ok=True)
    temp_file = temp_dir / py_file.name
    temp_file.write_text("".join(lines), encoding="utf-8")
    return temp_file


def _compile_single(src_py: Path, dst_dir: Path, build_temp: Path) -> Path | None:
    """Compile a single ``.py`` to ``.so`` in ``dst_dir``.

    Returns the compiled .so path on success, None on failure.
    """
    module_name = src_py.stem
    temp_src = _preprocess_for_cython(src_py)

    module_setup = (
        "import sys\n"
        "from setuptools import setup, Extension\n"
        "from Cython.Build import cythonize\n"
        "\n"
        "extensions = [\n"
        f'    Extension("{module_name}", ["{temp_src}"]),\n'
        "]\n"
        "\n"
        "setup(\n"
        f'    name="_ralph_{module_name}",\n'
        '    ext_modules=cythonize(extensions, compiler_directives={"language_level": "3", "binding": True}, annotate=False, force=True),\n'
        ")\n"
    )
    setup_path = build_temp / f"setup_{module_name}.py"
    setup_path.parent.mkdir(parents=True, exist_ok=True)
    setup_path.write_text(module_setup, encoding="utf-8")

    cmd = [
        sys.executable, str(setup_path),
        "build_ext", "--build-lib", str(dst_dir),
        "--build-temp", str(build_temp / module_name),
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)

    so_files = list(dst_dir.glob(f"{module_name}*.so")) + list(dst_dir.glob(f"{module_name}*.pyd"))
    if result.returncode == 0 and so_files:
        return so_files[0]

    for so in so_files:
        so.unlink(missing_ok=True)
    return None


def compile_module_at_runtime(src_py: Path, dst_dir: Path) -> Path | None:
    """Recompile a single module from ``.py`` source to ``.so`` for the current Python ABI.

    Used by ``__init__.py`` when a stale ``.so`` (wrong ABI) is detected at import time.
    Cleans up its own temp files.  Returns the new ``.so`` path on success, None on failure.
    """
    try:
        from Cython.Build import cythonize  # noqa: F401
        import setuptools  # noqa: F401
    except ImportError:
        return None

    build_temp = dst_dir / "_rebuild_temp"
    try:
        result = _compile_single(src_py, dst_dir, build_temp)
    finally:
        if build_temp.exists():
            shutil.rmtree(build_temp, ignore_errors=True)
        preprocessed_dir = dst_dir / "_preprocessed"
        if preprocessed_dir.exists():
            shutil.rmtree(preprocessed_dir, ignore_errors=True)
    return result


def compile_at_runtime(src_dir: Path, entry_points: set[str] | None = None) -> list[Path]:
    """Compile all .py files in ``src_dir`` to .so for the current Python ABI.

    Compilation is done *in-place*: .so files are written directly into
    ``src_dir``.  Source .py files are **kept** alongside .so so that
    ``__init__.py`` can recompile when the Python version changes.

    If Cython is not installed or compilation fails for any module, the
    original .py sources are used directly.

    Returns the list of successfully compiled .so paths.
    """
    try:
        from Cython.Build import cythonize  # noqa: F401
        import setuptools  # noqa: F401
    except ImportError:
        return []

    py_files = sorted(f for f in src_dir.glob("*.py") if f.name not in {"__init__.py"})
    if not py_files:
        return []

    compiled: list[Path] = []
    build_temp = src_dir / "_build_temp"

    for py_file in py_files:
        result = _compile_single(py_file, src_dir, build_temp)
        if result:
            compiled.append(result)

    # Cleanup temp files
    if build_temp.exists():
        shutil.rmtree(build_temp, ignore_errors=True)
    preprocessed_dir = src_dir / "_preprocessed"
    if preprocessed_dir.exists():
        shutil.rmtree(preprocessed_dir, ignore_errors=True)

    return compiled
