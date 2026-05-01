"""harness sync — sync workspace .ralph/ templates from built-in package.

Single-phase sync only (workspace-level). Project-level .ralph/ no longer
exists — runtime state lives in workspace/.ralph/projects/<name>/.
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

from harness.colors import error, info, ok, warn
from harness.commands.common import resolve_project
from harness.commands.init import _get_builtin_template
from harness.compile import get_compiled_and_source_lists, get_compiled_lib_dir


def _get_template_version(template_dir: Path) -> str:
    """Read VERSION file from template dir, or return '0.0.0'."""
    ver_file = template_dir / "VERSION"
    if ver_file.exists():
        return ver_file.read_text(encoding="utf-8").strip()
    return "0.0.0"


def _safe_copy(src: Path, dst: Path) -> None:
    """Copy src to dst, safely handling dst symlinks."""
    if dst.is_symlink():
        dst.unlink()
    if src.is_dir():
        shutil.copytree(
            src, dst,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo"),
            symlinks=False,
            dirs_exist_ok=True,
        )
    else:
        shutil.copy2(src, dst)


def _sync_ralph_dir(src: Path, dst: Path) -> list[str]:
    """Sync files from src to dst, skipping projects/ subdirectory."""
    synced: list[str] = []
    for item in src.iterdir():
        if item.name in ("__pycache__", ".DS_Store", "projects"):
            continue
        if item.suffix in (".pyc", ".pyo"):
            continue
        dest = dst / item.name

        if dest.is_symlink() or dest.is_file():
            dest.unlink()
        elif dest.is_dir():
            shutil.rmtree(dest)

        # Use compiled .so for lib/ when available
        if item.name == "lib" and item.is_dir():
            _copy_lib_compiled(item, dest)
        else:
            _safe_copy(item, dest)
        synced.append(item.name)
    return synced


def _copy_lib_compiled(src: Path, dst: Path) -> None:
    """Copy .ralph/lib/ using pre-compiled .so files when available.

    For modules with compiled .so: copy .so only (no .py source).
    For modules without .so (Pydantic fallback): copy .py as-is.
    """
    compiled_dir = get_compiled_lib_dir()
    dst.mkdir(parents=True, exist_ok=True)

    if compiled_dir is None:
        # No compiled artifacts — fall back to .py sources
        shutil.copytree(
            src, dst,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo"),
            symlinks=False,
            dirs_exist_ok=True,
        )
        print(warn("No pre-compiled .so found — deploying .py sources"))
        return

    compiled_sources, pure_sources = get_compiled_and_source_lists(compiled_dir, src)

    # Copy compiled .so files
    for so_file in compiled_dir.glob("*.so"):
        shutil.copy2(so_file, dst / so_file.name)
    for pyd_file in compiled_dir.glob("*.pyd"):
        shutil.copy2(pyd_file, dst / pyd_file.name)

    # Copy .py source files (fallback modules + __init__.py + non-Python files)
    for py_file in pure_sources:
        shutil.copy2(py_file, dst / py_file.name)

    # Copy non-Python files (e.g. resolve.sh)
    for item in src.iterdir():
        if item.suffix not in (".py", ".pyc", ".pyo") and not item.is_dir():
            shutil.copy2(item, dst / item.name)

    so_count = len(list(dst.glob("*.so"))) + len(list(dst.glob("*.pyd")))
    py_count = len(list(dst.glob("*.py")))
    print(info(f"  lib/: {so_count} compiled .so + {py_count} .py fallback"))


def _update_workspace_ralph(workspace: Path) -> bool:
    """Re-sync workspace .ralph/ from built-in template if template is newer.

    Returns True if the workspace was updated, False otherwise.
    """
    try:
        builtin = _get_builtin_template() / ".ralph"
    except RuntimeError:
        return False

    if not builtin.is_dir():
        return False

    workspace_ralph = workspace / ".ralph"
    if not workspace_ralph.is_dir():
        return False

    template_ver = _get_template_version(builtin)
    workspace_ver = _get_template_version(workspace_ralph)

    if template_ver <= workspace_ver:
        return False

    print(info(f"Workspace .ralph/ version {workspace_ver} -> {template_ver}, updating..."))
    synced = _sync_ralph_dir(builtin, workspace_ralph)
    for name in synced:
        print(info(f"  .ralph/{name}"))
    print(ok("Workspace .ralph/ updated from built-in template."))
    return True


def register_sync(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    parser = subparsers.add_parser("sync", help="Sync workspace .ralph/ templates from built-in package")
    parser.add_argument("project", nargs="?", help="Project name (for context, not used for sync)")
    parser.add_argument("--no-template-update", action="store_true",
                        help="Skip updating workspace .ralph/ from built-in template")
    parser.add_argument("--force-template", action="store_true",
                        help="Force workspace .ralph/ update even if versions match")
    parser.set_defaults(func=handle_sync)


def handle_sync(args: argparse.Namespace) -> int:
    project, workspace = resolve_project(args.project)

    # Update workspace .ralph/ from built-in template (unless skipped)
    if not getattr(args, "no_template_update", False):
        updated = _update_workspace_ralph(workspace)
        if getattr(args, "force_template", False) and not updated:
            try:
                builtin = _get_builtin_template() / ".ralph"
                if builtin.is_dir():
                    print(info("Force-updating workspace .ralph/ from built-in template..."))
                    _sync_ralph_dir(builtin, workspace / ".ralph")
                    print(ok("Workspace .ralph/ force-updated."))
            except RuntimeError:
                pass
    else:
        print(info("Skipping template update (--no-template-update)"))

    return 0
