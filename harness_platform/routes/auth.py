"""Auth routes: login, PAT management."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from harness_platform.auth.dependencies import get_current_user, get_current_user_id
from harness_platform.auth.jwt import create_access_token
from harness_platform.auth.tokens import create_pat, revoke_token
from harness_platform.database import get_db
from harness_platform.models.token import ApiToken
from harness_platform.models.user import User
from harness_platform.schemas.auth import (
    CreatePATRequest,
    LoginRequest,
    LoginResponse,
    PATResponse,
    UserBrief,
)

router = APIRouter()


@router.post("/login", response_model=LoginResponse)
async def login(body: LoginRequest, db: AsyncSession = Depends(get_db)):
    """Authenticate with email and password, receive JWT."""
    import hashlib

    result = await db.execute(select(User).where(User.email == body.email))
    user = result.scalar_one_or_none()

    # Development fallback: auto-create user on first login
    if not user:
        user = User(
            email=body.email,
            password_hash=hashlib.sha256(body.password.encode()).hexdigest(),
            display_name=body.email.split("@")[0],
        )
        db.add(user)
        await db.commit()
        await db.refresh(user)

    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")

    # Simple password check (in production, use passlib/bcrypt)
    password_hash = hashlib.sha256(body.password.encode()).hexdigest()
    if user.password_hash != password_hash:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")

    token = create_access_token(user.id, user.email)
    return LoginResponse(
        access_token=token,
        user=UserBrief(
            id=user.id,
            email=user.email,
            display_name=user.display_name,
            avatar_url=user.avatar_url,
        ),
    )


@router.post("/token", response_model=PATResponse)
async def create_personal_token(
    body: CreatePATRequest,
    user_id=Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
):
    """Create a Personal Access Token."""
    record, raw_token = await create_pat(
        db, user_id, name=body.name, expires_days=body.expires_days
    )
    return PATResponse(
        id=record.id,
        name=record.name,
        token=raw_token,
        created_at=record.created_at,
    )


@router.delete("/token/{token_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_personal_token(
    token_id,
    user_id=Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
):
    """Revoke a Personal Access Token."""
    revoked = await revoke_token(db, token_id)
    if not revoked:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Token not found")


@router.get("/me", response_model=UserBrief)
async def get_me(user: User = Depends(get_current_user)):
    """Get current user info."""
    return UserBrief(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        avatar_url=user.avatar_url,
    )
