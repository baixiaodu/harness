"""Workspace request/response schemas."""

import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class WorkspaceCreate(BaseModel):
    slug: str = Field(max_length=64, pattern=r"^[a-z0-9][a-z0-9-]*[a-z0-9]$")
    name: str = Field(max_length=128)
    description: str = ""


class WorkspaceUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=128)
    description: str | None = None
    settings: dict | None = None


class WorkspaceResponse(BaseModel):
    id: uuid.UUID
    slug: str
    name: str
    description: str
    settings: dict
    created_by: uuid.UUID | None
    created_at: datetime
    updated_at: datetime
    member_count: int = 0
    project_count: int = 0
    agent_count: int = 0

    model_config = {"from_attributes": True}


class MemberInvite(BaseModel):
    email: str
    role: str = "member"  # owner/admin/member


class MemberResponse(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    workspace_id: uuid.UUID
    role: str
    display_name: str = ""
    email: str = ""
    avatar_url: str = ""

    model_config = {"from_attributes": True}


class MemberUpdate(BaseModel):
    role: str  # owner/admin/member
