"""Runtime request/response schemas."""

import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class RuntimeEntry(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    provider: str = "harness"
    device_info: dict = Field(default_factory=dict)


class RuntimeRegisterRequest(BaseModel):
    workspace_id: uuid.UUID
    daemon_id: str = Field(min_length=1, max_length=64)
    runtime_mode: str = "local"
    timezone: str = "UTC"
    runtimes: list[RuntimeEntry]


class RuntimeHeartbeatResponse(BaseModel):
    id: uuid.UUID
    status: str
    last_seen_at: datetime | None


class RuntimeResponse(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    daemon_id: str
    name: str
    runtime_mode: str
    provider: str
    status: str
    device_info: dict
    extra: dict
    timezone: str
    last_seen_at: datetime | None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class RuntimeDeregisterRequest(BaseModel):
    runtime_ids: list[uuid.UUID]
