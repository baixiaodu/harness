"""Knowledge entry model with full-text search."""

from datetime import datetime
import uuid

from sqlalchemy import ForeignKey, Index, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column

from harness_platform.models.base import Base, UUIDMixin


class KnowledgeEntry(UUIDMixin, Base):
    __tablename__ = "knowledge_entries"

    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False)
    project_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("projects.id", ondelete="SET NULL"), nullable=True)
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    source_type: Mapped[str] = mapped_column(String(32), nullable=False)
    # agent_output, decision, summary, wiki, manual
    source_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    source_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    issue_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("issues.id", ondelete="SET NULL"), nullable=True)
    tags: Mapped[dict] = mapped_column(JSONB, default=list)
    search_vector = mapped_column(
        TSVECTOR,
        nullable=True,
    )
    metadata_: Mapped[dict] = mapped_column("metadata", JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(default=lambda: datetime.utcnow())
    updated_at: Mapped[datetime] = mapped_column(
        default=lambda: datetime.utcnow(),
        onupdate=lambda: datetime.utcnow(),
    )


# GIN index for full-text search
Index("idx_knowledge_search", KnowledgeEntry.search_vector, postgresql_using="gin")
