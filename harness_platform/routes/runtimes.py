"""Runtime registration and heartbeat routes.

Modeled after multica's daemon API:
  - Daemon registers itself with a stable UUID
  - Sends periodic heartbeats to stay online
  - Frontend lists runtimes per workspace
"""

import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from harness_platform.auth.dependencies import get_current_user, require_workspace_member
from harness_platform.database import get_db
from harness_platform.models.runtime import Runtime
from harness_platform.models.user import User
from harness_platform.models.workspace import Workspace
from harness_platform.schemas.runtime import (
    RuntimeDeregisterRequest,
    RuntimeHeartbeatResponse,
    RuntimeRegisterRequest,
    RuntimeResponse,
)

router = APIRouter()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _runtime_response(rt: Runtime) -> RuntimeResponse:
    return RuntimeResponse(
        id=rt.id,
        workspace_id=rt.workspace_id,
        daemon_id=rt.daemon_id,
        name=rt.name,
        runtime_mode=rt.runtime_mode,
        provider=rt.provider,
        status=rt.status,
        device_info=rt.device_info or {},
        extra=rt.extra or {},
        timezone=rt.timezone,
        last_seen_at=rt.last_seen_at,
        created_at=rt.created_at,
        updated_at=rt.updated_at,
    )


# ---------------------------------------------------------------------------
# Register
# ---------------------------------------------------------------------------


@router.post("/register", response_model=list[RuntimeResponse])
async def register_runtime(
    body: RuntimeRegisterRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Register or re-connect local runtimes (one per agent provider).

    Upserts on (workspace_id, daemon_id, provider) so a daemon restart
    reconnects to the same rows rather than minting duplicates.
    """
    await require_workspace_member(body.workspace_id, user, db)

    ws = await db.execute(select(Workspace).where(Workspace.id == body.workspace_id))
    if ws.scalar_one_or_none() is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="workspace not found")

    responses: list[RuntimeResponse] = []
    now = datetime.utcnow()

    for entry in body.runtimes:
        result = await db.execute(
            select(Runtime).where(
                Runtime.workspace_id == body.workspace_id,
                Runtime.daemon_id == body.daemon_id,
                Runtime.provider == entry.provider,
            )
        )
        existing = result.scalar_one_or_none()

        if existing:
            existing.name = entry.name
            existing.runtime_mode = body.runtime_mode
            existing.status = "online"
            existing.device_info = entry.device_info
            existing.timezone = body.timezone
            existing.last_seen_at = now
            existing.updated_at = now
            responses.append(_runtime_response(existing))
        else:
            rt = Runtime(
                workspace_id=body.workspace_id,
                daemon_id=body.daemon_id,
                name=entry.name,
                runtime_mode=body.runtime_mode,
                provider=entry.provider,
                status="online",
                device_info=entry.device_info,
                timezone=body.timezone,
                last_seen_at=now,
                owner_id=user.id,
            )
            db.add(rt)
            await db.flush()
            responses.append(_runtime_response(rt))

    return responses


# ---------------------------------------------------------------------------
# Heartbeat
# ---------------------------------------------------------------------------


@router.post("/{runtime_id}/heartbeat", response_model=RuntimeHeartbeatResponse)
async def heartbeat_runtime(
    runtime_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Receive a heartbeat from a daemon and update last_seen_at."""
    result = await db.execute(select(Runtime).where(Runtime.id == runtime_id))
    rt = result.scalar_one_or_none()
    if rt is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="runtime not found")

    await require_workspace_member(rt.workspace_id, user, db)

    now = datetime.utcnow()
    rt.status = "online"
    rt.last_seen_at = now
    rt.updated_at = now
    await db.flush()
    return RuntimeHeartbeatResponse(id=rt.id, status=rt.status, last_seen_at=rt.last_seen_at)


# ---------------------------------------------------------------------------
# List / Get / Delete
# ---------------------------------------------------------------------------


@router.get("", response_model=list[RuntimeResponse])
async def list_runtimes(
    workspace_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List runtimes in a workspace."""
    await require_workspace_member(workspace_id, user, db)
    result = await db.execute(
        select(Runtime).where(Runtime.workspace_id == workspace_id).order_by(Runtime.created_at.desc())
    )
    return [_runtime_response(rt) for rt in result.scalars().all()]


@router.get("/{runtime_id}", response_model=RuntimeResponse)
async def get_runtime(
    runtime_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Get a single runtime."""
    result = await db.execute(select(Runtime).where(Runtime.id == runtime_id))
    rt = result.scalar_one_or_none()
    if rt is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="runtime not found")
    await require_workspace_member(rt.workspace_id, user, db)
    return _runtime_response(rt)


@router.delete("/{runtime_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_runtime(
    runtime_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Delete a runtime row (admin/owner only)."""
    result = await db.execute(select(Runtime).where(Runtime.id == runtime_id))
    rt = result.scalar_one_or_none()
    if rt is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="runtime not found")

    from harness_platform.auth.dependencies import require_workspace_admin

    await require_workspace_admin(rt.workspace_id, user, db)
    await db.delete(rt)


# ---------------------------------------------------------------------------
# Deregister (batch, called by daemon on shutdown)
# ---------------------------------------------------------------------------


@router.post("/deregister", status_code=status.HTTP_204_NO_CONTENT)
async def deregister_runtimes(
    body: RuntimeDeregisterRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Mark multiple runtimes as offline (called by daemon on shutdown)."""
    # Fetch runtimes and verify workspace membership for each
    for rid in body.runtime_ids:
        result = await db.execute(select(Runtime).where(Runtime.id == rid))
        rt = result.scalar_one_or_none()
        if rt is None:
            continue
        await require_workspace_member(rt.workspace_id, user, db)
        rt.status = "offline"
        rt.last_seen_at = datetime.utcnow()
        rt.updated_at = datetime.utcnow()
    await db.flush()
