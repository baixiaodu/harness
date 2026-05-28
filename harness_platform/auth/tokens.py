"""PAT and Daemon token management."""

import hashlib
import secrets
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from harness_platform.models.token import ApiToken

PAT_PREFIX = "hpat_"
DAEMON_TOKEN_PREFIX = "hdtk_"


def _hash_token(token: str) -> str:
    """Hash a token for storage using SHA-256."""
    return hashlib.sha256(token.encode()).hexdigest()


def generate_pat() -> str:
    """Generate a Personal Access Token."""
    return f"{PAT_PREFIX}{secrets.token_urlsafe(32)}"


def generate_daemon_token() -> str:
    """Generate a Daemon token."""
    return f"{DAEMON_TOKEN_PREFIX}{secrets.token_urlsafe(32)}"


async def create_pat(
    db: AsyncSession,
    user_id: uuid.UUID,
    name: str = "default",
    expires_days: int | None = None,
) -> tuple[ApiToken, str]:
    """Create a PAT for a user. Returns (db_record, raw_token)."""
    raw_token = generate_pat()
    token_hash = _hash_token(raw_token)
    expires_at = None
    if expires_days:
        expires_at = datetime.utcnow() + timedelta(days=expires_days)

    record = ApiToken(
        user_id=user_id,
        token_hash=token_hash,
        token_type="pat",
        name=name,
        expires_at=expires_at,
    )
    db.add(record)
    return record, raw_token


async def create_daemon_token(
    db: AsyncSession,
    agent_id: uuid.UUID,
) -> tuple[ApiToken, str]:
    """Create a daemon token for an agent. Returns (db_record, raw_token)."""
    raw_token = generate_daemon_token()
    token_hash = _hash_token(raw_token)

    record = ApiToken(
        agent_id=agent_id,
        token_hash=token_hash,
        token_type="daemon",
        name=f"daemon-{agent_id.hex[:8]}",
    )
    db.add(record)
    return record, raw_token


async def validate_token(
    db: AsyncSession,
    raw_token: str,
    token_type: str,
) -> ApiToken | None:
    """Validate a token and return the DB record if valid."""
    token_hash = _hash_token(raw_token)
    result = await db.execute(
        select(ApiToken).where(
            ApiToken.token_hash == token_hash,
            ApiToken.token_type == token_type,
        )
    )
    record = result.scalar_one_or_none()
    if record is None:
        return None
    # Check expiry
    if record.expires_at and record.expires_at < datetime.utcnow():
        return None
    # Update last_used
    record.last_used = datetime.utcnow()
    return record


async def revoke_token(db: AsyncSession, token_id: uuid.UUID) -> bool:
    """Revoke a token by ID."""
    result = await db.execute(select(ApiToken).where(ApiToken.id == token_id))
    record = result.scalar_one_or_none()
    if record:
        await db.delete(record)
        return True
    return False
