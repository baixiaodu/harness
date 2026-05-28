"""Workspace CRUD routes."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from harness_platform.auth.dependencies import (
    get_current_user,
    get_current_user_id,
    require_workspace_admin,
    require_workspace_member,
)
from harness_platform.database import get_db
from harness_platform.models.agent import Agent
from harness_platform.models.project import Project
from harness_platform.models.user import User
from harness_platform.models.workspace import Workspace, WorkspaceMember
from harness_platform.schemas.workspace import (
    MemberInvite,
    MemberResponse,
    MemberUpdate,
    WorkspaceCreate,
    WorkspaceResponse,
    WorkspaceUpdate,
)

router = APIRouter()


async def _workspace_response(ws: Workspace, db: AsyncSession) -> WorkspaceResponse:
    """Build WorkspaceResponse with counts."""
    member_count = (await db.execute(
        select(func.count()).where(WorkspaceMember.workspace_id == ws.id)
    )).scalar() or 0
    project_count = (await db.execute(
        select(func.count()).where(Project.workspace_id == ws.id)
    )).scalar() or 0
    agent_count = (await db.execute(
        select(func.count()).where(Agent.workspace_id == ws.id)
    )).scalar() or 0
    return WorkspaceResponse(
        id=ws.id,
        slug=ws.slug,
        name=ws.name,
        description=ws.description,
        settings=ws.settings or {},
        created_by=ws.created_by,
        created_at=ws.created_at,
        updated_at=ws.updated_at,
        member_count=member_count,
        project_count=project_count,
        agent_count=agent_count,
    )


@router.get("", response_model=list[WorkspaceResponse])
async def list_workspaces(
    user_id=Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
):
    """List workspaces the current user belongs to."""
    result = await db.execute(
        select(Workspace)
        .join(WorkspaceMember)
        .where(WorkspaceMember.user_id == user_id)
    )
    workspaces = result.scalars().all()
    return [await _workspace_response(ws, db) for ws in workspaces]


@router.post("", response_model=WorkspaceResponse, status_code=status.HTTP_201_CREATED)
async def create_workspace(
    body: WorkspaceCreate,
    user_id=Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
):
    """Create a new workspace."""
    # Check slug uniqueness
    existing = await db.execute(select(Workspace).where(Workspace.slug == body.slug))
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Slug already taken")

    ws = Workspace(slug=body.slug, name=body.name, description=body.description, created_by=user_id)
    db.add(ws)
    await db.flush()

    # Creator becomes owner
    membership = WorkspaceMember(workspace_id=ws.id, user_id=user_id, role="owner")
    db.add(membership)
    await db.flush()

    return await _workspace_response(ws, db)


@router.get("/{workspace_id}", response_model=WorkspaceResponse)
async def get_workspace(
    workspace_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Get workspace details."""
    await require_workspace_member(workspace_id, user, db)
    result = await db.execute(select(Workspace).where(Workspace.id == workspace_id))
    ws = result.scalar_one_or_none()
    if not ws:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Workspace not found")
    return await _workspace_response(ws, db)


@router.patch("/{workspace_id}", response_model=WorkspaceResponse)
async def update_workspace(
    workspace_id: uuid.UUID,
    body: WorkspaceUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Update workspace."""
    await require_workspace_admin(workspace_id, user, db)
    result = await db.execute(select(Workspace).where(Workspace.id == workspace_id))
    ws = result.scalar_one_or_none()
    if not ws:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)

    if body.name is not None:
        ws.name = body.name
    if body.description is not None:
        ws.description = body.description
    if body.settings is not None:
        ws.settings = body.settings
    await db.flush()
    return await _workspace_response(ws, db)


@router.delete("/{workspace_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_workspace(
    workspace_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Delete (archive) a workspace. Only owners can do this."""
    await require_workspace_admin(workspace_id, user, db)
    result = await db.execute(select(Workspace).where(Workspace.id == workspace_id))
    ws = result.scalar_one_or_none()
    if ws:
        await db.delete(ws)


# --- Members ---

@router.get("/{workspace_id}/members", response_model=list[MemberResponse])
async def list_members(
    workspace_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List workspace members."""
    await require_workspace_member(workspace_id, user, db)
    result = await db.execute(
        select(WorkspaceMember).where(WorkspaceMember.workspace_id == workspace_id)
    )
    members = result.scalars().all()
    responses = []
    for m in members:
        user_result = await db.execute(select(User).where(User.id == m.user_id))
        u = user_result.scalar_one_or_none()
        responses.append(MemberResponse(
            id=m.id,
            user_id=m.user_id,
            workspace_id=m.workspace_id,
            role=m.role,
            display_name=u.display_name if u else "",
            email=u.email if u else "",
            avatar_url=u.avatar_url if u else "",
        ))
    return responses


@router.post("/{workspace_id}/members", response_model=MemberResponse, status_code=status.HTTP_201_CREATED)
async def invite_member(
    workspace_id: uuid.UUID,
    body: MemberInvite,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Invite a member to the workspace."""
    await require_workspace_admin(workspace_id, user, db)
    target = (await db.execute(select(User).where(User.email == body.email))).scalar_one_or_none()
    if not target:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    existing = (await db.execute(
        select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.user_id == target.id,
        )
    )).scalar_one_or_none()
    if existing:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Already a member")

    membership = WorkspaceMember(workspace_id=workspace_id, user_id=target.id, role=body.role)
    db.add(membership)
    await db.flush()
    return MemberResponse(
        id=membership.id,
        user_id=target.id,
        workspace_id=workspace_id,
        role=body.role,
        display_name=target.display_name,
        email=target.email,
        avatar_url=target.avatar_url,
    )


@router.delete("/{workspace_id}/members/{member_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_member(
    workspace_id: uuid.UUID,
    member_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Remove a member from the workspace."""
    await require_workspace_admin(workspace_id, user, db)
    result = await db.execute(
        select(WorkspaceMember).where(WorkspaceMember.id == member_id)
    )
    membership = result.scalar_one_or_none()
    if membership:
        await db.delete(membership)


@router.patch("/{workspace_id}/members/{member_id}", response_model=MemberResponse)
async def update_member_role(
    workspace_id: uuid.UUID,
    member_id: uuid.UUID,
    body: MemberUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Update a member's role."""
    await require_workspace_admin(workspace_id, user, db)
    result = await db.execute(
        select(WorkspaceMember).where(WorkspaceMember.id == member_id)
    )
    membership = result.scalar_one_or_none()
    if not membership:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)
    membership.role = body.role
    await db.flush()
    target = (await db.execute(select(User).where(User.id == membership.user_id))).scalar_one_or_none()
    return MemberResponse(
        id=membership.id,
        user_id=membership.user_id,
        workspace_id=workspace_id,
        role=membership.role,
        display_name=target.display_name if target else "",
        email=target.email if target else "",
        avatar_url=target.avatar_url if target else "",
    )
