"""Runtime (local execution node) model."""

import uuid
from datetime import datetime

from sqlalchemy import ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from harness_platform.models.base import Base, TimestampMixin, UUIDMixin


class Runtime(UUIDMixin, Base, TimestampMixin):
    __tablename__ = "runtimes"
    __table_args__ = (UniqueConstraint("workspace_id", "daemon_id", "provider"),)

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    daemon_id: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    runtime_mode: Mapped[str] = mapped_column(String(32), default="local")
    provider: Mapped[str] = mapped_column(String(32), default="harness")
    status: Mapped[str] = mapped_column(String(32), default="offline")
    device_info: Mapped[dict] = mapped_column(JSONB, default=dict)
    extra: Mapped[dict] = mapped_column(JSONB, default=dict)
    last_seen_at: Mapped[datetime | None] = mapped_column(nullable=True)
    timezone: Mapped[str] = mapped_column(String(64), default="UTC")
    owner_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )

    # Relationships
    workspace = relationship("Workspace", back_populates="runtimes")
    owner = relationship("User", back_populates="runtimes")
