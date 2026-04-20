"""Common utilities for project-scoped commands."""

from __future__ import annotations

import sys
from pathlib import Path

from harness.colors import error, info
from harness.discovery import find_project, find_workspace, get_default_project


def resolve_project(args_project: str = "") -> tuple[Path, Path | None]:
    """Resolve project path from explicit name or CWD context.

    Returns (project_path, workspace_path) or raises SystemExit on failure.
    """
    workspace = find_workspace()
    if workspace is None:
        print(error("Not inside a harness workspace. Run 'harness init' first."), file=sys.stderr)
        sys.exit(1)

    project_name = args_project
    if not project_name:
        # Try default from .env.harness
        project_name = get_default_project(workspace)

    project = find_project(name=project_name) if project_name else find_project()

    if project is None and project_name:
        print(error(f"Project '{project_name}' not found in {workspace / 'projects'}."), file=sys.stderr)
        projects_dir = workspace / "projects"
        if projects_dir.is_dir():
            available = ", ".join(p.name for p in projects_dir.iterdir() if p.is_dir()) or "none"
        else:
            available = "none (projects/ not initialized)"
        print(info(f"Available: {available}"), file=sys.stderr)
        sys.exit(1)

    if project is None:
        print(error("No project specified and could not infer from current directory."), file=sys.stderr)
        print(info("Usage: harness <command> <project>  or  set HARNESS_PROJECT_NAME in .env.harness"), file=sys.stderr)
        sys.exit(1)

    return project, workspace
