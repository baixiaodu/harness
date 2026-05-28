"""Activity feed model (denormalized for performance)."""

from datetime import datetime
import uuid

from sqlalchemy import ForeignKey, Index, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from harness_platform.models.base import Base, UUIDMixin


class Activity(UUIDMixin, Base):
    __tablename__ = "activities"
    __table_args__ = (
        Index("idx_activities_workspace", "workspace_id", "created_at"),
        Index("idx_activities_project", "project_id", "created_at"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False)
    project_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("projects.id", ondelete="SET NULL"), nullable=True)
    issue_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("issues.id", ondelete="SET NULL"), nullable=True)
    actor_type: Mapped[str] = mapped_column(String(16), nullable=False)  # human/agent
    actor_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    actor_name: Mapped[str] = mapped_column(String(128), nullable=False)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    # created_issue, assigned, started, completed, commented, contributed_knowledge
    description: Mapped[str] = mapped_column(Text, nullable=False)
    metadata_: Mapped[dict] = mapped_column("metadata", JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        default=lambda: datetime.utcnow(),
        index=True,
    )
