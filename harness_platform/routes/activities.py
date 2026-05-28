"""Activity feed routes."""

import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from harness_platform.auth.dependencies import get_current_user, require_workspace_member
from harness_platform.database import get_db
from harness_platform.models.activity import Activity
from harness_platform.models.user import User

router = APIRouter()


class ActivityResponse(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    project_id: uuid.UUID | None
    issue_id: uuid.UUID | None
    actor_type: str
    actor_id: uuid.UUID
    actor_name: str
    action: str
    description: str
    metadata: dict
    created_at: datetime

    model_config = {"from_attributes": True}


@router.get("/{workspace_id}/activities", response_model=list[ActivityResponse])
async def list_activities(
    workspace_id: uuid.UUID,
    project_id: uuid.UUID | None = None,
    limit: int = Query(default=50, le=200),
    offset: int = 0,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List workspace activities (activity feed)."""
    await require_workspace_member(workspace_id, user, db)

    query = select(Activity).where(Activity.workspace_id == workspace_id)
    if project_id:
        query = query.where(Activity.project_id == project_id)
    query = query.order_by(Activity.created_at.desc()).offset(offset).limit(limit)

    result = await db.execute(query)
    activities = result.scalars().all()
    return [
        ActivityResponse(
            id=a.id, workspace_id=a.workspace_id, project_id=a.project_id,
            issue_id=a.issue_id, actor_type=a.actor_type, actor_id=a.actor_id,
            actor_name=a.actor_name, action=a.action, description=a.description,
            metadata=a.metadata_ or {}, created_at=a.created_at,
        )
        for a in activities
    ]


@router.get("/{workspace_id}/projects/{project_id}/activities", response_model=list[ActivityResponse])
async def list_project_activities(
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
    limit: int = Query(default=50, le=200),
    offset: int = 0,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List project-specific activities."""
    return await list_activities(workspace_id, project_id, limit, offset, user, db)
