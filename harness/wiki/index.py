"""Wiki index operations — parse, update, rebuild wiki/index.md."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from harness.wiki.page import PageFrontmatter, parse_page


@dataclass
class IndexEntry:
    filename: str  # "ralph-engine.md"
    title: str
    type: str  # entity | concept | synthesis
    tags: list[str] = field(default_factory=list)
    sources: list[str] = field(default_factory=list)
    updated: str = ""


def parse_index(index_path: Path) -> tuple[list[IndexEntry], dict]:
    """Parse wiki/index.md into entries and statistics.

    Returns (entries, stats) where stats has keys like total_pages, entity_pages, etc.
    """
    if not index_path.exists():
        return [], _empty_stats()

    text = index_path.read_text(encoding="utf-8")
    entries: list[IndexEntry] = []

    # Parse table rows: | [file.md](pages/file.md) | Title | type | tags | sources | date |
    for m in re.finditer(
        r"^\|\s*\[(.+?)\]\(pages/.+?\)\s*\|\s*(.+?)\s*\|\s*(.+?)\s*\|\s*(.+?)\s*\|\s*(.+?)\s*\|\s*(.*?)\s*\|",
        text,
        re.MULTILINE,
    ):
        filename = m.group(1)
        title = m.group(2).strip()
        entry_type = m.group(3).strip()
        tags_str = m.group(4).strip()
        sources_str = m.group(5).strip()
        updated = m.group(6).strip()

        # Skip header row
        if title == "Title" or filename == "Page":
            continue

        tags = [t.strip() for t in tags_str.split(",") if t.strip()] if tags_str != "—" else []
        sources = [s.strip() for s in sources_str.split(",") if s.strip()] if sources_str != "—" else []

        entries.append(IndexEntry(
            filename=filename,
            title=title,
            type=entry_type,
            tags=tags,
            sources=sources,
            updated=updated,
        ))

    # Parse statistics
    stats = _parse_statistics(text)
    return entries, stats


def write_index(index_path: Path, entries: list[IndexEntry]) -> None:
    """Atomically write index.md from entries."""
    stats = _compute_stats(entries)
    lines = ["# Wiki Index", ""]

    # Table header
    lines.append("| Page | Title | Type | Tags | Sources | Updated |")
    lines.append("|------|-------|------|------|---------|---------|")

    for e in entries:
        tags_str = ", ".join(e.tags) if e.tags else "—"
        sources_str = ", ".join(e.sources) if e.sources else "—"
        lines.append(
            f"| [{e.filename}](pages/{e.filename}) | {e.title} | {e.type} | {tags_str} | {sources_str} | {e.updated} |"
        )

    lines.append("")
    lines.append("## Statistics")
    lines.append("")
    lines.append(f"- Total pages: {stats['total_pages']}")
    lines.append(f"- Entity pages: {stats['entity_pages']}")
    lines.append(f"- Concept pages: {stats['concept_pages']}")
    lines.append(f"- Synthesis pages: {stats['synthesis_pages']}")
    lines.append(f"- Last updated: {stats['last_updated']}")
    lines.append("")

    content = "\n".join(lines)
    _atomic_write(index_path, content)


def add_entry(index_path: Path, entry: IndexEntry) -> None:
    """Add a new entry to the index."""
    entries, _ = parse_index(index_path)
    # Avoid duplicate filenames
    filenames = {e.filename for e in entries}
    if entry.filename not in filenames:
        entries.append(entry)
    write_index(index_path, entries)


def update_entry(index_path: Path, filename: str, **kwargs) -> None:
    """Update fields of an existing entry by filename."""
    entries, _ = parse_index(index_path)
    for e in entries:
        if e.filename == filename:
            for key, val in kwargs.items():
                if hasattr(e, key):
                    setattr(e, key, val)
            break
    write_index(index_path, entries)


def rebuild_index(pages_dir: Path, index_path: Path) -> int:
    """Rebuild index.md from pages/ directory. Returns number of entries."""
    entries: list[IndexEntry] = []

    if not pages_dir.exists():
        write_index(index_path, entries)
        return 0

    for page_file in sorted(pages_dir.glob("*.md")):
        if page_file.name.startswith(".") or page_file.name == ".gitkeep":
            continue
        try:
            fm, _ = parse_page(page_file)
            entries.append(IndexEntry(
                filename=page_file.name,
                title=fm.title or page_file.stem,
                type=fm.type or "concept",
                tags=fm.tags,
                sources=fm.sources,
                updated=fm.updated,
            ))
        except Exception:
            entries.append(IndexEntry(
                filename=page_file.name,
                title=page_file.stem,
                type="concept",
            ))

    write_index(index_path, entries)
    return len(entries)


def _parse_statistics(text: str) -> dict:
    stats = _empty_stats()
    for m in re.finditer(r"^- (Total|Entity|Concept|Synthesis) pages:\s*(\d+)", text, re.MULTILINE):
        key = m.group(1).lower() + "_pages"
        stats[key] = int(m.group(2))
    m = re.search(r"^- Last updated:\s*(.+)$", text, re.MULTILINE)
    if m:
        stats["last_updated"] = m.group(1).strip()
    return stats


def _compute_stats(entries: list[IndexEntry]) -> dict:
    stats = _empty_stats()
    stats["total_pages"] = len(entries)
    for e in entries:
        key = f"{e.type}_pages"
        if key in stats:
            stats[key] += 1
    if entries:
        dates = [e.updated for e in entries if e.updated]
        stats["last_updated"] = max(dates) if dates else ""
    return stats


def _empty_stats() -> dict:
    return {
        "total_pages": 0,
        "entity_pages": 0,
        "concept_pages": 0,
        "synthesis_pages": 0,
        "last_updated": "",
    }


def _atomic_write(path: Path, content: str) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    try:
        tmp.write_text(content, encoding="utf-8")
        tmp.rename(path)
    except Exception:
        tmp.unlink(missing_ok=True)
        raise
