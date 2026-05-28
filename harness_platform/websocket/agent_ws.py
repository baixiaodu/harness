"""WebSocket handler for agent daemon connections."""

import asyncio
import json
import logging
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from harness_platform.auth.tokens import validate_token
from harness_platform.config import settings
from harness_platform.database import async_session
from harness_platform.models.agent import Agent, Daemon
from harness_platform.models.issue import Issue
from harness_platform.websocket.broker import broker

logger = logging.getLogger(__name__)
router = APIRouter()


async def _authenticate_daemon(token: str) -> tuple[uuid.UUID, uuid.UUID] | None:
    """Validate a daemon token. Returns (agent_id, token_record_id) or None."""
    async with async_session() as db:
        record = await validate_token(db, token, "daemon")
        if record and record.agent_id:
            return record.agent_id, record.id
    return None


@router.websocket("/api/ws/agent/{agent_id}")
async def agent_ws(
    websocket: WebSocket,
    agent_id: uuid.UUID,
    token: str = Query(...),
):
    """WebSocket endpoint for agent daemon connections.

    The daemon connects with its daemon token, then:
    - Receives task_available events (push from server)
    - Sends task_claim, task_started, task_progress, task_complete, task_failed
    - Sends heartbeat every 30 seconds
    """
    auth_result = await _authenticate_daemon(token)
    if not auth_result or auth_result[0] != agent_id:
        await websocket.close(code=4001, reason="Invalid daemon token")
        return

    await websocket.accept()

    async with async_session() as db:
        # Mark agent as online, create daemon record
        result = await db.execute(select(Agent).where(Agent.id == agent_id))
        agent = result.scalar_one_or_none()
        if not agent:
            await websocket.close(code=4004, reason="Agent not found")
            return

        agent.status = "online"
        daemon = Daemon(
            agent_id=agent_id,
            hostname="unknown",
            workspace_path="",
            status="running",
            connected_at=datetime.utcnow(),
            last_ping=datetime.utcnow(),
            token_hash="ws-connected",
        )
        db.add(daemon)
        await db.commit()

        workspace_id = agent.workspace_id
        daemon_id = daemon.id

    logger.info("Daemon connected for agent %s (%s)", agent_id, agent.name)

    try:
        async def receive_messages():
            """Handle incoming messages from the daemon."""
            while True:
                data = await websocket.receive_text()
                try:
                    msg = json.loads(data)
                    msg_type = msg.get("type")

                    if msg_type == "heartbeat":
                        await _handle_heartbeat(agent_id, daemon_id, msg)
                    elif msg_type == "task_claim":
                        await _handle_task_claim(agent_id, workspace_id, msg, websocket)
                    elif msg_type == "task_started":
                        await _handle_task_started(workspace_id, msg)
                    elif msg_type == "task_progress":
                        await _handle_task_progress(workspace_id, msg)
                    elif msg_type == "task_complete":
                        await _handle_task_complete(workspace_id, msg)
                    elif msg_type == "task_failed":
                        await _handle_task_failed(workspace_id, msg)

                except (json.JSONDecodeError, KeyError) as e:
                    logger.warning("Invalid message from daemon: %s", e)

        # Start receiving
        await receive_messages()

    except WebSocketDisconnect:
        logger.info("Daemon disconnected for agent %s", agent_id)
    finally:
        # Mark agent as offline, daemon as stopped
        async with async_session() as db:
            await db.execute(
                update(Agent).where(Agent.id == agent_id).values(status="offline")
            )
            await db.execute(
                update(Daemon).where(Daemon.id == daemon_id).values(status="stopped")
            )
            await db.commit()

        # Broadcast status change
        await broker.publish(
            f"workspace:{workspace_id}",
            {"type": "agent_status_changed", "agent_id": str(agent_id), "status": "offline"},
        )


async def _handle_heartbeat(agent_id: uuid.UUID, daemon_id: uuid.UUID, msg: dict):
    """Process daemon heartbeat."""
    async with async_session() as db:
        now = datetime.utcnow()
        await db.execute(
            update(Daemon).where(Daemon.id == daemon_id).values(last_ping=now)
        )
        status = msg.get("status", "idle")
        agent_status = "busy" if status == "busy" else "online"
        await db.execute(
            update(Agent).where(Agent.id == agent_id).values(status=agent_status)
        )
        await db.commit()


async def _handle_task_claim(
    agent_id: uuid.UUID,
    workspace_id: uuid.UUID,
    msg: dict,
    websocket: WebSocket,
):
    """Process task claim with SELECT FOR UPDATE SKIP LOCKED."""
    task_id = uuid.UUID(msg["task_id"])

    async with async_session() as db:
        # Try to atomically claim the task
        result = await db.execute(
            select(Issue)
            .where(Issue.id == task_id, Issue.status == "queued")
            .with_for_update(skip_locked=True)
        )
        issue = result.scalar_one_or_none()

        if not issue:
            await websocket.send_json({
                "type": "task_claim_failed",
                "task_id": str(task_id),
                "reason": "Task not available or already claimed",
            })
            return

        issue.status = "running"
        issue.started_at = datetime.utcnow()
        await db.commit()

    # Acknowledge claim
    await websocket.send_json({
        "type": "task_claimed",
        "task_id": str(task_id),
    })

    # Broadcast to workspace
    await broker.publish_multi(
        [f"workspace:{workspace_id}", f"project:{issue.project_id}"],
        {"type": "issue_updated", "issue_id": str(task_id), "status": "running", "agent_id": str(agent_id)},
    )


async def _handle_task_started(workspace_id: uuid.UUID, msg: dict):
    """Process task started notification."""
    task_id = uuid.UUID(msg["task_id"])
    async with async_session() as db:
        result = await db.execute(select(Issue).where(Issue.id == task_id))
        issue = result.scalar_one_or_none()
        if issue:
            await broker.publish_multi(
                [f"workspace:{workspace_id}", f"project:{issue.project_id}"],
                {"type": "task_started", "task_id": str(task_id)},
            )


async def _handle_task_progress(workspace_id: uuid.UUID, msg: dict):
    """Process task progress update."""
    task_id = msg.get("task_id")
    progress = msg.get("progress", {})
    async with async_session() as db:
        result = await db.execute(select(Issue).where(Issue.id == task_id))
        issue = result.scalar_one_or_none()
        if issue:
            await broker.publish_multi(
                [f"workspace:{workspace_id}", f"project:{issue.project_id}"],
                {"type": "task_progress", "task_id": str(task_id), "progress": progress},
            )


async def _handle_task_complete(workspace_id: uuid.UUID, msg: dict):
    """Process task completion."""
    task_id = uuid.UUID(msg["task_id"])
    result_data = msg.get("result", {})

    async with async_session() as db:
        r = await db.execute(select(Issue).where(Issue.id == task_id))
        issue = r.scalar_one_or_none()
        if issue:
            issue.status = "completed"
            issue.completed_at = datetime.utcnow()
            await db.commit()

            await broker.publish_multi(
                [f"workspace:{workspace_id}", f"project:{issue.project_id}"],
                {
                    "type": "issue_updated",
                    "issue_id": str(task_id),
                    "status": "completed",
                    "result": result_data,
                },
            )


async def _handle_task_failed(workspace_id: uuid.UUID, msg: dict):
    """Process task failure."""
    task_id = uuid.UUID(msg["task_id"])
    result_data = msg.get("result", {})

    async with async_session() as db:
        r = await db.execute(select(Issue).where(Issue.id == task_id))
        issue = r.scalar_one_or_none()
        if issue:
            issue.status = "failed"
            await db.commit()

            await broker.publish_multi(
                [f"workspace:{workspace_id}", f"project:{issue.project_id}"],
                {
                    "type": "issue_updated",
                    "issue_id": str(task_id),
                    "status": "failed",
                    "result": result_data,
                },
            )
