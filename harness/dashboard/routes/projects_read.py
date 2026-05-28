"""Read-only project API routes."""

from __future__ import annotations

import os
import subprocess
from dataclasses import asdict
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import PlainTextResponse
from harness.dashboard.deps import ProjectContext, Workspace, get_workspace, require_project
from harness.dashboard.io import read_json, read_text
from harness.dashboard.lifecycle import check_resume_backoff, read_context_history, read_phases
from harness.dashboard.state import aggregate_state, enrich_worktree, scan_projects

router = APIRouter(tags=["projects-read"])


@router.get("/api/projects")
def list_projects(ws: Workspace = Depends(get_workspace)) -> list[dict[str, Any]]:
    return scan_projects(ws.path)


@router.get("/api/projects/{name}/state")
def get_state(ctx: ProjectContext = Depends(require_project)) -> dict[str, Any]:
    state = aggregate_state(ctx.runtime_dir, ctx.name)
    return asdict(state)


@router.get("/api/projects/{name}/progress")
def get_progress(ctx: ProjectContext = Depends(require_project)) -> str:
    return read_text(ctx.runtime_dir / "progress.txt")


@router.get("/api/projects/{name}/logs/{log_name}")
def get_log(ctx: ProjectContext = Depends(require_project), log_name: str = "") -> PlainTextResponse:
    log_dir = ctx.runtime_dir / "logs"
    log_path = (log_dir / log_name).resolve()
    if not str(log_path).startswith(str(log_dir.resolve())):
        raise HTTPException(status_code=400, detail="Invalid log path")
    if not log_path.exists():
        raise HTTPException(status_code=404, detail="Log not found")
    return PlainTextResponse(log_path.read_text(encoding="utf-8"))


@router.get("/api/projects/{name}/diagnostics/{diag_path:path}")
def get_diagnostic(ctx: ProjectContext = Depends(require_project), diag_path: str = "") -> PlainTextResponse:
    diag_dir = ctx.runtime_dir / "diagnostics"
    target = (diag_dir / diag_path).resolve()
    if not str(target).startswith(str(diag_dir.resolve())):
        raise HTTPException(status_code=400, detail="Invalid diagnostic path")
    if not target.exists():
        raise HTTPException(status_code=404, detail="Diagnostic file not found")
    return PlainTextResponse(target.read_text(encoding="utf-8"))


@router.get("/api/projects/{name}/sandbox")
def get_sandbox(ctx: ProjectContext = Depends(require_project)) -> dict[str, Any]:
    """Return sandbox configuration and container status."""
    sandbox_name = os.environ.get("RALPH_SANDBOX_NAME", "").strip()
    if not sandbox_name:
        return {"enabled": False, "message": "RALPH_SANDBOX_NAME not set"}

    result: dict[str, Any] = {
        "enabled": True,
        "name": sandbox_name,
        "user": os.environ.get("RALPH_SANDBOX_USER", "sandbox").strip(),
        "workdir": os.environ.get("RALPH_SANDBOX_WORKDIR", "/home/sandbox/workspace").strip(),
    }

    try:
        proc = subprocess.run(
            ["docker", "ps", "--filter", f"name={sandbox_name}", "--format", "{{.Status}}"],
            capture_output=True, text=True, timeout=5,
        )
        status = proc.stdout.strip()
        if status:
            result["container_status"] = status
        else:
            result["container_status"] = "not running"
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        result["container_status"] = "unknown (docker not available)"

    return result


@router.get("/api/projects/{name}/worktrees")
def get_worktrees(ctx: ProjectContext = Depends(require_project)) -> dict[str, Any]:
    """Return worktree list and active marker."""
    wt_root = ctx.project_dir / ".ralph-worktrees"
    active_marker = wt_root / ".active"
    active_path = active_marker.read_text(encoding="utf-8").strip() if active_marker.exists() else None

    worktrees: list[dict[str, Any]] = []

    try:
        proc = subprocess.run(
            ["git", "worktree", "list", "--porcelain"],
            cwd=str(ctx.project_dir), capture_output=True, text=True, check=True, timeout=10,
        )
        current: dict[str, str] = {}
        for line in proc.stdout.splitlines():
            if line.startswith("worktree "):
                if current:
                    worktrees.append(enrich_worktree(current, ctx.project_dir, active_path))
                current = {"path": line[len("worktree "):].strip()}
            elif line.startswith("HEAD "):
                current["head"] = line[len("HEAD "):].strip()
            elif line.startswith("branch "):
                current["branch"] = line[len("branch "):].strip()
            elif line.startswith("detached"):
                current["detached"] = "true"
            elif line.startswith("locked "):
                current["locked"] = line[len("locked "):].strip()
            elif line == "":
                if current:
                    worktrees.append(enrich_worktree(current, ctx.project_dir, active_path))
                    current = {}
        if current:
            worktrees.append(enrich_worktree(current, ctx.project_dir, active_path))
    except (FileNotFoundError, subprocess.TimeoutExpired, subprocess.CalledProcessError, OSError):
        if wt_root.is_dir():
            for entry in sorted(wt_root.iterdir()):
                if entry.is_dir():
                    worktrees.append({
                        "path": str(entry),
                        "active": str(entry) == active_path,
                        "from_git": False,
                    })

    return {
        "enabled": wt_root.is_dir(),
        "active": active_path,
        "worktrees": worktrees,
    }


@router.get("/api/projects/{name}/recovery")
def get_recovery(ctx: ProjectContext = Depends(require_project)) -> dict[str, Any]:
    """Return recovery backoff status for a project."""
    return check_resume_backoff(ctx.runtime_dir)


@router.get("/api/projects/{name}/phases")
def get_phases(ctx: ProjectContext = Depends(require_project)) -> dict[str, Any]:
    """Return phase roadmap with status for a project."""
    phases = read_phases(ctx.runtime_dir)
    return {
        "phases": phases,
        "total": len(phases),
        "plan_title": read_json(ctx.runtime_dir / "phases" / "manifest.json", {}).get("planTitle", "Untitled"),
    }


@router.get("/api/projects/{name}/context-history")
def get_context_history(ctx: ProjectContext = Depends(require_project), limit: int = 50) -> list[dict[str, Any]]:
    """Return recent context history entries for a project."""
    return read_context_history(ctx.runtime_dir, limit=limit)
