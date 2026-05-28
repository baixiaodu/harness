"""Issue CRUD and assignment routes."""

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from harness_platform.auth.dependencies import get_current_user, require_workspace_member
from harness_platform.database import get_db
from harness_platform.models.agent import Agent
from harness_platform.models.issue import Comment, Issue
from harness_platform.models.user import User
from harness_platform.schemas.issue import (
    CommentCreate,
    CommentResponse,
    IssueAssign,
    IssueCreate,
    IssueResponse,
    IssueStatusChange,
    IssueUpdate,
)

router = APIRouter()


async def _issue_response(issue: Issue, db: AsyncSession) -> IssueResponse:
    """Build IssueResponse with assignee name."""
    assignee_name = None
    if issue.assignee_id:
        if issue.assignee_type == "agent":
            result = await db.execute(select(Agent).where(Agent.id == issue.assignee_id))
            a = result.scalar_one_or_none()
            assignee_name = a.display_name if a else None
        elif issue.assignee_type == "human":
            result = await db.execute(select(User).where(User.id == issue.assignee_id))
            u = result.scalar_one_or_none()
            assignee_name = u.display_name if u else None

    return IssueResponse(
        id=issue.id,
        project_id=issue.project_id,
        number=issue.number,
        title=issue.title,
        description=issue.description,
        status=issue.status,
        priority=issue.priority,
        issue_type=issue.issue_type,
        assignee_type=issue.assignee_type,
        assignee_id=issue.assignee_id,
        assignee_name=assignee_name,
        reporter_id=issue.reporter_id,
        labels=issue.labels or [],
        metadata=issue.metadata_ or {},
        due_date=issue.due_date,
        started_at=issue.started_at,
        completed_at=issue.completed_at,
        created_at=issue.created_at,
        updated_at=issue.updated_at,
    )


@router.get("/{workspace_id}/projects/{project_id}/issues", response_model=list[IssueResponse])
async def list_issues(
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
    status_filter: str | None = Query(None, alias="status"),
    assignee_id: uuid.UUID | None = None,
    priority: str | None = None,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List issues in a project with optional filters."""
    await require_workspace_member(workspace_id, user, db)
    query = select(Issue).where(Issue.project_id == project_id)
    if status_filter:
        query = query.where(Issue.status == status_filter)
    if assignee_id:
        query = query.where(Issue.assignee_id == assignee_id)
    if priority:
        query = query.where(Issue.priority == priority)
    query = query.order_by(Issue.number.desc())

    result = await db.execute(query)
    issues = result.scalars().all()
    return [await _issue_response(i, db) for i in issues]


@router.post(
    "/{workspace_id}/projects/{project_id}/issues",
    response_model=IssueResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_issue(
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
    body: IssueCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Create an issue in a project."""
    await require_workspace_member(workspace_id, user, db)

    # Auto-increment issue number per project
    max_num = (await db.execute(
        select(func.coalesce(func.max(Issue.number), 0)).where(Issue.project_id == project_id)
    )).scalar()

    issue = Issue(
        project_id=project_id,
        number=max_num + 1,
        title=body.title,
        description=body.description,
        priority=body.priority,
        issue_type=body.issue_type,
        labels=body.labels,
        due_date=body.due_date,
        reporter_id=user.id,
    )
    db.add(issue)
    await db.flush()
    return await _issue_response(issue, db)


@router.get("/{workspace_id}/projects/{project_id}/issues/{issue_id}", response_model=IssueResponse)
async def get_issue(
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
    issue_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Get issue details."""
    await require_workspace_member(workspace_id, user, db)
    result = await db.execute(select(Issue).where(Issue.id == issue_id))
    issue = result.scalar_one_or_none()
    if not issue or issue.project_id != project_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)
    return await _issue_response(issue, db)


@router.patch("/{workspace_id}/projects/{project_id}/issues/{issue_id}", response_model=IssueResponse)
async def update_issue(
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
    issue_id: uuid.UUID,
    body: IssueUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Update an issue."""
    await require_workspace_member(workspace_id, user, db)
    result = await db.execute(select(Issue).where(Issue.id == issue_id))
    issue = result.scalar_one_or_none()
    if not issue or issue.project_id != project_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)

    for field, value in body.model_dump(exclude_unset=True).items():
        if field == "labels":
            issue.labels = value
        else:
            setattr(issue, field, value)
    await db.flush()
    return await _issue_response(issue, db)


@router.post("/{workspace_id}/projects/{project_id}/issues/{issue_id}/assign", response_model=IssueResponse)
async def assign_issue(
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
    issue_id: uuid.UUID,
    body: IssueAssign,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Assign an issue to a human or agent."""
    await require_workspace_member(workspace_id, user, db)
    result = await db.execute(select(Issue).where(Issue.id == issue_id))
    issue = result.scalar_one_or_none()
    if not issue:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)

    issue.assignee_type = body.assignee_type
    issue.assignee_id = body.assignee_id
    if body.assignee_type == "agent" and issue.status == "open":
        issue.status = "queued"
    await db.flush()
    return await _issue_response(issue, db)


@router.post("/{workspace_id}/projects/{project_id}/issues/{issue_id}/status", response_model=IssueResponse)
async def change_issue_status(
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
    issue_id: uuid.UUID,
    body: IssueStatusChange,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Change issue status."""
    await require_workspace_member(workspace_id, user, db)
    result = await db.execute(select(Issue).where(Issue.id == issue_id))
    issue = result.scalar_one_or_none()
    if not issue:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)

    now = datetime.utcnow()
    if body.status == "running" and not issue.started_at:
        issue.started_at = now
    elif body.status == "completed":
        issue.completed_at = now
    issue.status = body.status
    await db.flush()
    return await _issue_response(issue, db)


# --- Comments ---

@router.get("/{workspace_id}/projects/{project_id}/issues/{issue_id}/comments", response_model=list[CommentResponse])
async def list_comments(
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
    issue_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List comments on an issue."""
    await require_workspace_member(workspace_id, user, db)
    result = await db.execute(
        select(Comment).where(Comment.issue_id == issue_id).order_by(Comment.created_at)
    )
    comments = result.scalars().all()
    responses = []
    for c in comments:
        author_name = None
        if c.author_type == "human":
            u = (await db.execute(select(User).where(User.id == c.author_id))).scalar_one_or_none()
            author_name = u.display_name if u else None
        elif c.author_type == "agent":
            a = (await db.execute(select(Agent).where(Agent.id == c.author_id))).scalar_one_or_none()
            author_name = a.display_name if a else None
        responses.append(CommentResponse(
            id=c.id, issue_id=c.issue_id, author_type=c.author_type,
            author_id=c.author_id, author_name=author_name,
            content=c.content, comment_type=c.comment_type,
            metadata=c.metadata_ or {}, created_at=c.created_at,
        ))
    return responses


@router.post(
    "/{workspace_id}/projects/{project_id}/issues/{issue_id}/comments",
    response_model=CommentResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_comment(
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
    issue_id: uuid.UUID,
    body: CommentCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Add a comment to an issue."""
    await require_workspace_member(workspace_id, user, db)
    comment = Comment(
        issue_id=issue_id,
        author_type="human",
        author_id=user.id,
        content=body.content,
        comment_type=body.comment_type,
    )
    db.add(comment)
    await db.flush()
    return CommentResponse(
        id=comment.id, issue_id=comment.issue_id, author_type=comment.author_type,
        author_id=comment.author_id, author_name=user.display_name,
        content=comment.content, comment_type=comment.comment_type,
        metadata={}, created_at=comment.created_at,
    )
