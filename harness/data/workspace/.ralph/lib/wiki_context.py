"""Wiki context hint for Ralph prompt assembly.

Checks two wiki scopes:
1. Project wiki: <workspace>/wiki/ — user project domain knowledge
2. Harness wiki: <harness_root>/wiki/ — harness architecture, features, iteration records

Two modes:
- Lightweight hint (~50-80 tokens): metadata only, agent queries on demand
- Proactive injection: auto-match story keywords to wiki pages, inject content directly

Design principle: "heavy knowledge on demand" for the hint mode,
"notes on the desk" for proactive mode.
"""

from __future__ import annotations

import json
import os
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


# ---------------------------------------------------------------------------
# Proactive injection — match story keywords to wiki pages
# ---------------------------------------------------------------------------

_STOP_WORDS = frozenset({
    "the", "a", "an", "and", "or", "but", "in", "on", "at", "to", "for",
    "of", "with", "by", "from", "is", "are", "was", "were", "be", "been",
    "have", "has", "had", "do", "does", "did", "will", "would", "could",
    "should", "may", "might", "must", "shall", "can", "need", "this",
    "that", "these", "those", "it", "its", "not", "no", "all", "each",
    "every", "both", "few", "more", "most", "other", "some", "such",
    "than", "too", "very", "just", "about", "also", "then", "when",
    "where", "how", "what", "which", "who", "whom", "whose",
    "的", "了", "在", "是", "我", "有", "和", "就", "不", "人", "都", "一",
    "一个", "上", "也", "很", "到", "说", "要", "去", "你", "会", "着", "没有",
    "看", "好", "自己", "这",
})

_MAX_PAGE_CHARS = 2000  # ~500 tokens per page
_MAX_PAGES = 2


def _extract_keywords(prd_file: Path, story_id: str) -> list[str]:
    """Extract keywords from story title and acceptance criteria."""
    if not prd_file.exists():
        return []
    try:
        data = json.loads(prd_file.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return []

    title = ""
    criteria: list[str] = []
    for story in data.get("userStories", []):
        if story.get("id") == story_id:
            title = story.get("title", "")
            criteria = story.get("acceptanceCriteria", [])
            break

    text = title
    for ac in criteria:
        if isinstance(ac, str):
            text += " " + ac

    words = re.findall(r"[a-zA-Z一-鿿][\w一-鿿-]{2,}", text)
    keywords = [w.lower() for w in words if w.lower() not in _STOP_WORDS and len(w) > 2]

    # Deduplicate while preserving order
    seen: set[str] = set()
    unique: list[str] = []
    for kw in keywords:
        if kw not in seen:
            seen.add(kw)
            unique.append(kw)
    return unique[:20]


def _read_page_excerpt(pages_dir: Path, filename: str) -> str | None:
    """Read a wiki page and truncate to _MAX_PAGE_CHARS."""
    page_path = pages_dir / filename
    if not page_path.exists():
        return None
    try:
        text = page_path.read_text(encoding="utf-8")
    except OSError:
        return None

    # Strip YAML frontmatter
    if text.startswith("---"):
        end = text.find("---", 3)
        if end != -1:
            text = text[end + 3:].strip()

    if len(text) > _MAX_PAGE_CHARS:
        text = text[:_MAX_PAGE_CHARS] + "\n... (truncated)"
    return text


def build_proactive_wiki_injection(
    workspace_root: str | Path,
    prd_file: Path,
    story_id: str,
) -> str:
    """Match story keywords to wiki pages and inject content directly.

    Returns a markdown block with up to _MAX_PAGES page excerpts.
    Returns empty string if no relevant pages found.
    """
    keywords = _extract_keywords(prd_file, story_id)
    if not keywords:
        return ""

    ws = Path(workspace_root)
    excerpts: list[tuple[str, str, str]] = []  # (title, filename, excerpt)

    for wiki_dir in [ws / "wiki", _harness_root_wiki()]:
        if wiki_dir is None or not wiki_dir.is_dir():
            continue
        index_path = wiki_dir / "index.md"
        pages_dir = wiki_dir / "pages"
        if not index_path.exists() or not pages_dir.is_dir():
            continue

        try:
            from harness.wiki.sync import pull_relevant_pages
            matches = pull_relevant_pages(index_path, keywords, top_n=_MAX_PAGES)
        except (ImportError, Exception):
            continue

        for match in matches:
            if len(excerpts) >= _MAX_PAGES:
                break
            filename = match.get("filename", "")
            title = match.get("title", "")
            excerpt = _read_page_excerpt(pages_dir, filename)
            if excerpt:
                excerpts.append((title, filename, excerpt))

    if not excerpts:
        return ""

    parts = ["\n## Relevant Wiki Context\n"]
    for title, filename, excerpt in excerpts:
        parts.append(f"### {title}\n")
        parts.append(excerpt)
        parts.append("")

    return "\n".join(parts)


def _harness_root_wiki() -> Path | None:
    """Find harness root wiki directory."""
    root = _harness_root()
    if root and (root / "wiki" / "index.md").exists():
        return root / "wiki"
    return None
