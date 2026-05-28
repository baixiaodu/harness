"""Knowledge entry request/response schemas."""

import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class KnowledgeCreate(BaseModel):
    title: str = Field(max_length=512)
    content: str
    source_type: str  # agent_output/decision/summary/wiki/manual
    project_id: uuid.UUID | None = None
    issue_id: uuid.UUID | None = None
    tags: list[str] = []
    metadata: dict = {}


class KnowledgeUpdate(BaseModel):
    title: str | None = Field(default=None, max_length=512)
    content: str | None = None
    tags: list[str] | None = None
    metadata: dict | None = None


class KnowledgeResponse(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    project_id: uuid.UUID | None
    title: str
    content: str
    source_type: str
    source_id: uuid.UUID | None
    source_name: str | None
    issue_id: uuid.UUID | None
    tags: list[str]
    metadata: dict
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class KnowledgeSearchResult(BaseModel):
    total: int
    entries: list[KnowledgeResponse]
