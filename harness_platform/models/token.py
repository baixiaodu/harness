"""API token model."""

from datetime import datetime
import uuid

from sqlalchemy import ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from harness_platform.models.base import Base, UUIDMixin


class ApiToken(UUIDMixin, Base):
    __tablename__ = "api_tokens"

    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=True)
    agent_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("agents.id", ondelete="CASCADE"), nullable=True)
    token_hash: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    token_type: Mapped[str] = mapped_column(String(16), nullable=False)  # jwt, pat, daemon
    name: Mapped[str] = mapped_column(String(128), default="")
    last_used: Mapped[datetime | None] = mapped_column(nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(nullable=True)
    created_at: Mapped[datetime] = mapped_column(default=lambda: datetime.utcnow())
