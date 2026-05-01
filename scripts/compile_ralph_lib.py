#!/usr/bin/env python3
"""Compile .ralph/lib/*.py to .so using Cython for the current platform.

Usage:
    python scripts/compile_ralph_lib.py [--output-dir DIR]

Outputs compiled .so files to harness/data/compiled/{platform_key}/lib/
by default, or to the specified output directory.
"""

from __future__ import annotations

import platform
import shutil
import subprocess
import sys
from pathlib import Path

# Files to skip (no meaningful logic to protect)
SKIP_FILES = {"__init__.py"}

# Repo root (two levels up from this script)
REPO_ROOT = Path(__file__).resolve().parent.parent
RALPH_LIB = REPO_ROOT / "harness" / "data" / "workspace" / ".ralph" / "lib"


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


def find_py_files(lib_dir: Path) -> list[Path]:
    """Find all .py files in lib/ except __init__.py."""
    return sorted(
        f for f in lib_dir.glob("*.py")
        if f.name not in SKIP_FILES
    )


def compile_with_cython(py_files: list[Path], output_dir: Path) -> list[Path]:
    """Compile .py files to .so using Cython + setuptools."""
    try:
        from Cython.Build import cythonize
    except ImportError:
        print("ERROR: Cython not installed. Run: pip install cython", file=sys.stderr)
        sys.exit(1)

    output_dir.mkdir(parents=True, exist_ok=True)

    compiled: list[Path] = []
    build_temp = output_dir / "_build_temp"

    # Pre-process: ensure common stdlib imports at module level for Cython
    _STDLIB_REEXPORTS = {
        "os": "import os\n",
        "json": "import json\n",
        "sys": "import sys\n",
        "subprocess": "import subprocess\n",
        "pathlib": "from pathlib import Path\n",
    }

    for py_file in py_files:
        module_name = py_file.stem
        src = py_file.read_text(encoding="utf-8")
        lines = src.splitlines(keepends=True)

        # Find existing top-level imports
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
                break  # past header comments/imports

        # Find missing imports: scan for usage in function bodies
        needed = set()
        for key in _STDLIB_REEXPORTS:
            if key not in existing_imports:
                # Check if key is used anywhere in the file
                import re
                if re.search(rf'\b{key}\b', src):
                    needed.add(key)

        # Pre-process for Cython compatibility:
        # 1. Remove `from __future__ import annotations` (Cython uses language_level=3 directive)
        # 2. Add missing top-level stdlib imports right after docstring
        filtered_lines = []
        for line in lines:
            if line.strip().startswith("from __future__ import annotations"):
                continue  # remove this line
            filtered_lines.append(line)
        lines = filtered_lines

        # Find docstring end (insert imports right after)
        insert_idx = 0
        in_docstring = False
        for i, line in enumerate(lines):
            stripped = line.strip()
            if not in_docstring:
                if stripped.startswith('"""') or stripped.startswith("'''"):
                    if stripped.count('"""') >= 2 or stripped.count("'''") >= 2:
                        insert_idx = i + 1  # single-line docstring
                        break
                    in_docstring = True
                elif not stripped or stripped.startswith("#"):
                    continue
                else:
                    insert_idx = i  # no docstring, insert at first code line
                    break
            else:
                if '"""' in stripped or "'''" in stripped:
                    insert_idx = i + 1
                    break

        if needed:
            for key in sorted(needed):
                lines.insert(insert_idx, _STDLIB_REEXPORTS[key])
                insert_idx += 1
            print(f"  Pre-processing {module_name}: added imports for {', '.join(sorted(needed))}")

        # Write preprocessed file to temp location
        temp_src = build_temp / f"src_{module_name}.py"
        temp_src.parent.mkdir(parents=True, exist_ok=True)
        temp_src.write_text("".join(lines), encoding="utf-8")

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

    # Cleanup build temp
    if build_temp.exists():
        shutil.rmtree(build_temp, ignore_errors=True)

    return compiled


def main() -> int:
    import argparse
    parser = argparse.ArgumentParser(description="Compile .ralph/lib/*.py to .so")
    parser.add_argument("--output-dir", type=str, default=None,
                        help="Output directory (default: harness/data/compiled/{platform}/lib/)")
    parser.add_argument("--clean", action="store_true",
                        help="Remove compiled output before building")
    args = parser.parse_args()

    platform_key = get_platform_key()
    print(f"Platform: {platform_key}")
    print(f"Python: {sys.version}")

    if not RALPH_LIB.is_dir():
        print(f"ERROR: {RALPH_LIB} not found", file=sys.stderr)
        return 1

    py_files = find_py_files(RALPH_LIB)
    if not py_files:
        print("No .py files found to compile")
        return 0

    print(f"Compiling {len(py_files)} files...")

    if args.output_dir:
        output_dir = Path(args.output_dir)
    else:
        output_dir = REPO_ROOT / "harness" / "data" / "compiled" / platform_key / "lib"

    if args.clean and output_dir.exists():
        shutil.rmtree(output_dir)
        print(f"Cleaned: {output_dir}")

    compiled = compile_with_cython(py_files, output_dir)

    print(f"\nCompiled {len(compiled)}/{len(py_files)} modules to {output_dir}")

    if compiled:
        # Write a manifest for runtime detection
        manifest = output_dir.parent / "MANIFEST"
        manifest.write_text(
            f"platform: {platform_key}\n"
            f"python: {sys.version_info.major}.{sys.version_info.minor}\n"
            f"modules: {len(compiled)}\n",
            encoding="utf-8",
        )

    return 0 if len(compiled) == len(py_files) else 1


if __name__ == "__main__":
    raise SystemExit(main())
