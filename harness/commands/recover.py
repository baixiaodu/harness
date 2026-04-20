"""harness recover — trigger recovery mode for current story."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from harness.colors import error, info
from harness.commands.common import resolve_project
from harness.discovery import find_templates_dir
from harness.executor import run_recover


def register_recover(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    parser = subparsers.add_parser("recover", help="Trigger recovery mode for current story")
    parser.add_argument("project", nargs="?", help="Project name (default: from .env.harness or cwd)")
    parser.set_defaults(func=handle_recover)


def handle_recover(args: argparse.Namespace) -> int:
    project, workspace = resolve_project(args.project)
    templates = find_templates_dir()
    if templates is None:
        print(error("Could not find .ralph/ templates directory."), file=sys.stderr)
        return 1

    runtime = templates

    print(info(f"Project:   {project}"))
    print(info(f"Workspace: {workspace}"))
    print()

    return run_recover(templates, runtime, project)
