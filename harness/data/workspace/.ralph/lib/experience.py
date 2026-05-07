"""Error Experience Crystallizer — convert death-loop patterns into constraint rules.

When the agent hits the same error 2+ times (death-loop detection threshold),
this module extracts the error category, maps it to a behavioral rule, and
persists it to constraints.yaml so future iterations inherit the lesson.

All generated rules use domain prefix ``learned:`` and severity ``warn``
to distinguish them from human-authored constraints.
"""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path
from typing import Any

from lib.constraints import discover_constraints_path, load_constraints
from lib.schemas import ConstraintEntry

_MAX_LEARNED_RULES = 20

# Maps error pattern categories (from iteration._ERROR_PATTERNS) to
# constraint forbidden/required/domain triples.
_ERROR_PATTERN_TO_CONSTRAINT: dict[str, dict[str, str]] = {
    "import_error": {
        "forbidden": "Import modules without verifying they exist in the project dependencies",
        "required": "Check that the module is installed (pip/npm list) before importing; install if missing",
        "domain": "learned:dependency",
    },
    "syntax_error": {
        "forbidden": "Write code with syntax errors without running the linter first",
        "required": "Run the project's linter/typecheck command before marking the story complete",
        "domain": "learned:quality",
    },
    "type_error": {
        "forbidden": "Write code with type mismatches — always verify types match function signatures",
        "required": "Run typecheck before committing; fix all type errors in the same iteration",
        "domain": "learned:quality",
    },
    "port_in_use": {
        "forbidden": "Start a server on a port that is already in use without checking first",
        "required": "Check if the port is available (lsof/netstat) and kill conflicting processes or use a different port",
        "domain": "learned:network",
    },
    "permission_denied": {
        "forbidden": "Attempt file operations without proper permissions",
        "required": "Check file permissions and ownership before reading/writing; use appropriate user context",
        "domain": "learned:filesystem",
    },
    "file_not_found": {
        "forbidden": "Reference files that do not exist — always verify paths before use",
        "required": "Check file existence (ls/stat) before referencing; create missing directories/files first",
        "domain": "learned:filesystem",
    },
    "assertion_failed": {
        "forbidden": "Write failing assertions without verifying the expected behavior",
        "required": "Run tests locally before committing; fix assertion failures immediately",
        "domain": "learned:quality",
    },
    "undefined_reference": {
        "forbidden": "Reference undefined variables, functions, or modules",
        "required": "Verify all references are defined and properly exported/imported before use",
        "domain": "learned:quality",
    },
    "missing_dependency": {
        "forbidden": "Use dependencies that are not installed in the project",
        "required": "Install missing dependencies first (npm install / pip install) before importing",
        "domain": "learned:dependency",
    },
    "build_failure": {
        "forbidden": "Commit code that fails to build or compile",
        "required": "Run the build command and verify success before marking the story complete",
        "domain": "learned:quality",
    },
    "timeout_error": {
        "forbidden": "Write code with unbounded waits or infinite loops",
        "required": "Add explicit timeouts to all async/network operations; use non-blocking patterns",
        "domain": "learned:performance",
    },
    "memory_error": {
        "forbidden": "Load entire large files or datasets into memory at once",
        "required": "Use streaming/chunked processing for large data; add pagination for large queries",
        "domain": "learned:performance",
    },
    "network_error": {
        "forbidden": "Make network requests without error handling or retries",
        "required": "Wrap all network calls in try/catch with retry logic; handle connection failures gracefully",
        "domain": "learned:network",
    },
}


def _extract_error_category(error_signature: str) -> str | None:
    """Extract the first recognized category from an error signature.

    Signatures look like: "1|import_error|syntax_error" or "1|fallback|abc123".
    """
    if not error_signature:
        return None
    parts = error_signature.split("|")
    for part in parts[1:]:  # skip exit code
        if part in _ERROR_PATTERN_TO_CONSTRAINT:
            return part
    return None


def _is_duplicate(existing: list[ConstraintEntry], new_forbidden: str) -> bool:
    """Check if a similar constraint already exists (substring match)."""
    normalized = new_forbidden.lower()[:60]
    for entry in existing:
        if normalized in entry.forbidden.lower() or entry.forbidden.lower() in normalized:
            return True
    return False


def _prune_learned_rules(constraints: list[ConstraintEntry]) -> list[ConstraintEntry]:
    """Keep only the most recent _MAX_LEARNED_RULES learned entries."""
    learned = [c for c in constraints if c.domain.startswith("learned:")]
    others = [c for c in constraints if not c.domain.startswith("learned:")]

    if len(learned) <= _MAX_LEARNED_RULES:
        return constraints

    # Keep the most recent ones (last N in the list)
    learned = learned[-_MAX_LEARNED_RULES:]
    return others + learned


def crystallize_error(
    state_dir: Path,
    error_signature: str,
    failure_type: str,
    story_context: str,
    wiki_dir: Path | None = None,
) -> bool:
    """Convert a death-loop error signature into a new constraint rule.

    Returns True if a new rule was added, False if dedup matched or no pattern.
    """
    category = _extract_error_category(error_signature)
    if not category:
        return False

    mapping = _ERROR_PATTERN_TO_CONSTRAINT.get(category)
    if not mapping:
        return False

    # Find constraints.yaml
    templates_dir = state_dir.parent
    constraints_path = discover_constraints_path(templates_dir)
    if not constraints_path:
        return False

    config = load_constraints(constraints_path)
    forbidden = mapping["forbidden"]

    if _is_duplicate(config.constraints, forbidden):
        return False

    date_str = datetime.now().strftime("%Y%m%d")
    rule_id = f"learned-{category}-{date_str}"

    new_entry = ConstraintEntry(
        id=rule_id,
        domain=mapping["domain"],
        name="[learned] Auto-crystallized from death-loop",
        forbidden=forbidden,
        required=mapping["required"],
        severity="warn",
        critical=False,
        agents=[],
        hit_count=1,
        last_hit=datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
    )

    config.constraints.append(new_entry)
    config.constraints = _prune_learned_rules(config.constraints)
    config.to_file(constraints_path)

    # Write wiki page with full context
    if wiki_dir and wiki_dir.is_dir():
        _write_learned_page(wiki_dir, category, error_signature, story_context, mapping)

    return True


def _write_learned_page(
    wiki_dir: Path,
    category: str,
    error_signature: str,
    story_context: str,
    mapping: dict[str, str],
) -> Path | None:
    """Create/update a wiki page for a crystallized error pattern."""
    pages_dir = wiki_dir / "pages"
    pages_dir.mkdir(parents=True, exist_ok=True)
    page_path = pages_dir / f"learned-{category}.md"

    now = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    occurrence = (
        f"\n### Occurrence ({now})\n\n"
        f"- **Error signature**: `{error_signature}`\n"
        f"- **Story context**: {story_context}\n"
        f"- **Pattern**: {category}\n"
    )

    if page_path.exists():
        # Append new occurrence
        existing = page_path.read_text(encoding="utf-8")
        page_path.write_text(existing + "\n" + occurrence, encoding="utf-8")
    else:
        content = (
            "---\n"
            f"title: \"Learned: {category.replace('_', ' ').title()}\"\n"
            f"description: \"Auto-learned from death-loop failures — {category}\"\n"
            "type: entity\n"
            f"tags: [learned, {category}]\n"
            "sources: []\n"
            f"created: \"{now}\"\n"
            f"updated: \"{now}\"\n"
            "related: []\n"
            "---\n\n"
            f"# Learned: {category.replace('_', ' ').title()}\n\n"
            "This page was auto-generated when the agent repeatedly encountered "
            f"**{category}** errors during story execution.\n\n"
            "## Behavioral Rule\n\n"
            f"- **DON'T**: {mapping['forbidden']}\n"
            f"- **DO**: {mapping['required']}\n"
            f"- **Domain**: {mapping['domain']}\n"
            f"{occurrence}\n"
        )
        page_path.write_text(content, encoding="utf-8")

    return page_path


def crystallize_batch(state_dir: Path, wiki_dir: Path | None = None) -> int:
    """Scan failure history for recurring patterns, crystallize novel ones.

    Called at session end. Returns count of new rules added.
    """
    from lib.schemas import SessionState

    state_file = state_dir / "session-state.json"
    if not state_file.exists():
        return 0

    try:
        state = SessionState.from_file(state_file)
    except Exception:
        return 0

    # Count failure types across all history
    failure_counts: dict[str, int] = {}
    for entry in state.failure_history:
        ft = entry.failure_type
        if ft and ft != "unknown":
            failure_counts[ft] = failure_counts.get(ft, 0) + 1

    # Only crystallize patterns that occurred 2+ times
    added = 0
    for ft, count in failure_counts.items():
        if count < 2:
            continue
        # Map failure_type back to error category
        category = ft
        if category not in _ERROR_PATTERN_TO_CONSTRAINT:
            # Try common mappings
            _ft_map = {
                "timeout": "timeout_error",
                "crash": "build_failure",
                "oom_kill": "memory_error",
                "idle_loop": "timeout_error",
                "missing_dependency": "missing_dependency",
                "budget_exhausted": None,
                "disk_full": "file_not_found",
            }
            category = _ft_map.get(ft, "")
        if not category or category not in _ERROR_PATTERN_TO_CONSTRAINT:
            continue

        if crystallize_error(state_dir, f"0|{category}", ft, "batch", wiki_dir=wiki_dir):
            added += 1

    return added
