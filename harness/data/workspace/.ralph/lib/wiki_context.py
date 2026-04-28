"""Wiki context hint for Ralph prompt assembly.

When a wiki/ directory exists in the workspace, this module produces a
lightweight hint (~50 tokens) telling the agent that domain knowledge is
available and how to query it. Content is never injected — only metadata
(page count, tag list) and a /wiki-query instruction.

Design principle: "heavy knowledge on demand" — show what exists,
let the agent pull details via /wiki-query when needed.
"""

from __future__ import annotations

import re
from pathlib import Path


def _collect_tags(index_path: Path) -> list[str]:
    """Extract unique tags from wiki/index.md for the hint."""
    if not index_path.exists():
        return []

    text = index_path.read_text(encoding="utf-8")
    tags: set[str] = set()

    # Find the Tags column in pipe-delimited tables
    table_lines = [
        line for line in text.splitlines()
        if line.strip().startswith("|") and not re.match(r"^\|\s*-+", line)
    ]
    if len(table_lines) < 2:
        return []

    headers = [h.strip().lower() for h in table_lines[0].split("|")[1:-1]]
    tags_idx = -1
    for i, h in enumerate(headers):
        if h in ("tags", "tag"):
            tags_idx = i
            break

    if tags_idx == -1:
        return []

    for line in table_lines[1:]:
        cells = [c.strip() for c in line.split("|")[1:-1]]
        if len(cells) > tags_idx:
            cell = cells[tags_idx]
            # Strip brackets and split
            cell = cell.strip("[]")
            for tag in cell.split(","):
                tag = tag.strip().strip("'\"")
                if tag:
                    tags.add(tag)

    return sorted(tags)


def _count_pages(pages_dir: Path) -> int:
    """Count .md files in wiki/pages/."""
    if not pages_dir.is_dir():
        return 0
    return sum(1 for f in pages_dir.iterdir() if f.suffix == ".md")


def build_wiki_injection(workspace_root: str | Path) -> str:
    """Build a lightweight wiki hint for the Ralph prompt.

    Returns an empty string if wiki/ doesn't exist (graceful no-op).
    Output is ~50 tokens: page count + tag list + /wiki-query instruction.
    """
    wiki_dir = Path(workspace_root) / "wiki"
    if not wiki_dir.is_dir():
        return ""

    pages_dir = wiki_dir / "pages"
    index_path = wiki_dir / "index.md"
    page_count = _count_pages(pages_dir)

    if page_count == 0:
        return ""

    # Collect tags for the hint
    tags = _collect_tags(index_path)
    tag_hint = ""
    if tags:
        tag_str = ", ".join(tags[:15])  # Cap at 15 tags
        if len(tags) > 15:
            tag_str += f" (+{len(tags) - 15} more)"
        tag_hint = f"\n- **Tags**: {tag_str}"

    return (
        "\n## Wiki Available\n\n"
        f"Domain knowledge base with **{page_count} pages** exists at `wiki/`.{tag_hint}\n"
        "- **Query**: Run `/wiki-query <keywords>` to search and synthesize answers before making architecture decisions\n"
        "- **Ingest**: Add documents to `wiki/sources/` then run `/wiki-ingest` to extract knowledge\n"
    )
