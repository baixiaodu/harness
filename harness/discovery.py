"""Auto-discovery of workspace, projects, templates, and runtime dirs.

Honours these environment variables for explicit path resolution:
    HARNESS_WORKSPACE  — Absolute path to workspace root (bypasses directory walk)
    HARNESS_PROJECTS_DIR — Absolute path to projects directory (default: <workspace>/projects)
"""

from __future__ import annotations

import os
from pathlib import Path


def _env_workspace() -> Path | None:
    """If HARNESS_WORKSPACE is set and exists, return it."""
    val = os.environ.get("HARNESS_WORKSPACE")
    if val:
        p = Path(val).resolve()
        if p.is_dir():
            return p
    return None


def _env_projects_dir(workspace: Path | None = None) -> Path | None:
    """If HARNESS_PROJECTS_DIR is set and exists, return it."""
    val = os.environ.get("HARNESS_PROJECTS_DIR")
    if val:
        p = Path(val).resolve()
        if p.is_dir():
            return p
    if workspace:
        p = workspace / "projects"
        if p.is_dir():
            return p
    return None


def find_workspace(cwd: Path | None = None) -> Path | None:
    """Walk up from cwd looking for a harness workspace (.ralph/ + IDENTITY.md).

    If HARNESS_WORKSPACE is set, returns that directly (no walk).
    """
    explicit = _env_workspace()
    if explicit is not None:
        return explicit

    start = cwd or Path.cwd()
    for _ in range(6):
        ralph = start / ".ralph"
        if ralph.is_dir() and (ralph / "ralph-state.sh").is_file() and (start / "IDENTITY.md").is_file():
            return start
        start = start.parent
    return None


def find_templates_dir(cwd: Path | None = None) -> Path | None:
    """Walk up from cwd looking for .ralph/ containing ralph-state.sh and lib/cli.py.

    If HARNESS_WORKSPACE is set, uses workspace/.ralph/ directly.
    """
    explicit = _env_workspace()
    if explicit is not None:
        candidate = explicit / ".ralph"
        if candidate.is_dir() and (candidate / "ralph-state.sh").is_file():
            return candidate

    start = cwd or Path.cwd()
    for _ in range(6):
        ralph = start / ".ralph"
        if ralph.is_dir() and (ralph / "ralph-state.sh").is_file() and (ralph / "lib" / "cli.py").is_file():
            return ralph
        start = start.parent
    # Fallback: first .ralph/ with ralph-state.sh
    start = cwd or Path.cwd()
    for _ in range(6):
        ralph = start / ".ralph"
        if ralph.is_dir() and (ralph / "ralph-state.sh").is_file():
            return ralph
        start = start.parent
    return None


def find_runtime_dir(cwd: Path | None = None, project_name: str = "") -> Path | None:
    """Look for runtime dir containing prd.json.

    Runtime state lives in workspace/.ralph/projects/<name>/.
    If project_name is given, look there directly. Otherwise infer from cwd.
    """
    start = cwd or Path.cwd()

    # If project_name provided, look in workspace/.ralph/projects/<name>/
    if project_name:
        # Walk up to find workspace root
        for _ in range(6):
            ralph = start / ".ralph"
            if ralph.is_dir() and (ralph / "ralph-state.sh").is_file():
                candidate = ralph / "projects" / project_name
                if candidate.is_dir() and (candidate / "prd.json").is_file():
                    return candidate
                return candidate  # Return even without prd.json — caller will create
            start = start.parent
        return None

    # No project_name — walk up to find workspace, then scan projects/
    up = start
    for _ in range(6):
        ralph = up / ".ralph"
        if ralph.is_dir() and (ralph / "ralph-state.sh").is_file():
            projects_dir = ralph / "projects"
            if projects_dir.is_dir():
                # Try to match cwd path to a project
                workspace_root = up
                projects_parent = workspace_root / "projects"
                try:
                    rel = start.relative_to(projects_parent)
                    name = rel.parts[0] if rel.parts else ""
                    if name:
                        candidate = projects_dir / name
                        if candidate.is_dir():
                            return candidate
                except ValueError:
                    pass
                # Fallback: first project with prd.json
                for candidate in sorted(projects_dir.iterdir()):
                    if candidate.is_dir() and (candidate / "prd.json").is_file():
                        return candidate
            return None
        up = up.parent
    return None


def find_project_dir(cwd: Path | None = None) -> Path | None:
    """Detect project root from .git/, package.json, backend/, or frontend/."""
    start = cwd or Path.cwd()
    for _ in range(6):
        if (start / ".git").is_dir():
            return start
        if (start / "package.json").is_file():
            return start
        if (start / "backend").is_dir() or (start / "frontend").is_dir():
            return start
        start = start.parent
    return cwd or Path.cwd()


def find_project(cwd: Path | None = None, name: str = "") -> Path | None:
    """Resolve a project path by name or from cwd context.

    If name is provided, look for projects/<name>/ under the workspace.
    Otherwise, try to infer from cwd (if inside projects/<name>/).
    """
    workspace = find_workspace(cwd)
    if workspace is None:
        return None

    projects_dir = _env_projects_dir(workspace) or (workspace / "projects")

    if name:
        project_path = projects_dir / name
        if project_path.is_dir():
            return project_path
        return None

    # Infer from cwd
    start = cwd or Path.cwd()
    try:
        rel = start.relative_to(projects_dir)
        # First component is project name
        parts = rel.parts
        if parts:
            return projects_dir / parts[0]
    except ValueError:
        pass

    return None


def get_default_project(workspace: Path) -> str:
    """Read .env.harness for HARNESS_PROJECT_NAME."""
    env_path = workspace / ".env.harness"
    if not env_path.exists():
        # Also check env var
        return os.environ.get("HARNESS_PROJECT_NAME", "")
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line.startswith("HARNESS_PROJECT_NAME="):
            value = line.split("=", 1)[1].strip().strip('"').strip("'")
            return value
    return os.environ.get("HARNESS_PROJECT_NAME", "")


def find_workspace_root(runtime_dir: Path | None = None) -> Path | None:
    """Infer workspace root from runtime dir or cwd.

    Workspace root = parent of workspace/.ralph/ (which is RALPH_TEMPLATES_DIR).
    Runtime dir is workspace/.ralph/projects/<name>/.
    """
    explicit = _env_workspace()
    if explicit is not None:
        return explicit

    if runtime_dir:
        # Runtime dir is workspace/.ralph/projects/<name>/
        # Walk up: runtime_dir -> projects/ -> .ralph/ -> workspace/
        if runtime_dir.name and runtime_dir.parent.name == "projects":
            # workspace/.ralph/projects/<name> -> workspace/
            maybe_ralph = runtime_dir.parent.parent
            if maybe_ralph.name == ".ralph":
                return maybe_ralph.parent

    start = Path.cwd()
    for _ in range(6):
        if (start / ".ralph").is_dir() and (start / "IDENTITY.md").is_file():
            return start
        start = start.parent
    return None
