"""Agent registration and management routes."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from harness_platform.auth.dependencies import get_current_user, require_workspace_admin, require_workspace_member
from harness_platform.auth.tokens import create_daemon_token
from harness_platform.database import get_db
from harness_platform.models.agent import Agent, Daemon
from harness_platform.models.issue import Issue
from harness_platform.models.user import User
from harness_platform.schemas.agent import (
    AgentRegister,
    AgentRegisterResponse,
    AgentResponse,
    AgentUpdate,
    DaemonResponse,
    WorkloadResponse,
)

router = APIRouter()


def _agent_response(agent: Agent, daemon_count: int = 0) -> AgentResponse:
    return AgentResponse(
        id=agent.id,
        workspace_id=agent.workspace_id,
        name=agent.name,
        display_name=agent.display_name,
        description=agent.description,
        runtime=agent.runtime,
        capabilities=agent.capabilities or [],
        status=agent.status,
        config=agent.config or {},
        created_by=agent.created_by,
        created_at=agent.created_at,
        updated_at=agent.updated_at,
        daemon_count=daemon_count,
    )


@router.get("/{workspace_id}/agents", response_model=list[AgentResponse])
async def list_agents(
    workspace_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List registered agents in a workspace."""
    await require_workspace_member(workspace_id, user, db)
    result = await db.execute(
        select(Agent).where(Agent.workspace_id == workspace_id)
    )
    return [_agent_response(a) for a in result.scalars().all()]


@router.post("/{workspace_id}/agents/register", response_model=AgentRegisterResponse, status_code=status.HTTP_201_CREATED)
async def register_agent(
    workspace_id: uuid.UUID,
    body: AgentRegister,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Register a new agent in the workspace."""
    await require_workspace_admin(workspace_id, user, db)

    existing = (await db.execute(
        select(Agent).where(Agent.workspace_id == workspace_id, Agent.name == body.name)
    )).scalar_one_or_none()
    if existing:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Agent name already taken")

    agent = Agent(
        workspace_id=workspace_id,
        name=body.name,
        display_name=body.display_name,
        description=body.description,
        runtime=body.runtime,
        capabilities=body.capabilities,
        config=body.config,
        created_by=user.id,
    )
    db.add(agent)
    await db.flush()

    # Generate daemon token
    _, raw_token = await create_daemon_token(db, agent.id)
    await db.flush()

    return AgentRegisterResponse(
        agent=_agent_response(agent, daemon_count=0),
        daemon_token=raw_token,
    )


@router.get("/{workspace_id}/agents/{agent_id}", response_model=AgentResponse)
async def get_agent(
    workspace_id: uuid.UUID,
    agent_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Get agent details."""
    await require_workspace_member(workspace_id, user, db)
    result = await db.execute(select(Agent).where(Agent.id == agent_id))
    agent = result.scalar_one_or_none()
    if not agent or agent.workspace_id != workspace_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)
    # Count daemons separately to avoid lazy load
    dc = (await db.execute(
        select(func.count()).where(Daemon.agent_id == agent_id)
    )).scalar() or 0
    return _agent_response(agent, daemon_count=dc)


@router.patch("/{workspace_id}/agents/{agent_id}", response_model=AgentResponse)
async def update_agent(
    workspace_id: uuid.UUID,
    agent_id: uuid.UUID,
    body: AgentUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Update agent configuration."""
    await require_workspace_admin(workspace_id, user, db)
    result = await db.execute(select(Agent).where(Agent.id == agent_id))
    agent = result.scalar_one_or_none()
    if not agent or agent.workspace_id != workspace_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)

    if body.display_name is not None:
        agent.display_name = body.display_name
    if body.description is not None:
        agent.description = body.description
    if body.capabilities is not None:
        agent.capabilities = body.capabilities
    if body.config is not None:
        agent.config = body.config
    await db.flush()
    return _agent_response(agent, daemon_count=0)


@router.delete("/{workspace_id}/agents/{agent_id}", status_code=status.HTTP_204_NO_CONTENT)
async def deregister_agent(
    workspace_id: uuid.UUID,
    agent_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Deregister an agent from the workspace."""
    await require_workspace_admin(workspace_id, user, db)
    result = await db.execute(select(Agent).where(Agent.id == agent_id))
    agent = result.scalar_one_or_none()
    if agent and agent.workspace_id == workspace_id:
        await db.delete(agent)


@router.get("/{workspace_id}/agents/{agent_id}/daemons", response_model=list[DaemonResponse])
async def list_daemons(
    workspace_id: uuid.UUID,
    agent_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List daemon instances for an agent."""
    await require_workspace_member(workspace_id, user, db)
    result = await db.execute(select(Daemon).where(Daemon.agent_id == agent_id))
    return [
        DaemonResponse(
            id=d.id, agent_id=d.agent_id, hostname=d.hostname,
            status=d.status, connected_at=d.connected_at, last_ping=d.last_ping,
        )
        for d in result.scalars().all()
    ]


@router.get("/{workspace_id}/agents/{agent_id}/workload", response_model=WorkloadResponse)
async def get_agent_workload(
    workspace_id: uuid.UUID,
    agent_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Get agent workload statistics."""
    await require_workspace_member(workspace_id, user, db)
    result = await db.execute(select(Agent).where(Agent.id == agent_id))
    agent = result.scalar_one_or_none()
    if not agent:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)

    active = (await db.execute(
        select(func.count()).where(
            Issue.assignee_id == agent_id,
            Issue.assignee_type == "agent",
            Issue.status.in_(["queued", "running"]),
        )
    )).scalar() or 0

    completed = (await db.execute(
        select(func.count()).where(
            Issue.assignee_id == agent_id,
            Issue.assignee_type == "agent",
            Issue.status == "completed",
        )
    )).scalar() or 0

    failed = (await db.execute(
        select(func.count()).where(
            Issue.assignee_id == agent_id,
            Issue.assignee_type == "agent",
            Issue.status == "failed",
        )
    )).scalar() or 0

    max_tasks = (agent.config or {}).get("max_concurrent_tasks", 2)
    return WorkloadResponse(
        agent_id=agent_id,
        agent_name=agent.display_name,
        status=agent.status,
        active_tasks=active,
        max_tasks=max_tasks,
        total_completed=completed,
        total_failed=failed,
    )
