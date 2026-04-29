"""Wiki linter — structural checks with auto-fix support."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from harness.wiki.index import IndexEntry, parse_index, write_index, rebuild_index
from harness.wiki.page import parse_page


@dataclass
class LintIssue:
    check: int  # 0-8
    name: str
    severity: str  # error | warn | info | pass
    detail: str
    fixable: bool
    affected: list[str] = field(default_factory=list)


def run_lint(wiki_dir: Path, *, full: bool = True) -> list[LintIssue]:
    """Run all 9 structural checks. Returns list of issues (pass = no issue)."""
    checks = [
        _check_index_integrity,
        _check_orphan_pages,
        _check_phantom_entries,
        _check_stale_pages,
        _check_broken_crossrefs,
        _check_missing_sources,
        _check_tag_consistency,
        _check_unsourced_pages,
        _check_log_staleness,
    ]
    results: list[LintIssue] = []
    for i, check_fn in enumerate(checks):
        issue = check_fn(wiki_dir)
        issue.check = i
        results.append(issue)
    return results


def auto_fix(wiki_dir: Path, issues: list[LintIssue]) -> list[str]:
    """Auto-fix fixable issues. Returns list of fix descriptions."""
    fixes: list[str] = []
    index_path = wiki_dir / "index.md"
    pages_dir = wiki_dir / "pages"

    for issue in issues:
        if not issue.fixable:
            continue

        if issue.check == 0 and "missing" in issue.detail.lower():
            rebuild_index(pages_dir, index_path)
            fixes.append("Rebuilt index.md from pages/ directory")

        elif issue.check == 1:  # orphan pages
            entries, _ = parse_index(index_path)
            filenames = {e.filename for e in entries}
            for fname in issue.affected:
                page_path = pages_dir / fname
                if page_path.exists():
                    try:
                        fm, _ = parse_page(page_path)
                        entries.append(IndexEntry(
                            filename=fname,
                            title=fm.title or page_path.stem,
                            type=fm.type or "concept",
                            tags=fm.tags,
                            sources=fm.sources,
                            updated=fm.updated,
                        ))
                    except Exception:
                        entries.append(IndexEntry(
                            filename=fname,
                            title=page_path.stem,
                            type="concept",
                        ))
            write_index(index_path, entries)
            fixes.append(f"Added {len(issue.affected)} orphan page(s) to index")

        elif issue.check == 2:  # phantom entries
            entries, _ = parse_index(index_path)
            before = len(entries)
            entries = [e for e in entries if (pages_dir / e.filename).exists()]
            write_index(index_path, entries)
            removed = before - len(entries)
            fixes.append(f"Removed {removed} phantom entry/entries from index")

        elif issue.check == 5:  # missing sources
            entries, _ = parse_index(index_path)
            for e in entries:
                valid = [s for s in e.sources if (wiki_dir / "sources" / s).exists()]
                if len(valid) < len(e.sources):
                    e.sources = valid
            write_index(index_path, entries)
            fixes.append("Cleaned missing source references from index entries")

    return fixes


# ---------------------------------------------------------------------------
# Check 0: Index integrity
# ---------------------------------------------------------------------------

def _check_index_integrity(wiki_dir: Path) -> LintIssue:
    index_path = wiki_dir / "index.md"
    pages_dir = wiki_dir / "pages"

    if not index_path.exists():
        return LintIssue(
            check=0, name="Index integrity", severity="error",
            detail="index.md is missing", fixable=True,
        )

    text = index_path.read_text(encoding="utf-8")
    if "| Page |" not in text:
        return LintIssue(
            check=0, name="Index integrity", severity="error",
            detail="index.md table header is corrupted", fixable=True,
        )

    # Verify table rows parse correctly
    entries, _ = parse_index(index_path)
    if pages_dir.exists():
        page_files = {
            f.name for f in pages_dir.glob("*.md")
            if not f.name.startswith(".") and f.name != ".gitkeep"
        }
        if not page_files:
            return LintIssue(
                check=0, name="Index integrity", severity="pass",
                detail="Index present, no pages to verify", fixable=False,
            )

    return LintIssue(
        check=0, name="Index integrity", severity="pass",
        detail="Index is valid", fixable=False,
    )


# ---------------------------------------------------------------------------
# Check 1: Orphan pages
# ---------------------------------------------------------------------------

def _check_orphan_pages(wiki_dir: Path) -> LintIssue:
    pages_dir = wiki_dir / "pages"
    index_path = wiki_dir / "index.md"

    if not pages_dir.exists():
        return LintIssue(
            check=1, name="Orphan pages", severity="pass",
            detail="No pages/ directory", fixable=False,
        )

    page_files = sorted({
        f.name for f in pages_dir.glob("*.md")
        if not f.name.startswith(".") and f.name != ".gitkeep"
    })
    if not page_files:
        return LintIssue(
            check=1, name="Orphan pages", severity="pass",
            detail="No pages found", fixable=False,
        )

    entries, _ = parse_index(index_path)
    indexed = {e.filename for e in entries}
    orphans = [f for f in page_files if f not in indexed]

    if orphans:
        return LintIssue(
            check=1, name="Orphan pages", severity="warn",
            detail=f"{len(orphans)} page(s) not in index",
            fixable=True, affected=orphans,
        )

    return LintIssue(
        check=1, name="Orphan pages", severity="pass",
        detail="All pages are indexed", fixable=False,
    )


# ---------------------------------------------------------------------------
# Check 2: Phantom entries
# ---------------------------------------------------------------------------

def _check_phantom_entries(wiki_dir: Path) -> LintIssue:
    pages_dir = wiki_dir / "pages"
    index_path = wiki_dir / "index.md"

    entries, _ = parse_index(index_path)
    if not entries:
        return LintIssue(
            check=2, name="Phantom entries", severity="pass",
            detail="No index entries to check", fixable=False,
        )

    page_files = {
        f.name for f in pages_dir.glob("*.md")
    } if pages_dir.exists() else set()

    phantoms = [e.filename for e in entries if e.filename not in page_files]

    if phantoms:
        return LintIssue(
            check=2, name="Phantom entries", severity="warn",
            detail=f"{len(phantoms)} index entry/entries point to missing files",
            fixable=True, affected=phantoms,
        )

    return LintIssue(
        check=2, name="Phantom entries", severity="pass",
        detail="All index entries have corresponding files", fixable=False,
    )


# ---------------------------------------------------------------------------
# Check 3: Stale pages
# ---------------------------------------------------------------------------

def _check_stale_pages(wiki_dir: Path) -> LintIssue:
    pages_dir = wiki_dir / "pages"
    sources_dir = wiki_dir / "sources"

    if not pages_dir.exists():
        return LintIssue(
            check=3, name="Stale pages", severity="pass",
            detail="No pages/ directory", fixable=False,
        )

    stale: list[str] = []
    for page_file in pages_dir.glob("*.md"):
        if page_file.name.startswith(".") or page_file.name == ".gitkeep":
            continue
        try:
            fm, _ = parse_page(page_file)
        except Exception:
            continue

        if not fm.sources or not fm.updated:
            continue

        # Check if any source was modified after page's updated date
        for src in fm.sources:
            src_path = sources_dir / src if sources_dir else None
            if src_path and src_path.exists():
                src_mtime = datetime.fromtimestamp(
                    src_path.stat().st_mtime, tz=timezone.utc
                ).strftime("%Y-%m-%d")
                if src_mtime > fm.updated:
                    stale.append(page_file.name)
                    break

    if stale:
        return LintIssue(
            check=3, name="Stale pages", severity="info",
            detail=f"{len(stale)} page(s) may be stale (source modified after page update)",
            fixable=False, affected=stale,
        )

    return LintIssue(
        check=3, name="Stale pages", severity="pass",
        detail="All pages are up-to-date", fixable=False,
    )


# ---------------------------------------------------------------------------
# Check 4: Broken cross-references
# ---------------------------------------------------------------------------

def _check_broken_crossrefs(wiki_dir: Path) -> LintIssue:
    pages_dir = wiki_dir / "pages"

    if not pages_dir.exists():
        return LintIssue(
            check=4, name="Broken crossrefs", severity="pass",
            detail="No pages/ directory", fixable=False,
        )

    page_files = {
        f.name for f in pages_dir.glob("*.md")
        if not f.name.startswith(".")
    }

    broken: list[str] = []
    for page_file in pages_dir.glob("*.md"):
        if page_file.name.startswith(".") or page_file.name == ".gitkeep":
            continue
        try:
            fm, _ = parse_page(page_file)
        except Exception:
            continue

        for ref in fm.related:
            # Related entries may be filenames or stems
            ref_name = ref if ref.endswith(".md") else f"{ref}.md"
            if ref_name not in page_files:
                broken.append(f"{page_file.name} → {ref}")
                break

    if broken:
        return LintIssue(
            check=4, name="Broken crossrefs", severity="warn",
            detail=f"{len(broken)} broken cross-reference(s)",
            fixable=False, affected=broken,
        )

    return LintIssue(
        check=4, name="Broken crossrefs", severity="pass",
        detail="All cross-references are valid", fixable=False,
    )


# ---------------------------------------------------------------------------
# Check 5: Missing sources
# ---------------------------------------------------------------------------

def _check_missing_sources(wiki_dir: Path) -> LintIssue:
    pages_dir = wiki_dir / "pages"
    sources_dir = wiki_dir / "sources"
    index_path = wiki_dir / "index.md"

    entries, _ = parse_index(index_path)
    if not entries:
        return LintIssue(
            check=5, name="Missing sources", severity="pass",
            detail="No index entries to check", fixable=False,
        )

    missing_refs: list[str] = []
    for e in entries:
        for src in e.sources:
            src_path = sources_dir / src if sources_dir else None
            if not src_path or not src_path.exists():
                missing_refs.append(f"{e.filename} → {src}")

    if missing_refs:
        return LintIssue(
            check=5, name="Missing sources", severity="warn",
            detail=f"{len(missing_refs)} source reference(s) point to missing files",
            fixable=True, affected=missing_refs,
        )

    return LintIssue(
        check=5, name="Missing sources", severity="pass",
        detail="All source references are valid", fixable=False,
    )


# ---------------------------------------------------------------------------
# Check 6: Tag consistency
# ---------------------------------------------------------------------------

def _check_tag_consistency(wiki_dir: Path) -> LintIssue:
    index_path = wiki_dir / "index.md"
    entries, _ = parse_index(index_path)

    if not entries:
        return LintIssue(
            check=6, name="Tag consistency", severity="pass",
            detail="No entries to check", fixable=False,
        )

    all_tags: list[str] = []
    for e in entries:
        all_tags.extend(e.tags)

    if not all_tags:
        return LintIssue(
            check=6, name="Tag consistency", severity="pass",
            detail="No tags found", fixable=False,
        )

    # Check for near-duplicate tags (case, plural, hyphen variants)
    issues: list[str] = []
    seen_lower: dict[str, str] = {}
    for tag in all_tags:
        lower = tag.lower().replace("-", " ").replace("_", " ")
        if lower in seen_lower and seen_lower[lower] != tag:
            issues.append(f"{seen_lower[lower]} vs {tag}")
        else:
            seen_lower[lower] = tag

    if issues:
        return LintIssue(
            check=6, name="Tag consistency", severity="info",
            detail=f"{len(issues)} potential tag variant(s): {', '.join(issues[:5])}",
            fixable=False, affected=issues,
        )

    return LintIssue(
        check=6, name="Tag consistency", severity="pass",
        detail="No tag variants detected", fixable=False,
    )


# ---------------------------------------------------------------------------
# Check 7: Unsourced pages
# ---------------------------------------------------------------------------

def _check_unsourced_pages(wiki_dir: Path) -> LintIssue:
    index_path = wiki_dir / "index.md"
    entries, _ = parse_index(index_path)

    if not entries:
        return LintIssue(
            check=7, name="Unsourced pages", severity="pass",
            detail="No entries to check", fixable=False,
        )

    unsourced = [
        e.filename for e in entries
        if e.type != "synthesis" and not e.sources
    ]

    if unsourced:
        return LintIssue(
            check=7, name="Unsourced pages", severity="info",
            detail=f"{len(unsourced)} non-synthesis page(s) without sources",
            fixable=False, affected=unsourced,
        )

    return LintIssue(
        check=7, name="Unsourced pages", severity="pass",
        detail="All non-synthesis pages have sources", fixable=False,
    )


# ---------------------------------------------------------------------------
# Check 8: Log staleness
# ---------------------------------------------------------------------------

def _check_log_staleness(wiki_dir: Path) -> LintIssue:
    log_path = wiki_dir / "log.md"
    index_path = wiki_dir / "index.md"

    entries, _ = parse_index(index_path)
    if not entries:
        return LintIssue(
            check=8, name="Log staleness", severity="pass",
            detail="No wiki pages, log staleness irrelevant", fixable=False,
        )

    if not log_path.exists():
        return LintIssue(
            check=8, name="Log staleness", severity="warn",
            detail="log.md is missing but wiki has pages", fixable=False,
        )

    from harness.wiki.log import last_operation_date

    # Try common operation types to find the most recent date
    last_date = None
    for op in ("INGEST", "SYNC", "LINT", "QUERY", "INIT"):
        d = last_operation_date(log_path, op)
        if d and (last_date is None or d > last_date):
            last_date = d

    if not last_date:
        # Fallback: parse any ## [XXX] entry
        text = log_path.read_text(encoding="utf-8")
        m = re.findall(r"^## \[.+?\]\s+—\s+(\d{4}-\d{2}-\d{2})", text, re.MULTILINE)
        if m:
            last_date = max(m)

    if not last_date:
        return LintIssue(
            check=8, name="Log staleness", severity="warn",
            detail="No operations logged", fixable=False,
        )

    # Check if last operation is older than 7 days
    try:
        last = datetime.strptime(last_date, "%Y-%m-%d").replace(tzinfo=timezone.utc)
        now = datetime.now(timezone.utc)
        days_stale = (now - last).days
    except (ValueError, TypeError):
        return LintIssue(
            check=8, name="Log staleness", severity="info",
            detail=f"Cannot parse last operation date: {last_date}", fixable=False,
        )

    if days_stale > 7:
        return LintIssue(
            check=8, name="Log staleness", severity="info",
            detail=f"Last log entry is {days_stale} days old",
            fixable=False,
        )

    return LintIssue(
        check=8, name="Log staleness", severity="pass",
        detail=f"Last log entry is {days_stale} day(s) old", fixable=False,
    )
