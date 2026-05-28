"""Team workload view routes."""

import uuid
from datetime import datetime

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from harness_platform.auth.dependencies import get_current_user, require_workspace_member
from harness_platform.database import get_db
from harness_platform.models.agent import Agent
from harness_platform.models.issue import Issue
from harness_platform.models.user import User
from harness_platform.models.workspace import WorkspaceMember

router = APIRouter()


class MemberWorkload(BaseModel):
    id: uuid.UUID
    name: str
    type: str  # human/agent
    status: str  # online/offline/busy
    active_tasks: int
    completed_tasks: int
    max_tasks: int | None = None


class TeamWorkloadResponse(BaseModel):
    members: list[MemberWorkload]


@router.get("/{workspace_id}/team/workload", response_model=TeamWorkloadResponse)
async def get_team_workload(
    workspace_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Get workload overview for all team members (humans + agents)."""
    await require_workspace_member(workspace_id, user, db)
    members = []

    # Humans
    human_result = await db.execute(
        select(WorkspaceMember).where(WorkspaceMember.workspace_id == workspace_id)
    )
    for m in human_result.scalars().all():
        u = (await db.execute(select(User).where(User.id == m.user_id))).scalar_one_or_none()
        if not u:
            continue
        active = (await db.execute(
            select(func.count()).where(
                Issue.assignee_id == u.id,
                Issue.assignee_type == "human",
                Issue.status.in_(["queued", "running"]),
            )
        )).scalar() or 0
        completed = (await db.execute(
            select(func.count()).where(
                Issue.assignee_id == u.id,
                Issue.assignee_type == "human",
                Issue.status == "completed",
            )
        )).scalar() or 0
        members.append(MemberWorkload(
            id=u.id, name=u.display_name, type="human",
            status="online", active_tasks=active,
            completed_tasks=completed, max_tasks=None,
        ))

    # Agents
    agent_result = await db.execute(
        select(Agent).where(Agent.workspace_id == workspace_id)
    )
    for a in agent_result.scalars().all():
        active = (await db.execute(
            select(func.count()).where(
                Issue.assignee_id == a.id,
                Issue.assignee_type == "agent",
                Issue.status.in_(["queued", "running"]),
            )
        )).scalar() or 0
        completed = (await db.execute(
            select(func.count()).where(
                Issue.assignee_id == a.id,
                Issue.assignee_type == "agent",
                Issue.status == "completed",
            )
        )).scalar() or 0
        max_tasks = (a.config or {}).get("max_concurrent_tasks", 2)
        members.append(MemberWorkload(
            id=a.id, name=a.display_name, type="agent",
            status=a.status, active_tasks=active,
            completed_tasks=completed, max_tasks=max_tasks,
        ))

    return TeamWorkloadResponse(members=members)
