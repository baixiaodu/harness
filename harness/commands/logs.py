"""harness logs — tail progress.txt."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from harness.colors import error, dim
from harness.commands.common import resolve_project
from harness.discovery import find_templates_dir


def register_logs(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    parser = subparsers.add_parser("logs", help="Tail progress.txt")
    parser.add_argument("project", nargs="?", help="Project name (default: from .env.harness or cwd)")
    parser.add_argument("-n", type=int, default=50, dest="lines", help="Number of lines (default: 50)")
    parser.add_argument("--follow", action="store_true", help="Follow like tail -f")
    parser.set_defaults(func=handle_logs)


def handle_logs(args: argparse.Namespace) -> int:
    project, workspace = resolve_project(args.project)
    templates = find_templates_dir()
    if templates is None:
        print(error("Could not find .ralph/ templates directory."), file=sys.stderr)
        return 1

    progress = templates / "progress.txt"
    if not progress.exists():
        print(error("No progress.txt found."), file=sys.stderr)
        return 1

    if args.follow:
        import subprocess
        proc = subprocess.run(["tail", "-f", str(progress)])
        return proc.returncode

    try:
        lines = progress.read_text(encoding="utf-8").splitlines()
        tail = lines[-args.lines:] if len(lines) > args.lines else lines
        for line in tail:
            print(line)
        if len(lines) > args.lines:
            print(dim(f"... {len(lines) - args.lines} earlier lines omitted"))
    except Exception as e:
        print(error(f"Failed to read logs: {e}"), file=sys.stderr)
        return 1

    return 0
