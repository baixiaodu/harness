"""Knowledge indexer: maintains full-text search vectors for knowledge entries."""

import logging
import uuid

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from harness_platform.models.knowledge import KnowledgeEntry

logger = logging.getLogger(__name__)


async def update_search_vector(db: AsyncSession, entry_id: uuid.UUID) -> None:
    """Update the tsvector search vector for a knowledge entry.

    Uses PostgreSQL's to_tsvector to generate the search vector from
    title (weight A) and content (weight B).
    """
    from sqlalchemy import text

    await db.execute(
        text("""
            UPDATE knowledge_entries
            SET search_vector =
                setweight(to_tsvector('english', COALESCE(title, '')), 'A') ||
                setweight(to_tsvector('english', COALESCE(content, '')), 'B')
            WHERE id = :entry_id
        """),
        {"entry_id": entry_id},
    )
    await db.commit()
