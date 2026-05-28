"""Task dispatcher: assign tasks to agents and manage the claim queue."""

import logging
import uuid
from datetime import datetime, timezone

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from harness_platform.models.agent import Agent
from harness_platform.models.issue import Issue
from harness_platform.websocket.broker import broker

logger = logging.getLogger(__name__)


async def dispatch_task_to_agent(
    db: AsyncSession,
    issue_id: uuid.UUID,
    agent_id: uuid.UUID,
) -> bool:
    """Assign an issue to an agent and push task_available event.

    Returns True if the task was successfully dispatched.
    """
    # Check agent is online
    result = await db.execute(select(Agent).where(Agent.id == agent_id))
    agent = result.scalar_one_or_none()
    if not agent or agent.status not in ("online", "busy"):
        logger.warning("Agent %s is not available (status: %s)", agent_id, agent.status if agent else "not found")
        return False

    # Check agent capacity
    active_count = (await db.execute(
        select(Issue).where(
            Issue.assignee_id == agent_id,
            Issue.assignee_type == "agent",
            Issue.status.in_(["queued", "running"]),
        )
    )).scalars().all()
    max_tasks = (agent.config or {}).get("max_concurrent_tasks", 2)
    if len(active_count) >= max_tasks:
        logger.warning("Agent %s at capacity (%d/%d)", agent_id, len(active_count), max_tasks)
        return False

    # Update issue
    await db.execute(
        update(Issue)
        .where(Issue.id == issue_id)
        .values(assignee_type="agent", assignee_id=agent_id, status="queued")
    )
    await db.commit()

    # Get updated issue for event payload
    result = await db.execute(select(Issue).where(Issue.id == issue_id))
    issue = result.scalar_one_or_none()

    # Push task_available event to the agent's WebSocket channel
    await broker.publish(
        f"agent:{agent_id}",
        {
            "type": "task_available",
            "task": {
                "id": str(issue.id),
                "issue_id": str(issue.id),
                "number": issue.number,
                "title": issue.title,
                "description": issue.description,
                "priority": issue.priority,
                "project_id": str(issue.project_id),
                "timeout": (agent.config or {}).get("default_timeout", 900),
            },
        },
    )

    # Also broadcast to workspace
    await broker.publish(
        f"workspace:{agent.workspace_id}",
        {
            "type": "issue_updated",
            "issue_id": str(issue_id),
            "status": "queued",
            "assignee_type": "agent",
            "assignee_id": str(agent_id),
        },
    )

    logger.info("Dispatched task %s to agent %s", issue_id, agent_id)
    return True


async def find_available_agent(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    required_capabilities: list[str] | None = None,
) -> Agent | None:
    """Find an available agent in the workspace matching capabilities.

    Simple round-robin: returns the agent with the fewest active tasks.
    """
    result = await db.execute(
        select(Agent).where(
            Agent.workspace_id == workspace_id,
            Agent.status.in_(["online", "busy"]),
        )
    )
    agents = result.scalars().all()

    if not agents:
        return None

    # Filter by capabilities if specified
    if required_capabilities:
        agents = [
            a for a in agents
            if all(cap in (a.capabilities or []) for cap in required_capabilities)
        ]

    if not agents:
        return None

    # Find agent with fewest active tasks
    best_agent = None
    best_count = float("inf")

    for a in agents:
        active = (await db.execute(
            select(Issue).where(
                Issue.assignee_id == a.id,
                Issue.assignee_type == "agent",
                Issue.status.in_(["queued", "running"]),
            )
        )).scalars().all()
        max_tasks = (a.config or {}).get("max_concurrent_tasks", 2)
        if len(active) < max_tasks and len(active) < best_count:
            best_agent = a
            best_count = len(active)

    return best_agent
