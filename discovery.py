"""Auto-discovery of workspace, projects, templates, and runtime dirs."""

from __future__ import annotations

from pathlib import Path


def find_workspace(cwd: Path | None = None) -> Path | None:
    """Walk up from cwd looking for a harness workspace (.ralph/ + IDENTITY.md)."""
    start = cwd or Path.cwd()
    for _ in range(6):
        ralph = start / ".ralph"
        if ralph.is_dir() and (ralph / "ralph-state.sh").is_file() and (start / "IDENTITY.md").is_file():
            return start
        start = start.parent
    return None


def find_templates_dir(cwd: Path | None = None) -> Path | None:
    """Walk up from cwd looking for .ralph/ containing ralph-state.sh and lib/cli.py."""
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


def find_runtime_dir(cwd: Path | None = None) -> Path | None:
    """Look for prd.json in cwd or cwd/../.ralph/ to infer runtime dir."""
    start = cwd or Path.cwd()
    # Check current dir for prd.json
    if (start / "prd.json").is_file():
        return start
    # Check parent .ralph/
    parent_ralph = start.parent / ".ralph"
    if parent_ralph.is_dir() and (parent_ralph / "prd.json").is_file():
        return parent_ralph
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

    if name:
        project_path = workspace / "projects" / name
        if project_path.is_dir():
            return project_path
        return None

    # Infer from cwd
    start = cwd or Path.cwd()
    projects_dir = workspace / "projects"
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
        return ""
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line.startswith("HARNESS_PROJECT_NAME="):
            value = line.split("=", 1)[1].strip().strip('"').strip("'")
            return value
    return ""


def find_workspace_root(runtime_dir: Path | None = None) -> Path | None:
    """Infer workspace root from runtime dir or cwd."""
    if runtime_dir:
        # Runtime dir is usually .ralph/ inside workspace
        if runtime_dir.name == ".ralph":
            return runtime_dir.parent
        return runtime_dir
    start = Path.cwd()
    for _ in range(6):
        if (start / ".ralph").is_dir() and (start / "IDENTITY.md").is_file():
            return start
        start = start.parent
    return None
