"""harness bootstrap — self-healing infrastructure check."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from harness.colors import error, info
from harness.commands.common import resolve_project
from harness.discovery import find_templates_dir
from harness.executor import run_bootstrap


def register_bootstrap(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    parser = subparsers.add_parser("bootstrap", help="Self-healing infrastructure check")
    parser.add_argument("project", nargs="?", help="Project name (default: from .env.harness or cwd)")
    parser.set_defaults(func=handle_bootstrap)


def handle_bootstrap(args: argparse.Namespace) -> int:
    project, workspace = resolve_project(args.project)
    templates = find_templates_dir()
    if templates is None:
        print(error("Could not find .ralph/ templates directory."), file=sys.stderr)
        return 1

    runtime = templates

    print(info(f"Project:   {project}"))
    print(info(f"Workspace: {workspace}"))
    print()

    return run_bootstrap(templates, runtime, project)
