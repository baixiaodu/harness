"""Wiki context hint for Ralph prompt assembly.

Checks two wiki scopes:
1. Project wiki: <workspace>/wiki/ — user project domain knowledge
2. Harness wiki: <harness_root>/wiki/ — harness architecture, features, iteration records

Produces a lightweight hint (~50-80 tokens) telling the agent that domain knowledge is
available and how to query it. Content is never injected — only metadata
(page count, tag list) and a /wiki-query instruction.

Design principle: "heavy knowledge on demand" — show what exists,
let the agent pull details via /wiki-query when needed.
"""

from __future__ import annotations

import os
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
        if line.strip().startswith("|") and not line.strip().startswith("|-")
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
    return sum(1 for f in pages_dir.iterdir() if f.suffix == ".md" and f.name != ".gitkeep")


def _harness_root() -> Path | None:
    """Resolve the harness project root (where this package lives)."""
    # Walk up from this file to find the harness package root
    # (the directory containing harness/ as a package + wiki/)
    current = Path(__file__).resolve()
    for parent in current.parents:
        if (parent / "wiki" / "index.md").exists() and (parent / "harness").is_dir():
            return parent
    return None


def _format_wiki_hint(name: str, page_count: int, tags: list[str]) -> str:
    """Format a single wiki scope hint line."""
    tag_hint = ""
    if tags:
        tag_str = ", ".join(tags[:15])
        if len(tags) > 15:
            tag_str += f" (+{len(tags) - 15} more)"
        tag_hint = f" `[{tag_str}]`"
    return f"- **{name}**: {page_count} pages{tag_hint}"


def build_wiki_injection(workspace_root: str | Path) -> str:
    """Build a lightweight wiki hint for the Ralph prompt.

    Checks both project wiki (<workspace>/wiki/) and harness wiki
    (<harness-root>/wiki/). Returns an empty string if neither exists.
    Output is ~50-80 tokens.
    """
    hints: list[str] = []

    # Project wiki
    project_wiki = Path(workspace_root) / "wiki"
    project_pages = _count_pages(project_wiki / "pages")
    if project_pages > 0:
        tags = _collect_tags(project_wiki / "index.md")
        hints.append(_format_wiki_hint("Project wiki", project_pages, tags))
    elif project_wiki.is_dir():
        hints.append("- **Project wiki**: empty (add sources to `wiki/sources/`, run `/wiki-ingest`)")

    # Harness wiki
    harness_root = _harness_root()
    if harness_root:
        harness_wiki = harness_root / "wiki"
        harness_pages = _count_pages(harness_wiki / "pages")
        if harness_pages > 0:
            tags = _collect_tags(harness_wiki / "index.md")
            hints.append(_format_wiki_hint("Harness wiki", harness_pages, tags))

    if not hints:
        return ""

    hint_lines = "\n".join(hints)
    return (
        "\n## Wiki Available\n\n"
        f"{hint_lines}\n"
        "- **Query**: Run `/wiki-query <keywords>` to search both wikis\n"
        "- **Harness only**: `/wiki-query <keywords> --harness`\n"
        "- **Project only**: `/wiki-query <keywords> --project`\n"
    )
