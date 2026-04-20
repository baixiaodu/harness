"""harness run — run the Ralph loop on a project."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from harness.colors import error, info
from harness.commands.common import resolve_project
from harness.discovery import find_templates_dir
from harness.executor import run_ralph


def register_run(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    parser = subparsers.add_parser("run", help="Run the Ralph loop")
    parser.add_argument("project", nargs="?", help="Project name (default: from .env.harness or cwd)")
    parser.add_argument("max_iterations", nargs="?", type=int, default=10, help="Max iterations (default: 10)")
    parser.add_argument("--tool", choices=["amp", "claude"], default="claude", help="AI tool (default: claude)")
    parser.add_argument("--manifest", type=Path, help="Multi-phase manifest JSON")
    parser.add_argument("--phase", type=int, help="Run specific phase only")
    parser.add_argument("--no-overseer", action="store_true", help="Don't launch overseer daemon")
    parser.set_defaults(func=handle_run)


def handle_run(args: argparse.Namespace) -> int:
    project, workspace = resolve_project(args.project)
    templates = find_templates_dir()
    if templates is None:
        print(error("Could not find .ralph/ templates directory."), file=sys.stderr)
        return 1

    runtime = templates  # Runtime dir is workspace's .ralph/

    print(info(f"Project:   {project}"))
    print(info(f"Workspace: {workspace}"))
    print(info(f"Tool:      {args.tool}"))
    print()

    return run_ralph(
        templates_dir=templates,
        runtime_dir=runtime,
        project_dir=project,
        tool=args.tool,
        max_iter=args.max_iterations,
        manifest=args.manifest,
        phase=args.phase,
        no_overseer=args.no_overseer,
    )
