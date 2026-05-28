"""FastAPI dependency injection for dashboard routes."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Annotated

from fastapi import Depends, HTTPException

from harness.dashboard.state import get_project_dir, get_ralph_runtime


@dataclass
class Workspace:
    path: Path
    templates_dir: Path | None


@dataclass
class ProjectContext:
    name: str
    project_dir: Path
    runtime_dir: Path
    workspace: Workspace


def get_workspace(request) -> Workspace:
    """Extract workspace from app.state (set during create_app)."""
    return request.app.state.workspace


def require_project(
    name: str,
    ws: Workspace = Depends(get_workspace),
) -> ProjectContext:
    """Resolve a project and its runtime dir.

    Replaces the 3-line preamble repeated in most routes.

    Usage in route handlers:
        ctx: ProjectContext = Depends(require_project)
    FastAPI resolves the dependency chain: get_workspace -> require_project.
    """
    proj_dir = get_project_dir(ws.path, name)
    if proj_dir is None:
        raise HTTPException(status_code=404, detail="Project not found")
    runtime = get_ralph_runtime(proj_dir)
    return ProjectContext(
        name=name,
        project_dir=proj_dir,
        runtime_dir=runtime,
        workspace=ws,
    )
