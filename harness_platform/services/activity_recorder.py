"""Activity recorder: auto-generates activity feed entries from state changes."""

import logging
import uuid
from datetime import datetime, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from harness_platform.models.activity import Activity
from harness_platform.models.agent import Agent
from harness_platform.models.user import User

logger = logging.getLogger(__name__)


async def record_activity(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    actor_type: str,  # human/agent
    actor_id: uuid.UUID,
    action: str,
    description: str,
    project_id: uuid.UUID | None = None,
    issue_id: uuid.UUID | None = None,
    metadata: dict | None = None,
) -> Activity:
    """Record an activity event and return the created record."""
    # Resolve actor name
    actor_name = "Unknown"
    if actor_type == "human":
        result = await db.execute(select(User).where(User.id == actor_id))
        user = result.scalar_one_or_none()
        if user:
            actor_name = user.display_name
    elif actor_type == "agent":
        result = await db.execute(select(Agent).where(Agent.id == actor_id))
        agent = result.scalar_one_or_none()
        if agent:
            actor_name = agent.display_name

    activity = Activity(
        workspace_id=workspace_id,
        project_id=project_id,
        issue_id=issue_id,
        actor_type=actor_type,
        actor_id=actor_id,
        actor_name=actor_name,
        action=action,
        description=description,
        metadata_=metadata or {},
    )
    db.add(activity)
    await db.flush()

    logger.info("Activity: [%s] %s %s — %s", actor_type, actor_name, action, description)
    return activity
