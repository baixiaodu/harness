"""Project CRUD routes."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from harness_platform.auth.dependencies import (
    get_current_user,
    require_workspace_admin,
    require_workspace_member,
)
from harness_platform.database import get_db
from harness_platform.models.issue import Issue
from harness_platform.models.project import Project
from harness_platform.models.user import User
from harness_platform.schemas.project import ProjectCreate, ProjectResponse, ProjectUpdate

router = APIRouter()


@router.get("/{workspace_id}/projects", response_model=list[ProjectResponse])
async def list_projects(
    workspace_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List projects in a workspace."""
    await require_workspace_member(workspace_id, user, db)
    result = await db.execute(
        select(Project).where(Project.workspace_id == workspace_id)
    )
    projects = result.scalars().all()
    responses = []
    for p in projects:
        count = (await db.execute(
            select(func.count()).where(Issue.project_id == p.id)
        )).scalar() or 0
        responses.append(ProjectResponse(
            id=p.id, workspace_id=p.workspace_id, slug=p.slug, name=p.name,
            description=p.description, status=p.status, repo_url=p.repo_url,
            settings=p.settings or {}, created_by=p.created_by,
            created_at=p.created_at, updated_at=p.updated_at, issue_count=count,
        ))
    return responses


@router.post("/{workspace_id}/projects", response_model=ProjectResponse, status_code=status.HTTP_201_CREATED)
async def create_project(
    workspace_id: uuid.UUID,
    body: ProjectCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Create a project in a workspace."""
    await require_workspace_member(workspace_id, user, db)
    existing = (await db.execute(
        select(Project).where(Project.workspace_id == workspace_id, Project.slug == body.slug)
    )).scalar_one_or_none()
    if existing:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Project slug already taken")

    project = Project(
        workspace_id=workspace_id, slug=body.slug, name=body.name,
        description=body.description, repo_url=body.repo_url,
        settings=body.settings, created_by=user.id,
    )
    db.add(project)
    await db.flush()
    return ProjectResponse(
        id=project.id, workspace_id=project.workspace_id, slug=project.slug,
        name=project.name, description=project.description, status=project.status,
        repo_url=project.repo_url, settings=project.settings or {},
        created_by=project.created_by, created_at=project.created_at,
        updated_at=project.updated_at, issue_count=0,
    )


@router.get("/{workspace_id}/projects/{project_id}", response_model=ProjectResponse)
async def get_project(
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Get project details."""
    await require_workspace_member(workspace_id, user, db)
    result = await db.execute(select(Project).where(Project.id == project_id))
    p = result.scalar_one_or_none()
    if not p or p.workspace_id != workspace_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)
    count = (await db.execute(
        select(func.count()).where(Issue.project_id == p.id)
    )).scalar() or 0
    return ProjectResponse(
        id=p.id, workspace_id=p.workspace_id, slug=p.slug, name=p.name,
        description=p.description, status=p.status, repo_url=p.repo_url,
        settings=p.settings or {}, created_by=p.created_by,
        created_at=p.created_at, updated_at=p.updated_at, issue_count=count,
    )


@router.patch("/{workspace_id}/projects/{project_id}", response_model=ProjectResponse)
async def update_project(
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
    body: ProjectUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Update a project."""
    await require_workspace_admin(workspace_id, user, db)
    result = await db.execute(select(Project).where(Project.id == project_id))
    p = result.scalar_one_or_none()
    if not p or p.workspace_id != workspace_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)

    for field, value in body.model_dump(exclude_unset=True).items():
        setattr(p, field, value)
    await db.flush()

    count = (await db.execute(
        select(func.count()).where(Issue.project_id == p.id)
    )).scalar() or 0
    return ProjectResponse(
        id=p.id, workspace_id=p.workspace_id, slug=p.slug, name=p.name,
        description=p.description, status=p.status, repo_url=p.repo_url,
        settings=p.settings or {}, created_by=p.created_by,
        created_at=p.created_at, updated_at=p.updated_at, issue_count=count,
    )


@router.delete("/{workspace_id}/projects/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_project(
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Delete a project."""
    await require_workspace_admin(workspace_id, user, db)
    result = await db.execute(select(Project).where(Project.id == project_id))
    p = result.scalar_one_or_none()
    if p and p.workspace_id == workspace_id:
        await db.delete(p)
