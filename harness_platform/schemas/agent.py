"""Agent request/response schemas."""

import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class AgentRegister(BaseModel):
    name: str = Field(max_length=128)
    display_name: str = Field(max_length=128)
    description: str = ""
    runtime: str = Field(max_length=32)  # harness/claude-code/codex/cursor/custom
    capabilities: list[str] = []
    config: dict = {}


class AgentUpdate(BaseModel):
    display_name: str | None = None
    description: str | None = None
    capabilities: list[str] | None = None
    config: dict | None = None


class AgentResponse(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    name: str
    display_name: str
    description: str
    runtime: str
    capabilities: list[str]
    status: str  # online/offline/busy/error
    config: dict
    created_by: uuid.UUID | None
    created_at: datetime
    updated_at: datetime
    daemon_count: int = 0

    model_config = {"from_attributes": True}


class AgentRegisterResponse(BaseModel):
    agent: AgentResponse
    daemon_token: str  # Only shown once at registration


class DaemonResponse(BaseModel):
    id: uuid.UUID
    agent_id: uuid.UUID
    hostname: str
    status: str
    connected_at: datetime | None
    last_ping: datetime | None

    model_config = {"from_attributes": True}


class WorkloadResponse(BaseModel):
    agent_id: uuid.UUID
    agent_name: str
    status: str
    active_tasks: int
    max_tasks: int
    total_completed: int
    total_failed: int
