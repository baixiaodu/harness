"""harness sync-skills — sync .claude/skills/ from built-in template to workspace."""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

from harness.colors import error, info, ok


def register_sync_skills(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    parser = subparsers.add_parser(
        "sync-skills", help="Sync .claude/skills/ from built-in template to workspace"
    )
    parser.set_defaults(func=handle_sync_skills)


def handle_sync_skills(args: argparse.Namespace) -> int:
    # Built-in template location (relative to this file's project)
    template = Path(__file__).resolve().parent.parent.parent / "harness" / "data" / "workspace" / ".claude" / "skills"
    if not template.is_dir():
        print(error(f"Built-in skills template not found at {template}"), file=sys.stderr)
        return 1

    # Resolve workspace root
    workspace = Path.cwd()
    # Walk up looking for workspace marker
    for parent in [workspace, *workspace.parents]:
        if (parent / ".claude" / "skills").is_dir():
            workspace = parent
            break
    else:
        print(error("No .claude/skills/ found in current or parent directories"), file=sys.stderr)
        return 1

    target = workspace / ".claude" / "skills"
    print(info(f"Syncing skills from template -> {target}"))

    synced = 0
    skipped = 0
    for item in template.iterdir():
        if not item.is_dir() or item.name.startswith("."):
            continue
        dest = target / item.name
        if dest.exists():
            # Update existing skill: copy SKILL.md + internals/ but preserve configs
            for src_item in item.rglob("*"):
                if src_item.name == "__pycache__" or src_item.suffix in (".pyc", ".pyo"):
                    continue
                rel = src_item.relative_to(item)
                dest_item = dest / rel
                dest_item.parent.mkdir(parents=True, exist_ok=True)
                if src_item.is_dir():
                    dest_item.mkdir(parents=True, exist_ok=True)
                else:
                    shutil.copy2(src_item, dest_item)
            synced += 1
            print(ok(f"  ✓ {item.name}"))
        else:
            # New skill — copy entire directory
            shutil.copytree(
                item, dest,
                ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo"),
            )
            synced += 1
            print(ok(f"  ✓ {item.name} (new)"))

    print(ok(f"Sync complete. {synced} skills synced."))
    return 0
