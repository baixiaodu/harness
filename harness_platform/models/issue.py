"""Issue and comment models."""

from datetime import datetime
import uuid

from sqlalchemy import (
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from harness_platform.models.base import Base, TimestampMixin, UUIDMixin


class Issue(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "issues"
    __table_args__ = (
        UniqueConstraint("project_id", "number"),
        Index("idx_issues_assignee", "assignee_id", postgresql_where="assignee_type = 'agent'"),
        Index("idx_issues_status", "project_id", "status"),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    number: Mapped[int] = mapped_column(Integer, autoincrement=True)
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(32), default="open")
    # open, queued, running, completed, failed, cancelled
    priority: Mapped[str] = mapped_column(String(16), default="medium")
    # critical, high, medium, low
    issue_type: Mapped[str] = mapped_column(String(32), default="task")
    # task, bug, feature, epic
    assignee_type: Mapped[str | None] = mapped_column(String(16), nullable=True)
    # 'human' or 'agent', NULL = unassigned
    assignee_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    reporter_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    labels: Mapped[dict] = mapped_column(JSONB, default=list)
    metadata_: Mapped[dict] = mapped_column("metadata", JSONB, default=dict)
    due_date: Mapped[datetime | None] = mapped_column(nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(nullable=True)

    # Relationships
    project = relationship("Project", back_populates="issues")
    comments = relationship("Comment", back_populates="issue", lazy="selectin")


class Comment(UUIDMixin, Base):
    __tablename__ = "comments"

    issue_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("issues.id", ondelete="CASCADE"), nullable=False)
    author_type: Mapped[str] = mapped_column(String(16), nullable=False)  # human/agent
    author_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    comment_type: Mapped[str] = mapped_column(String(32), default="comment")
    # comment, system, status_change, knowledge
    metadata_: Mapped[dict] = mapped_column("metadata", JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(default=lambda: datetime.utcnow())

    # Relationships
    issue = relationship("Issue", back_populates="comments")
