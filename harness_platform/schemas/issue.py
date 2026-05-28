"""Issue and comment request/response schemas."""

import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class IssueCreate(BaseModel):
    title: str = Field(max_length=512)
    description: str = ""
    priority: str = "medium"  # critical/high/medium/low
    issue_type: str = "task"  # task/bug/feature/epic
    labels: list[str] = []
    due_date: datetime | None = None


class IssueUpdate(BaseModel):
    title: str | None = Field(default=None, max_length=512)
    description: str | None = None
    priority: str | None = None
    issue_type: str | None = None
    labels: list[str] | None = None
    due_date: datetime | None = None


class IssueAssign(BaseModel):
    assignee_type: str  # human or agent
    assignee_id: uuid.UUID


class IssueStatusChange(BaseModel):
    status: str  # open/queued/running/completed/failed/cancelled


class IssueResponse(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    number: int
    title: str
    description: str
    status: str
    priority: str
    issue_type: str
    assignee_type: str | None
    assignee_id: uuid.UUID | None
    assignee_name: str | None = None
    reporter_id: uuid.UUID | None
    labels: list[str]
    metadata: dict
    due_date: datetime | None
    started_at: datetime | None
    completed_at: datetime | None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class CommentCreate(BaseModel):
    content: str
    comment_type: str = "comment"  # comment/system/status_change/knowledge


class CommentResponse(BaseModel):
    id: uuid.UUID
    issue_id: uuid.UUID
    author_type: str
    author_id: uuid.UUID
    author_name: str | None = None
    content: str
    comment_type: str
    metadata: dict
    created_at: datetime

    model_config = {"from_attributes": True}
