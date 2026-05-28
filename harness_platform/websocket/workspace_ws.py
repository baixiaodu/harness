"""WebSocket handler for workspace-level browser/CLI connections."""

import asyncio
import json
import logging
import uuid

from fastapi import APIRouter, Depends, Query, WebSocket, WebSocketDisconnect
from sqlalchemy.ext.asyncio import AsyncSession

from harness_platform.auth.jwt import decode_access_token
from harness_platform.auth.tokens import validate_token
from harness_platform.database import async_session
from harness_platform.websocket.broker import broker

logger = logging.getLogger(__name__)
router = APIRouter()


async def _authenticate_ws(token: str) -> uuid.UUID | None:
    """Validate a WebSocket connection token (JWT or PAT). Returns user_id or None."""
    # Try JWT
    payload = decode_access_token(token)
    if payload and payload.get("type") == "jwt":
        return uuid.UUID(payload["sub"])

    # Try PAT
    async with async_session() as db:
        record = await validate_token(db, token, "pat")
        if record and record.user_id:
            return record.user_id

    return None


@router.websocket("/api/ws/workspace/{workspace_id}")
async def workspace_ws(
    websocket: WebSocket,
    workspace_id: uuid.UUID,
    token: str = Query(...),
):
    """WebSocket endpoint for workspace-level real-time events.

    Clients connect with a JWT or PAT token, then receive events
    for all changes in the workspace: issue updates, agent status,
    knowledge contributions, etc.
    """
    user_id = await _authenticate_ws(token)
    if not user_id:
        await websocket.close(code=4001, reason="Unauthorized")
        return

    await websocket.accept()
    topic = f"workspace:{workspace_id}"
    queue: asyncio.Queue = asyncio.Queue(maxsize=100)

    await broker.subscribe(topic, queue)
    logger.info("User %s connected to workspace %s", user_id, workspace_id)

    try:
        # Two concurrent tasks: receive from client and send from broker
        async def send_events():
            while True:
                event = await queue.get()
                try:
                    await websocket.send_json(event)
                except Exception:
                    break

        async def receive_messages():
            while True:
                data = await websocket.receive_text()
                # Client can send subscription preferences
                try:
                    msg = json.loads(data)
                    if msg.get("type") == "ping":
                        await websocket.send_json({"type": "pong"})
                except (json.JSONDecodeError, KeyError):
                    pass

        send_task = asyncio.create_task(send_events())
        recv_task = asyncio.create_task(receive_messages())

        done, pending = await asyncio.wait(
            [send_task, recv_task],
            return_when=asyncio.FIRST_COMPLETED,
        )
        for t in pending:
            t.cancel()
    except WebSocketDisconnect:
        pass
    finally:
        await broker.unsubscribe(topic, queue)
        logger.info("User %s disconnected from workspace %s", user_id, workspace_id)


@router.websocket("/api/ws/project/{workspace_id}/{project_id}")
async def project_ws(
    websocket: WebSocket,
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
    token: str = Query(...),
):
    """WebSocket endpoint for project-level real-time events."""
    user_id = await _authenticate_ws(token)
    if not user_id:
        await websocket.close(code=4001, reason="Unauthorized")
        return

    await websocket.accept()
    topic = f"project:{project_id}"
    queue: asyncio.Queue = asyncio.Queue(maxsize=100)

    await broker.subscribe(topic, queue)

    try:
        async def send_events():
            while True:
                event = await queue.get()
                try:
                    await websocket.send_json(event)
                except Exception:
                    break

        async def receive_messages():
            while True:
                data = await websocket.receive_text()
                try:
                    msg = json.loads(data)
                    if msg.get("type") == "ping":
                        await websocket.send_json({"type": "pong"})
                except (json.JSONDecodeError, KeyError):
                    pass

        send_task = asyncio.create_task(send_events())
        recv_task = asyncio.create_task(receive_messages())

        done, pending = await asyncio.wait(
            [send_task, recv_task],
            return_when=asyncio.FIRST_COMPLETED,
        )
        for t in pending:
            t.cancel()
    except WebSocketDisconnect:
        pass
    finally:
        await broker.unsubscribe(topic, queue)
