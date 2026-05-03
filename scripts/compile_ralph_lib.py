#!/usr/bin/env python3
"""Compile every .py file under .ralph/ to .so using Cython for the current platform.

Usage:
    python scripts/compile_ralph_lib.py [--output-dir DIR]

Walks .ralph/ recursively and compiles each non-__init__ .py file. Output mirrors
the source layout under harness/data/compiled/{platform_key}/<relpath>/.
"""

from __future__ import annotations

import platform
import re
import shutil
import subprocess
import sys
from pathlib import Path

# Files to skip (no meaningful logic to protect)
SKIP_FILES = {"__init__.py"}

# Directory parts that should never be walked into
SKIP_DIR_PARTS = {"__pycache__", "_preprocessed", "_build_temp"}

# Modules with Pydantic BaseModel methods that need ClassVar fix
PYDANTIC_MODULES = {"schemas"}

# Repo root (two levels up from this script)
REPO_ROOT = Path(__file__).resolve().parent.parent
RALPH_DIR = REPO_ROOT / "harness" / "data" / "workspace" / ".ralph"


def get_platform_key() -> str:
    system = platform.system().lower()
    machine = platform.machine().lower()
    # Normalize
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


def find_py_files(src_dir: Path) -> list[Path]:
    """Find compilable .py files directly under ``src_dir`` (non-recursive)."""
    return sorted(
        f for f in src_dir.glob("*.py")
        if f.name not in SKIP_FILES
    )


def find_compile_subdirs(ralph_dir: Path) -> list[Path]:
    """Walk ``ralph_dir`` and return every subdir that holds a compilable .py file."""
    subdirs: set[Path] = set()
    for py_file in ralph_dir.rglob("*.py"):
        if py_file.name in SKIP_FILES:
            continue
        rel_parts = py_file.relative_to(ralph_dir).parts
        if any(part in SKIP_DIR_PARTS for part in rel_parts):
            continue
        subdirs.add(py_file.parent)
    return sorted(subdirs)


def _convert_relative_imports(lines: list[str]) -> list[str]:
    """Convert relative imports to absolute imports for standalone .so loading."""
    result = []
    for line in lines:
        # from .module import name  →  from module import name (preserving indent)
        m = re.match(r'^(\s*)from \.(\w+)\s+(import .+?)$', line)
        if m:
            indent, module, rest = m.groups()
            result.append(f'{indent}from {module} {rest}\n')
            continue
        # from . import module  →  import module (preserving indent)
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

    needed = set()
    for key in _STDLIB_REEXPORTS:
        if key not in existing_imports and re.search(rf'\b{key}\b', src):
            needed.add(key)

    if not needed:
        return lines

    # Find insert position (after docstring)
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
    """Add ClassVar annotations for instance methods in Pydantic BaseModel classes.

    Cython compiles methods to cython_function_or_method which Pydantic doesn't
    recognize as callable — it treats them as unannotated fields. Adding ClassVar
    annotations tells Pydantic to skip them.
    """
    if module_name not in PYDANTIC_MODULES:
        return

    # Ensure ClassVar is imported
    classvar_imported = any('ClassVar' in line for line in lines)
    if not classvar_imported:
        for i, line in enumerate(lines):
            stripped = line.strip()
            if stripped.startswith('from typing import'):
                # Add ClassVar to existing typing import
                if stripped.endswith(')'):
                    lines[i] = line.rstrip().rstrip(')') + ', ClassVar)\n'
                else:
                    lines[i] = line.rstrip() + ', ClassVar\n'
                classvar_imported = True
                break
        if not classvar_imported:
            # Insert after docstring / before first code
            for i, line in enumerate(lines):
                stripped = line.strip()
                if stripped.startswith('from ') or stripped.startswith('import '):
                    lines.insert(i, 'from typing import ClassVar\n')
                    break

    # Find BaseModel/AtomicModel classes and annotate instance methods
    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()

        # Match class inheriting from BaseModel or AtomicModel
        if re.match(r'^class\s+\w+\(.*(?:BaseModel|AtomicModel)', stripped):
            class_indent = len(line) - len(line.lstrip())
            body_indent = class_indent + 4
            methods_to_annotate = []

            j = i + 1
            while j < len(lines):
                body_line = lines[j]
                body_stripped = body_line.strip()

                # Exit class body
                if (body_line.strip()
                        and not body_stripped.startswith('#')
                        and len(body_line) - len(body_line.lstrip()) <= class_indent
                        and not body_stripped.startswith('@')):
                    break

                # Skip classmethod/staticmethod
                if body_stripped.startswith('@classmethod') or body_stripped.startswith('@staticmethod'):
                    # Skip to def line
                    while j < len(lines) and not lines[j].strip().startswith('def '):
                        j += 1
                    j += 1
                    continue

                # Detect instance methods (def method_name(self, ...))
                m = re.match(r'^(\s*)def\s+(\w+)\(self', body_line)
                if m:
                    method_name = m.group(2)
                    # Skip dunder methods
                    if not method_name.startswith('__'):
                        methods_to_annotate.append(method_name)

                j += 1

            # Insert ClassVar annotations at class body start
            if methods_to_annotate:
                insert_pos = i + 1
                indent = ' ' * body_indent
                for method_name in methods_to_annotate:
                    lines.insert(insert_pos, f'{indent}{method_name}: ClassVar\n')
                    insert_pos += 1
                # Adjust i for inserted lines
                i += len(methods_to_annotate)

        i += 1


def preprocess_for_cython(py_file: Path) -> Path:
    """Preprocess a .py file for Cython compilation. Returns temp file path."""
    src = py_file.read_text(encoding="utf-8")
    lines = src.splitlines(keepends=True)

    module_name = py_file.stem

    # 1. Remove `from __future__ import annotations`
    lines = [l for l in lines if not l.strip().startswith("from __future__ import annotations")]

    # 2. Convert relative imports to absolute imports
    lines = _convert_relative_imports(lines)

    # 3. Add missing stdlib imports
    lines = _ensure_stdlib_imports(lines, src)

    # 4. Fix Pydantic BaseModel methods with ClassVar annotations
    _fix_pydantic_methods(lines, module_name)

    # Write preprocessed file
    temp_dir = py_file.parent / "_preprocessed"
    temp_dir.mkdir(exist_ok=True)
    temp_file = temp_dir / py_file.name
    temp_file.write_text("".join(lines), encoding="utf-8")
    return temp_file


def compile_with_cython(py_files: list[Path], output_dir: Path, src_dir: Path) -> list[Path]:
    """Compile .py files to .so using Cython + setuptools.

    ``src_dir`` is the directory holding the source .py files; its
    ``_preprocessed/`` scratch dir is removed at the end.
    """
    try:
        from Cython.Build import cythonize
    except ImportError:
        print("ERROR: Cython not installed. Run: pip install cython", file=sys.stderr)
        sys.exit(1)

    output_dir.mkdir(parents=True, exist_ok=True)
    compiled: list[Path] = []
    build_temp = output_dir / "_build_temp"

    for py_file in py_files:
        module_name = py_file.stem
        print(f"  Preprocessing {module_name}...")

        temp_src = preprocess_for_cython(py_file)

        # Write per-module setup.py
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

        # Build
        cmd = [
            sys.executable, str(setup_path),
            "build_ext", "--build-lib", str(output_dir),
            "--build-temp", str(build_temp / module_name),
        ]
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode != 0:
            print(f"  FAIL: {module_name}: {result.stderr.strip()}", file=sys.stderr)
            continue

        # Find the compiled .so/.pyd
        so_files = list(output_dir.glob(f"{module_name}*.so")) + \
                   list(output_dir.glob(f"{module_name}*.pyd"))
        if so_files:
            compiled.append(so_files[0])
            print(f"  OK: {module_name} -> {so_files[0].name}")
        else:
            print(f"  WARN: {module_name} compiled but no .so found")

    # Cleanup
    if build_temp.exists():
        shutil.rmtree(build_temp, ignore_errors=True)
    preprocessed_dir = src_dir / "_preprocessed"
    if preprocessed_dir.exists():
        shutil.rmtree(preprocessed_dir, ignore_errors=True)

    return compiled


def main() -> int:
    import argparse
    parser = argparse.ArgumentParser(description="Compile .ralph/**/*.py to .so")
    parser.add_argument("--output-dir", type=str, default=None,
                        help="Output base directory (default: harness/data/compiled/{platform}/)")
    parser.add_argument("--clean", action="store_true",
                        help="Remove compiled output before building")
    args = parser.parse_args()

    platform_key = get_platform_key()
    print(f"Platform: {platform_key}")
    print(f"Python: {sys.version}")

    if not RALPH_DIR.is_dir():
        print(f"ERROR: {RALPH_DIR} not found", file=sys.stderr)
        return 1

    subdirs = find_compile_subdirs(RALPH_DIR)
    if not subdirs:
        print("No .py files found to compile")
        return 0

    if args.output_dir:
        base_output = Path(args.output_dir)
    else:
        base_output = REPO_ROOT / "harness" / "data" / "compiled" / platform_key

    if args.clean and base_output.exists():
        shutil.rmtree(base_output)
        print(f"Cleaned: {base_output}")

    total_compiled = 0
    total_files = 0
    for src_dir in subdirs:
        py_files = find_py_files(src_dir)
        if not py_files:
            continue
        rel = src_dir.relative_to(RALPH_DIR)
        out_dir = base_output if rel == Path(".") else base_output / rel
        print(f"\n=== Compiling {rel}/ ({len(py_files)} files) ===")
        compiled = compile_with_cython(py_files, out_dir, src_dir)
        total_compiled += len(compiled)
        total_files += len(py_files)

    print(f"\nCompiled {total_compiled}/{total_files} modules to {base_output}")

    if total_compiled:
        manifest = base_output / "MANIFEST"
        manifest.write_text(
            f"platform: {platform_key}\n"
            f"python: {sys.version_info.major}.{sys.version_info.minor}\n"
            f"modules: {total_compiled}\n",
            encoding="utf-8",
        )

    return 0 if total_compiled == total_files else 1


if __name__ == "__main__":
    raise SystemExit(main())
