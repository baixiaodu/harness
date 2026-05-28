"""Project request/response schemas."""

import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class ProjectCreate(BaseModel):
    slug: str = Field(max_length=64, pattern=r"^[a-z0-9][a-z0-9-]*[a-z0-9]$")
    name: str = Field(max_length=128)
    description: str = ""
    repo_url: str = ""
    settings: dict = {}


class ProjectUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=128)
    description: str | None = None
    status: str | None = None  # active/archived
    repo_url: str | None = None
    settings: dict | None = None


class ProjectResponse(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    slug: str
    name: str
    description: str
    status: str
    repo_url: str
    settings: dict
    created_by: uuid.UUID | None
    created_at: datetime
    updated_at: datetime
    issue_count: int = 0

    model_config = {"from_attributes": True}
