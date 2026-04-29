"""Wiki page operations — frontmatter parsing, atomic writes."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path


@dataclass
class PageFrontmatter:
    title: str
    description: str
    type: str  # entity | concept | synthesis
    tags: list[str] = field(default_factory=list)
    sources: list[str] = field(default_factory=list)
    created: str = ""
    updated: str = ""
    related: list[str] = field(default_factory=list)

    @staticmethod
    def today() -> str:
        return date.today().isoformat()


_FRONTMATTER_RE = re.compile(r"^---\s*\n(.*?)\n---\s*\n", re.DOTALL)


def parse_page(page_path: Path) -> tuple[PageFrontmatter, str]:
    """Parse a wiki page into frontmatter dataclass and body text."""
    text = page_path.read_text(encoding="utf-8")
    fm = PageFrontmatter(title="", description="", type="concept")
    body = text

    m = _FRONTMATTER_RE.match(text)
    if m:
        body = text[m.end():]
        for line in m.group(1).splitlines():
            line = line.strip()
            if ":" not in line:
                continue
            key, _, val = line.partition(":")
            key = key.strip()
            val = val.strip().strip('"').strip("'")

            if key == "title":
                fm.title = val
            elif key == "description":
                fm.description = val
            elif key == "type":
                fm.type = val
            elif key == "tags":
                fm.tags = _parse_list(val)
            elif key == "sources":
                fm.sources = _parse_list(val)
            elif key == "created":
                fm.created = val
            elif key == "updated":
                fm.updated = val
            elif key == "related":
                fm.related = _parse_list(val)

    return fm, body


def write_page(page_path: Path, fm: PageFrontmatter, body: str) -> None:
    """Atomically write a wiki page with frontmatter."""
    lines = [
        "---",
        f'title: "{fm.title}"',
        f'description: "{fm.description}"',
        f"type: {fm.type}",
        f"tags: [{', '.join(fm.tags)}]",
        f"sources: [{', '.join(fm.sources)}]",
        f"created: {fm.created or PageFrontmatter.today()}",
        f"updated: {fm.updated or PageFrontmatter.today()}",
        f"related: [{', '.join(fm.related)}]",
        "---",
        "",
        body if body.startswith("#") else f"# {fm.title}\n\n{body}",
    ]
    content = "\n".join(lines) + "\n"
    _atomic_write(page_path, content)


def update_frontmatter(page_path: Path, **kwargs) -> None:
    """Update specific frontmatter fields, preserving body."""
    fm, body = parse_page(page_path)
    for key, val in kwargs.items():
        if hasattr(fm, key):
            setattr(fm, key, val)
    write_page(page_path, fm, body)


def create_page(pages_dir: Path, filename: str, fm: PageFrontmatter, body: str = "") -> Path:
    """Create a new wiki page. Returns the page path."""
    if not filename.endswith(".md"):
        filename += ".md"
    page_path = pages_dir / filename
    if not fm.created:
        fm.created = PageFrontmatter.today()
    if not fm.updated:
        fm.updated = PageFrontmatter.today()
    write_page(page_path, fm, body)
    return page_path


def _parse_list(val: str) -> list[str]:
    """Parse a YAML-like bracketed list: [a, b, c] or bare text."""
    val = val.strip()
    if val.startswith("[") and val.endswith("]"):
        val = val[1:-1]
    if not val or val == "—":
        return []
    return [item.strip().strip('"').strip("'") for item in val.split(",") if item.strip()]


def _atomic_write(path: Path, content: str) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    try:
        tmp.write_text(content, encoding="utf-8")
        tmp.rename(path)
    except Exception:
        tmp.unlink(missing_ok=True)
        raise
