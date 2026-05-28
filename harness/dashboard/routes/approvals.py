"""Approval workflow API routes."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException
from harness.dashboard.audit import write_audit_log
from harness.dashboard.deps import ProjectContext, Workspace, get_workspace, require_project
from harness.dashboard.io import read_json

router = APIRouter(tags=["approvals"])


@router.get("/api/projects/{name}/pending-approval")
def get_pending_approval(ctx: ProjectContext = Depends(require_project)) -> dict[str, Any]:
    """Return the current pending approval request, if any."""
    for marker_name in [".story-approval", ".commit-approval"]:
        marker = ctx.runtime_dir / "state" / marker_name
        if marker.exists():
            data = read_json(marker, {})
            if data.get("status") == "pending":
                return data
    return {"pending": False}


@router.post("/api/projects/{name}/approve")
def approve_request(ctx: ProjectContext = Depends(require_project), payload: dict[str, str] = Body(...)) -> dict[str, str]:
    """Approve a pending request."""
    for marker_name in [".story-approval", ".commit-approval"]:
        marker = ctx.runtime_dir / "state" / marker_name
        if marker.exists():
            data = read_json(marker, {})
            if data.get("status") == "pending":
                data["status"] = "approved"
                data["approved_at"] = datetime.now().isoformat()
                marker.write_text(json.dumps(data, indent=2), encoding="utf-8")
                write_audit_log(
                    ctx.runtime_dir, "approval_approved",
                    {"project": ctx.name, "type": data.get("type", "")},
                )
                return {"status": "approved"}

    raise HTTPException(status_code=404, detail="No pending approval found")


@router.post("/api/projects/{name}/reject")
def reject_request(ctx: ProjectContext = Depends(require_project), payload: dict[str, str] = Body(...)) -> dict[str, str]:
    """Reject a pending request."""
    reason = payload.get("reason", "")

    for marker_name in [".story-approval", ".commit-approval"]:
        marker = ctx.runtime_dir / "state" / marker_name
        if marker.exists():
            data = read_json(marker, {})
            if data.get("status") == "pending":
                data["status"] = "rejected"
                data["rejected_at"] = datetime.now().isoformat()
                data["reason"] = reason or "Human rejected"
                marker.write_text(json.dumps(data, indent=2), encoding="utf-8")
                write_audit_log(
                    ctx.runtime_dir, "approval_rejected",
                    {"project": ctx.name, "type": data.get("type", ""), "reason": reason},
                )
                return {"status": "rejected"}

    raise HTTPException(status_code=404, detail="No pending approval found")
