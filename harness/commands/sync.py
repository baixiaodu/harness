"""harness sync — sync .ralph/ templates to project .ralph/.

Two-phase sync:
1. Re-sync workspace .ralph/ from built-in package template (if template is newer)
2. Sync workspace .ralph/ -> project .ralph/ (safely handles symlinks)
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

from harness.colors import error, info, ok, warn
from harness.commands.common import resolve_project
from harness.commands.init import _get_builtin_template


def _get_template_version(template_dir: Path) -> str:
    """Read VERSION file from template dir, or return '0.0.0'."""
    ver_file = template_dir / "VERSION"
    if ver_file.exists():
        return ver_file.read_text(encoding="utf-8").strip()
    return "0.0.0"


def _safe_copy(src: Path, dst: Path) -> None:
    """Copy src to dst, safely handling dst symlinks.

    - If dst is a symlink, unlink it first (preserve the target)
    - Then copy src to dst (creating a real file/dir)
    """
    if dst.is_symlink():
        dst.unlink()
    if src.is_dir():
        shutil.copytree(
            src, dst,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo"),
            symlinks=False,
            dirs_exist_ok=False,
        )
    else:
        shutil.copy2(src, dst)


def _safe_symlink(src: Path, dst: Path) -> None:
    """Create a symlink from dst to src, safely removing existing dst first."""
    if dst.exists() or dst.is_symlink():
        if dst.is_symlink() and dst.resolve() == src.resolve():
            # Already a correct symlink
            return
        if dst.is_dir() and not dst.is_symlink():
            shutil.rmtree(dst)
        else:
            dst.unlink()
    # Use relative symlink for portability
    src_abs = src.resolve()
    dst_parent_abs = dst.parent.resolve()

    # Find common prefix and compute relative path
    dst_parts = list(dst_parent_abs.parts)
    src_parts = list(src_abs.parts)

    common_len = 0
    while (common_len < len(dst_parts) and
           common_len < len(src_parts) and
           dst_parts[common_len] == src_parts[common_len]):
        common_len += 1

    # Number of directories to go up from dst.parent to common ancestor
    levels_up = len(dst_parts) - common_len
    rel_parts = [".."] * levels_up + src_parts[common_len:]
    rel_path = Path(*rel_parts)

    dst.symlink_to(rel_path)


def _sync_ralph_dir(src: Path, dst: Path) -> list[str]:
    """Recursively sync files from src to dst, safely handles symlinks.

    SAFETY: always resolves symlinks before writing to avoid accidentally
    overwriting the symlink target (e.g., if dst/item is a symlink to src/item).

    Strategy for multi-project workspaces:
    - lib/: symlink to shared workspace .ralph/lib/ (versioned together)
    - prompts/: symlink to shared workspace .ralph/prompts/
    - Other .sh scripts: symlink (ralph.sh, ralph-state.sh, etc.)
    - State directories: real directories (logs/, archives/, phases/, etc.)
    """
    # Always symlinked (shared code/templates, no project state)
    ALWAYS_SYMLINK = {
        "lib",
        "prompts",
        "ralph.sh",
        "ralph-state.sh",
        "ralph-runner.sh",
        "ralph-loop-handlers.sh",
        "ralph-phases.sh",
        "ralph-overseer.sh",
        "ralph-watchdog.sh",
        "ralph-recovery.sh",
        "ralph-resume.sh",
        "wiki-lint.sh",
        "AGENTS.md",
        "CLAUDE.md",
        "VERSION",
        "constraints.yaml",
        "prompt.md",
        "prd.json.example",
    }

    synced: list[str] = []
    for item in src.iterdir():
        if item.name in ("__pycache__", ".DS_Store"):
            continue
        if item.suffix in (".pyc", ".pyo"):
            continue
        dest = dst / item.name

        # Use symlink for shared code/templates (not stateful items)
        if item.name in ALWAYS_SYMLINK:
            _safe_symlink(item, dest)
            synced.append(f"{item.name} (symlink)")
            continue

        # Safely remove existing file/symlink/directory for stateful items
        if dest.is_symlink() or dest.is_file():
            dest.unlink()
        elif dest.is_dir():
            shutil.rmtree(dest)
        # Copy from src to dest
        _safe_copy(item, dest)
        synced.append(item.name)
    return synced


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

    # Compare versions — simple string comparison works for semver
    if template_ver <= workspace_ver:
        return False

    print(info(f"Workspace .ralph/ version {workspace_ver} -> {template_ver}, updating..."))
    synced = _sync_ralph_dir(builtin, workspace_ralph)
    for name in synced:
        print(info(f"  .ralph/{name}"))
    print(ok("Workspace .ralph/ updated from built-in template."))
    return True


def register_sync(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    parser = subparsers.add_parser("sync", help="Sync .ralph/ templates to project .ralph/")
    parser.add_argument("project", nargs="?", help="Project name (default: from .env.harness or cwd)")
    parser.add_argument("--no-template-update", action="store_true",
                        help="Skip updating workspace .ralph/ from built-in template")
    parser.add_argument("--force-template", action="store_true",
                        help="Force workspace .ralph/ update even if versions match")
    parser.add_argument("--templates-only", action="store_true",
                        help="Only sync workspace .ralph/ from template, skip project sync")
    parser.set_defaults(func=handle_sync)


def handle_sync(args: argparse.Namespace) -> int:
    project, workspace = resolve_project(args.project)

    # Phase 1: Update workspace .ralph/ from built-in template (unless skipped)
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

    # If --templates-only, stop here
    if getattr(args, "templates_only", False):
        print(ok("Templates sync complete (--templates-only)."))
        return 0

    # Phase 2: Sync workspace .ralph/ -> project .ralph/
    templates = workspace / ".ralph"
    if not templates.is_dir():
        print(error(f"Workspace .ralph/ not found at {templates}"), file=sys.stderr)
        return 1

    target = project / ".ralph"
    if target.exists():
        print(info(f"Syncing {templates} -> {target}"))
        # Resolve target to real path if it's a symlink, to avoid
        # accidentally syncing to the symlink target (which is the source!)
        real_target = target.resolve() if target.is_symlink() else target
        synced = _sync_ralph_dir(templates, real_target)
        print(ok(f"Sync complete. {len(synced)} items updated."))
    else:
        print(info(f"Copying {templates} -> {target}"))
        shutil.copytree(templates, target, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo"))
        print(ok("Copy complete."))

    return 0
