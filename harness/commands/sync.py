"""harness sync — sync .ralph/ templates to project .ralph/."""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

from harness.colors import error, info, ok, warn
from harness.commands.common import resolve_project


def register_sync(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    parser = subparsers.add_parser("sync", help="Sync .ralph/ templates to project .ralph/")
    parser.add_argument("project", nargs="?", help="Project name (default: from .env.harness or cwd)")
    parser.set_defaults(func=handle_sync)


def handle_sync(args: argparse.Namespace) -> int:
    project, workspace = resolve_project(args.project)
    templates = workspace / ".ralph"
    if not templates.is_dir():
        print(error(f"Workspace .ralph/ not found at {templates}"), file=sys.stderr)
        return 1

    target = project / ".ralph"
    if target.exists():
        print(info(f"Syncing {templates} -> {target}"))
        for item in templates.iterdir():
            if item.name == '__pycache__':
                continue
            dest = target / item.name
            if item.is_dir():
                if dest.exists():
                    shutil.rmtree(dest)
                shutil.copytree(item, dest, ignore=shutil.ignore_patterns('__pycache__', '*.pyc', '*.pyo'))
            else:
                shutil.copy2(item, dest)
        print(ok("Sync complete."))
    else:
        print(info(f"Copying {templates} -> {target}"))
        shutil.copytree(templates, target, ignore=shutil.ignore_patterns('__pycache__', '*.pyc', '*.pyo'))
        print(ok("Copy complete."))

    return 0
