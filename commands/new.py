"""harness new — create a new project in the workspace."""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

from harness.colors import error, info, ok, warn
from harness.discovery import find_workspace


def register_new(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    parser = subparsers.add_parser("new", help="Create a new project in the workspace")
    parser.add_argument("name", help="Project name")
    parser.add_argument("--template", default="nestjs-vue", help="Project template (default: nestjs-vue)")
    parser.set_defaults(func=handle_new)


def handle_new(args: argparse.Namespace) -> int:
    workspace = find_workspace()
    if workspace is None:
        print(error("Not inside a harness workspace. Run 'harness init' first."), file=sys.stderr)
        return 1

    projects_dir = workspace / "projects"
    projects_dir.mkdir(exist_ok=True)

    project_path = projects_dir / args.name
    if project_path.exists():
        print(error(f"Project '{args.name}' already exists at {project_path}"), file=sys.stderr)
        return 1

    template_path = workspace / "templates" / args.template
    if not template_path.is_dir():
        print(error(f"Template '{args.template}' not found at {template_path}"), file=sys.stderr)
        print(info(f"Available templates: {', '.join(p.name for p in (workspace / 'templates').iterdir() if p.is_dir()) or 'none'}"), file=sys.stderr)
        return 1

    print(info(f"Creating project '{args.name}' from template '{args.template}'"))

    # Copy template
    shutil.copytree(template_path, project_path)

    # Create project MEMORY.md
    memory_path = project_path / "MEMORY.md"
    if not memory_path.exists():
        memory_path.write_text(
            f"# {args.name} — Memory\n\n"
            "Learned decisions, lessons, and triage history for this project.\n\n",
            encoding="utf-8",
        )

    print(ok(f"Project '{args.name}' created at {project_path}"))
    print()
    print("Next steps:")
    print(f"  cd {project_path}")
    print(f"  harness run {args.name} 10    # Run Ralph loop")
    print()

    return 0
