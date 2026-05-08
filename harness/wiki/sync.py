"""Wiki sync — git diff analysis, change classification, page matching."""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from harness.wiki.index import IndexEntry, parse_index


@dataclass
class FileChange:
    path: str
    category: str  # ARCHITECTURE | BEHAVIOR | MINOR
    status: str  # added | modified | deleted | renamed
    insertions: int = 0
    deletions: int = 0


_ARCH_PATTERNS = re.compile(
    r"(/__init__\.py|/types\.py|/models\.py|/interfaces\.py|/config\.py|"
    r"/base\.py|/abstract|/protocol|\.schema\.|/migrations/|/alembic/)",
    re.IGNORECASE,
)

_BEHAVIOR_PATTERNS = re.compile(
    r"(/test_|/tests/|_test\.py|spec\.|/cli\.py|/commands/|/api/|/views\.py|/routes\.py|"
    r"/handlers?\.py|/services?/)",
    re.IGNORECASE,
)

_IGNORED_PATTERNS = re.compile(
    r"(\.md$|\.txt$|\.rst$|\.po$|\.pot$|\.svg$|\.png$|\.jpg$|\.gif$|"
    r"__pycache__|\.pyc$|node_modules|\.git/|\.tmp$)",
    re.IGNORECASE,
)


def detect_changes(
    wiki_dir: Path,
    since: str | None = None,
) -> list[FileChange]:
    """Detect file changes since a ref or the last sync marker.

    Args:
        wiki_dir: Path to the wiki directory.
        since: Git ref (commit hash, tag, HEAD~5, etc.). If None, uses last sync marker.

    Returns:
        List of FileChange objects.
    """
    repo_root = _find_repo_root(wiki_dir)
    if repo_root is None:
        return []

    ref = since or _last_sync_ref(wiki_dir)
    if ref is None:
        ref = "HEAD~1"

    diff_output = _run_git(
        ["git", "diff", "--name-status", "--diff-filter=AMDR", ref],
        repo_root,
    )
    if not diff_output:
        return []

    stat_output = _run_git(
        ["git", "diff", "--numstat", ref],
        repo_root,
    )
    stats = _parse_numstat(stat_output)

    changes: list[FileChange] = []
    for line in diff_output.strip().splitlines():
        if not line.strip():
            continue
        parts = line.split("\t", 2)
        if len(parts) < 2:
            continue

        status_raw = parts[0].strip()
        file_path = parts[1].strip()

        # Normalize status
        status = _normalize_status(status_raw)

        # Skip binary / non-code files
        if _IGNORED_PATTERNS.search(file_path):
            continue

        ins, dels = stats.get(file_path, (0, 0))
        category = classify_change(file_path, {"insertions": ins, "deletions": dels})

        changes.append(FileChange(
            path=file_path,
            category=category,
            status=status,
            insertions=ins,
            deletions=dels,
        ))

    return changes


def classify_change(file_path: str, diff_stats: dict | None = None) -> str:
    """Classify a file change as ARCHITECTURE, BEHAVIOR, or MINOR.

    Args:
        file_path: Relative file path from repo root.
        diff_stats: Optional dict with insertions/deletions counts.

    Returns:
        One of: ARCHITECTURE, BEHAVIOR, MINOR
    """
    if _ARCH_PATTERNS.search(file_path):
        return "ARCHITECTURE"

    if _BEHAVIOR_PATTERNS.search(file_path):
        return "BEHAVIOR"

    # Fallback: large changes are behavioral
    if diff_stats:
        total = diff_stats.get("insertions", 0) + diff_stats.get("deletions", 0)
        if total >= 50:
            return "BEHAVIOR"

    return "MINOR"


def match_pages_to_changes(
    entries: list[IndexEntry],
    changes: list[FileChange],
) -> dict[str, list[str]]:
    """Match changed files to existing wiki pages.

    Returns:
        Dict mapping page filename to list of changed file paths.
    """
    result: dict[str, list[str]] = {}

    for change in changes:
        # Extract stem and keywords from file path
        file_stem = Path(change.path).stem.lower()
        path_parts = [p.lower() for p in Path(change.path).parts]

        for entry in entries:
            matched = False

            # Match by source references in page
            for src in entry.sources:
                if src.lower() in change.path.lower() or change.path.endswith(src):
                    matched = True
                    break

            # Match by filename similarity to page title/tags
            if not matched:
                title_words = entry.title.lower().split()
                title_parts = [w for w in title_words if len(w) > 2]
                if any(w in file_stem for w in title_parts):
                    matched = True

            # Match by path component overlap with tags
            if not matched:
                for tag in entry.tags:
                    tag_lower = tag.lower().replace("-", " ").replace("_", " ")
                    if tag_lower in file_stem or any(tag_lower in p for p in path_parts):
                        matched = True
                        break

            if matched:
                result.setdefault(entry.filename, []).append(change.path)

    return result


def pull_relevant_pages(
    index_path: Path,
    keywords: list[str],
    top_n: int = 5,
) -> list[dict]:
    """Find wiki pages matching keywords by title, tags, and sources.

    Args:
        index_path: Path to wiki/index.md.
        keywords: Search keywords.
        top_n: Maximum number of results.

    Returns:
        List of dicts: [{filename, title, score, tags}].
    """
    entries, _ = parse_index(index_path)
    if not entries:
        return []

    scored: list[dict] = []
    kw_lower = [k.lower() for k in keywords]

    for entry in entries:
        score = 0.0
        title_lower = entry.title.lower()

        # Title exact match
        for kw in kw_lower:
            if kw in title_lower:
                score += 3.0

        # Tag match
        for tag in entry.tags:
            tag_lower = tag.lower()
            for kw in kw_lower:
                if kw in tag_lower or tag_lower in kw:
                    score += 2.0

        # Source filename match
        for src in entry.sources:
            src_lower = src.lower()
            for kw in kw_lower:
                if kw in src_lower:
                    score += 1.0

        # Type boost: entity > concept > synthesis for direct queries
        if entry.type == "entity":
            score *= 1.1
        elif entry.type == "synthesis":
            score *= 0.9

        if score > 0:
            scored.append({
                "filename": entry.filename,
                "title": entry.title,
                "score": round(score, 2),
                "tags": entry.tags,
                "sources": entry.sources,
            })

    scored.sort(key=lambda x: x["score"], reverse=True)
    return scored[:top_n]


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def get_current_commit(repo_root: Path | None = None) -> str | None:
    """Return the short commit hash of HEAD, or None."""
    cwd = repo_root or Path.cwd()
    output = _run_git(["git", "rev-parse", "--short", "HEAD"], cwd)
    return output.strip() if output else None


def _find_repo_root(start: Path) -> Path | None:
    """Walk up from start to find git repo root."""
    current = start.resolve()
    for _ in range(20):
        if (current / ".git").exists():
            return current
        parent = current.parent
        if parent == current:
            break
        current = parent
    return None


def _last_sync_ref(wiki_dir: Path) -> str | None:
    """Find the last sync ref from wiki/log.md."""
    log_path = wiki_dir / "log.md"
    if not log_path.exists():
        return None

    text = log_path.read_text(encoding="utf-8")
    m = re.search(r"^- \*\*commit\*\*:\s*([0-9a-f]{7,40})", text, re.MULTILINE)
    return m.group(1) if m else None


def _run_git(cmd: list[str], cwd: Path) -> str | None:
    """Run a git command and return stdout, or None on failure."""
    try:
        result = subprocess.run(
            cmd, cwd=cwd, capture_output=True, text=True, timeout=30,
        )
        if result.returncode == 0:
            return result.stdout
    except (subprocess.TimeoutExpired, FileNotFoundError, OSError):
        pass
    return None


def _parse_numstat(output: str | None) -> dict[str, tuple[int, int]]:
    """Parse git diff --numstat output into {path: (insertions, deletions)}."""
    stats: dict[str, tuple[int, int]] = {}
    if not output:
        return stats

    for line in output.strip().splitlines():
        parts = line.split("\t", 2)
        if len(parts) >= 3:
            try:
                ins = int(parts[0]) if parts[0] != "-" else 0
                dels = int(parts[1]) if parts[1] != "-" else 0
                stats[parts[2]] = (ins, dels)
            except ValueError:
                continue
    return stats


def _normalize_status(status_raw: str) -> str:
    """Normalize git status code to simple status."""
    if status_raw.startswith("A"):
        return "added"
    elif status_raw.startswith("M"):
        return "modified"
    elif status_raw.startswith("D"):
        return "deleted"
    elif status_raw.startswith("R"):
        return "renamed"
    return "modified"
