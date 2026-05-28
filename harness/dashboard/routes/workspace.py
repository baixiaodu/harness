"""Workspace-level API routes."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from harness.dashboard.deps import Workspace, get_workspace

router = APIRouter(tags=["workspace"])


@router.get("/api/workspace")
def workspace_info(ws: Workspace = Depends(get_workspace)) -> dict[str, Any]:
    """Return workspace-level info."""
    proj_dir = ws.path / "projects"
    count = 0
    if proj_dir.is_dir():
        count = sum(1 for p in proj_dir.iterdir() if p.is_dir() and not p.name.startswith("."))
    return {"path": str(ws.path), "project_count": count}


@router.post("/api/workspace/reinit")
def reinit_workspace(ws: Workspace = Depends(get_workspace)) -> dict[str, Any]:
    """Re-initialize the workspace template (harness init --force equivalent)."""
    import shutil

    template = Path(__file__).parent.parent.parent / "data" / "workspace"
    if not template.is_dir():
        raise HTTPException(status_code=500, detail="Built-in workspace template not found")

    for item in template.iterdir():
        dest = ws.path / item.name
        try:
            if item.is_dir():
                if dest.exists():
                    shutil.rmtree(dest)
                shutil.copytree(item, dest, ignore=shutil.ignore_patterns('__pycache__', '*.pyc', '*.pyo'))
            else:
                shutil.copy2(item, dest)
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Failed to copy {item.name}: {e}")

    dash_src = Path(__file__).parent.parent.parent / "data" / "dashboard" / "dist"
    dash_dst = ws.path / "dashboard"
    if dash_src.is_dir():
        if dash_dst.exists():
            shutil.rmtree(dash_dst)
        shutil.copytree(dash_src, dash_dst)

    return {"status": "reinitialized", "path": str(ws.path)}
