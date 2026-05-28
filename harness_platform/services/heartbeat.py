"""Daemon heartbeat monitoring and offline detection."""

import asyncio
import logging
import uuid
from datetime import datetime, timezone

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from harness_platform.config import settings
from harness_platform.database import async_session
from harness_platform.models.agent import Agent, Daemon
from harness_platform.models.issue import Issue
from harness_platform.websocket.broker import broker

logger = logging.getLogger(__name__)

_monitor_task: asyncio.Task | None = None


async def start_heartbeat_monitor() -> None:
    """Start the background heartbeat monitor task."""
    global _monitor_task
    _monitor_task = asyncio.create_task(_monitor_loop())
    logger.info("Heartbeat monitor started (interval: %ds, threshold: %ds)",
                settings.daemon_heartbeat_interval, settings.daemon_offline_threshold)


async def stop_heartbeat_monitor() -> None:
    """Stop the heartbeat monitor."""
    global _monitor_task
    if _monitor_task:
        _monitor_task.cancel()
        _monitor_task = None
        logger.info("Heartbeat monitor stopped")


async def _monitor_loop() -> None:
    """Periodically check for daemons that missed heartbeats."""
    while True:
        try:
            await _check_stale_daemons()
        except Exception as e:
            logger.error("Heartbeat monitor error: %s", e)
        await asyncio.sleep(settings.daemon_heartbeat_interval)


async def _check_stale_daemons() -> None:
    """Find daemons whose last_ping is older than the offline threshold."""
    from datetime import timedelta
    threshold = datetime.utcnow() - timedelta(
        seconds=settings.daemon_offline_threshold
    )

    async with async_session() as db:
        # Find stale daemons
        result = await db.execute(
            select(Daemon).where(
                Daemon.status == "running",
                Daemon.last_ping < threshold,
            )
        )
        stale_daemons = result.scalars().all()

        for daemon in stale_daemons:
            logger.warning("Daemon %s (agent %s) missed heartbeat, marking offline",
                           daemon.id, daemon.agent_id)

            # Mark daemon as crashed
            daemon.status = "crashed"

            # Mark agent as offline (if no other running daemons)
            other_running = (await db.execute(
                select(Daemon).where(
                    Daemon.agent_id == daemon.agent_id,
                    Daemon.status == "running",
                    Daemon.id != daemon.id,
                )
            )).scalar_one_or_none()

            if not other_running:
                await db.execute(
                    update(Agent).where(Agent.id == daemon.agent_id).values(status="offline")
                )

                # Mark in-flight tasks as failed
                in_flight = (await db.execute(
                    select(Issue).where(
                        Issue.assignee_id == daemon.agent_id,
                        Issue.assignee_type == "agent",
                        Issue.status == "running",
                    )
                )).scalars().all()

                for issue in in_flight:
                    issue.status = "failed"
                    issue.metadata_ = {**(issue.metadata_ or {}), "failure_reason": "daemon_offline"}

                # Broadcast
                agent_result = await db.execute(select(Agent).where(Agent.id == daemon.agent_id))
                agent = agent_result.scalar_one_or_none()
                if agent:
                    await broker.publish(
                        f"workspace:{agent.workspace_id}",
                        {
                            "type": "agent_status_changed",
                            "agent_id": str(daemon.agent_id),
                            "status": "offline",
                        },
                    )

        await db.commit()
