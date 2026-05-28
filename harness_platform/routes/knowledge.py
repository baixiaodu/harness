"""Knowledge base CRUD and search routes."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from harness_platform.auth.dependencies import get_current_user, require_workspace_member
from harness_platform.database import get_db
from harness_platform.models.knowledge import KnowledgeEntry
from harness_platform.models.user import User
from harness_platform.schemas.knowledge import (
    KnowledgeCreate,
    KnowledgeResponse,
    KnowledgeSearchResult,
    KnowledgeUpdate,
)

router = APIRouter()


def _entry_response(entry: KnowledgeEntry) -> KnowledgeResponse:
    return KnowledgeResponse(
        id=entry.id,
        workspace_id=entry.workspace_id,
        project_id=entry.project_id,
        title=entry.title,
        content=entry.content,
        source_type=entry.source_type,
        source_id=entry.source_id,
        source_name=entry.source_name,
        issue_id=entry.issue_id,
        tags=entry.tags or [],
        metadata=entry.metadata_ or {},
        created_at=entry.created_at,
        updated_at=entry.updated_at,
    )


@router.get("/{workspace_id}/knowledge", response_model=KnowledgeSearchResult)
async def search_knowledge(
    workspace_id: uuid.UUID,
    q: str | None = Query(None),
    source_type: str | None = None,
    project_id: uuid.UUID | None = None,
    tag: str | None = None,
    limit: int = Query(default=20, le=100),
    offset: int = 0,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Search knowledge base with full-text search and filters."""
    await require_workspace_member(workspace_id, user, db)

    query = select(KnowledgeEntry).where(KnowledgeEntry.workspace_id == workspace_id)

    if q:
        # Use PostgreSQL full-text search
        query = query.where(
            KnowledgeEntry.search_vector.match(q, postgresql_regconfig="english")
        )
    if source_type:
        query = query.where(KnowledgeEntry.source_type == source_type)
    if project_id:
        query = query.where(KnowledgeEntry.project_id == project_id)
    if tag:
        query = query.where(KnowledgeEntry.tags.contains([tag]))

    # Count
    count_query = select(func.count()).select_from(query.subquery())
    total = (await db.execute(count_query)).scalar() or 0

    # Paginate
    query = query.order_by(KnowledgeEntry.created_at.desc()).offset(offset).limit(limit)
    result = await db.execute(query)
    entries = result.scalars().all()

    return KnowledgeSearchResult(
        total=total,
        entries=[_entry_response(e) for e in entries],
    )


@router.post(
    "/{workspace_id}/knowledge",
    response_model=KnowledgeResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_knowledge(
    workspace_id: uuid.UUID,
    body: KnowledgeCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Add a knowledge entry."""
    await require_workspace_member(workspace_id, user, db)

    entry = KnowledgeEntry(
        workspace_id=workspace_id,
        project_id=body.project_id,
        title=body.title,
        content=body.content,
        source_type=body.source_type,
        source_id=user.id,
        source_name=user.display_name,
        issue_id=body.issue_id,
        tags=body.tags,
        metadata_=body.metadata,
    )
    db.add(entry)
    await db.flush()
    return _entry_response(entry)


@router.get("/{workspace_id}/knowledge/{entry_id}", response_model=KnowledgeResponse)
async def get_knowledge(
    workspace_id: uuid.UUID,
    entry_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Get a knowledge entry."""
    await require_workspace_member(workspace_id, user, db)
    result = await db.execute(select(KnowledgeEntry).where(KnowledgeEntry.id == entry_id))
    entry = result.scalar_one_or_none()
    if not entry or entry.workspace_id != workspace_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)
    return _entry_response(entry)


@router.patch("/{workspace_id}/knowledge/{entry_id}", response_model=KnowledgeResponse)
async def update_knowledge(
    workspace_id: uuid.UUID,
    entry_id: uuid.UUID,
    body: KnowledgeUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Update a knowledge entry."""
    await require_workspace_member(workspace_id, user, db)
    result = await db.execute(select(KnowledgeEntry).where(KnowledgeEntry.id == entry_id))
    entry = result.scalar_one_or_none()
    if not entry or entry.workspace_id != workspace_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)

    if body.title is not None:
        entry.title = body.title
    if body.content is not None:
        entry.content = body.content
    if body.tags is not None:
        entry.tags = body.tags
    if body.metadata is not None:
        entry.metadata_ = body.metadata
    await db.flush()
    return _entry_response(entry)


@router.delete("/{workspace_id}/knowledge/{entry_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_knowledge(
    workspace_id: uuid.UUID,
    entry_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Delete a knowledge entry."""
    await require_workspace_member(workspace_id, user, db)
    result = await db.execute(select(KnowledgeEntry).where(KnowledgeEntry.id == entry_id))
    entry = result.scalar_one_or_none()
    if entry and entry.workspace_id == workspace_id:
        await db.delete(entry)
