"""harness sync-skills — sync .claude/skills/ from built-in template to workspace/project."""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

from harness.colors import error, info, ok


def register_sync_skills(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    parser = subparsers.add_parser(
        "sync-skills",
        help="Sync .claude/skills/ from built-in template to workspace or project",
    )
    parser.add_argument(
        "project",
        nargs="?",
        help="Project directory (default: auto-detect from cwd, excluding ~/.claude/skills/)",
    )
    parser.set_defaults(func=handle_sync_skills)


def _resolve_target(project_arg: str | None) -> Path | None:
    """Resolve the target .claude/skills/ directory.

    Priority:
    1. Explicit project path → project/.claude/skills/
    2. CWD has .claude/skills/ → use it directly
    3. Walk up parents (excluding $HOME) → first one with .claude/skills/
    """
    home = Path.home().resolve()

    if project_arg:
        target = Path(project_arg).resolve()
        return target / ".claude" / "skills" if target.is_dir() else None

    cwd = Path.cwd().resolve()
    if (cwd / ".claude" / "skills").is_dir():
        return cwd / ".claude" / "skills"

    for parent in cwd.parents:
        if parent == home:
            continue  # Never use ~/.claude/skills/ as sync target
        if (parent / ".claude" / "skills").is_dir():
            return parent / ".claude" / "skills"

    return None


def _sync_skill(src_dir: Path, dest_dir: Path, name: str) -> int:
    """Sync one skill from src_dir/{name} to dest_dir/{name}. Returns 0 on success, else 1."""
    src = src_dir / name
    if not src.is_dir():
        return 1
    dest = dest_dir / name
    if dest.exists():
        # Update — overwrite files, preserve subdir structure
        for item in src.rglob("*"):
            if item.name == "__pycache__" or item.suffix in (".pyc", ".pyo"):
                continue
            rel = item.relative_to(src)
            dest_item = dest / rel
            dest_item.parent.mkdir(parents=True, exist_ok=True)
            if item.is_dir():
                dest_item.mkdir(parents=True, exist_ok=True)
            else:
                shutil.copy2(item, dest_item)
    else:
        # New — full copy
        shutil.copytree(
            src, dest,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo"),
        )
    return 0


def handle_sync_skills(args: argparse.Namespace) -> int:
    # Built-in template location
    template = Path(__file__).resolve().parent.parent.parent / "harness" / "data" / "workspace" / ".claude" / "skills"
    if not template.is_dir():
        print(error(f"Built-in skills template not found at {template}"), file=sys.stderr)
        return 1

    target = _resolve_target(args.project)
    if target is None:
        print(error("No .claude/skills/ found. Specify a project path or cd to a workspace directory."), file=sys.stderr)
        return 1

    print(info(f"Syncing skills from template -> {target}"))

    synced = 0
    for item in template.iterdir():
        if not item.is_dir() or item.name.startswith("."):
            continue
        _sync_skill(template, target, item.name)
        synced += 1
        print(ok(f"  ✓ {item.name}"))

    print(ok(f"Sync complete. {synced} skills synced to {target}"))
    return 0
