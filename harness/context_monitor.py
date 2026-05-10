"""Context monitoring — collects and scores health metrics for the distributed context system.

Scans:
- ~/.claude/memory/today.md — daily session log
- ~/.claude/memory/projects.md — cross-project status + wiki health
- wiki/ (workspace-level) — structured knowledge pages
- Ralph session-state.json files — per-project execution data

Produces a composite health score (0-100) and structured metrics.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from harness._tz import CST8, now_dt, now_iso
from harness.logger import get_logger


MEMORY_DIR = Path.home() / ".claude" / "memory"
TODAY_PATH = MEMORY_DIR / "today.md"
PROJECTS_PATH = MEMORY_DIR / "projects.md"
RALPH_STATE_DIR = MEMORY_DIR / "ralph-state"


def _today() -> str:
    return now_iso()[:10]


def _parse_date(date_str: str) -> datetime | None:
    """Parse YYYY-MM-DD or similar formats."""
    for fmt in ("%Y-%m-%d", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M:%S+08:00"):
        try:
            return datetime.strptime(date_str, fmt)
        except ValueError:
            continue
    return None


def _days_since(dt: datetime | None) -> int:
    if dt is None:
        return 999
    now = now_dt()
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=CST8)
    return (now - dt).days


# ---------------------------------------------------------------------------
# today.md scanner
# ---------------------------------------------------------------------------


def scan_today() -> dict[str, Any]:
    """Scan today.md for session/wk entries and compute metrics."""
    result = {
        "entry_count": 0,
        "wk_count": 0,
        "sn_count": 0,
        "other_count": 0,
        "last_entry_date": None,
        "days_stale": 0,
        "projects_mentioned": [],
        "experience_recorded_count": 0,
        "experience_recorded_total": 0,
        "file_size_bytes": 0,
    }

    if not TODAY_PATH.exists():
        return result

    result["file_size_bytes"] = TODAY_PATH.stat().st_size
    text = TODAY_PATH.read_text(encoding="utf-8")

    # Count entry types
    result["entry_count"] = len(re.findall(r"^### \w+\s", text, re.MULTILINE))
    result["wk_count"] = len(re.findall(r"^### WK\b", text, re.MULTILINE))
    result["sn_count"] = len(re.findall(r"^### S\d+\b", text, re.MULTILINE))
    result["other_count"] = result["entry_count"] - result["wk_count"] - result["sn_count"]

    # Last entry date — look for date headers like "# Today — 2026-04-24 (Thursday)"
    date_match = re.search(r"# Today\s+—\s+(\d{4}-\d{2}-\d{2})", text)
    if date_match:
        result["last_entry_date"] = date_match.group(1)
        result["days_stale"] = _days_since(_parse_date(date_match.group(1)))
    else:
        # Fallback: find the last ### entry and look for a date nearby
        for line in reversed(text.splitlines()):
            m = re.search(r"(\d{4}-\d{2}-\d{2})", line)
            if m:
                result["last_entry_date"] = m.group(1)
                result["days_stale"] = _days_since(_parse_date(m.group(1)))
                break

    # Projects mentioned in brackets: [project-name]
    projects = set()
    for m in re.finditer(r"\[([a-zA-Z0-9._\-]+)\]", text):
        p = m.group(1).lower()
        if p not in ("yes", "no", "harness", "ralph", "context-monitor"):
            projects.add(p)
    result["projects_mentioned"] = sorted(projects)

    # Experience recorded flags
    result["experience_recorded_count"] = len(re.findall(r"experience recorded:\s*yes", text, re.IGNORECASE))
    result["experience_recorded_total"] = len(re.findall(r"experience recorded:", text, re.IGNORECASE))

    return result


# ---------------------------------------------------------------------------
# projects.md scanner
# ---------------------------------------------------------------------------


def scan_projects() -> dict[str, Any]:
    """Scan projects.md for active project statuses and wiki health."""
    result = {
        "active_project_count": 0,
        "stale_projects": [],
        "wiki_health_rows": [],
        "missing_memory_routes": False,
    }

    if not PROJECTS_PATH.exists():
        return result

    text = PROJECTS_PATH.read_text(encoding="utf-8")
    lines = text.splitlines()

    in_active = False
    in_wiki = False
    header_seen = False

    for line in lines:
        stripped = line.strip()

        if "## Active Projects" in stripped:
            in_active = True
            in_wiki = False
            continue
        if "## Wiki Health" in stripped:
            in_active = False
            in_wiki = True
            header_seen = True
            continue
        if stripped.startswith("## "):
            in_active = False
            in_wiki = False
            continue

        if in_active and stripped.startswith("|") and "Last Updated" not in stripped:
            # Skip separator line
            if set(stripped) <= set("| -"):
                continue
            parts = [p.strip() for p in stripped.split("|")]
            parts = [p for p in parts if p]
            if len(parts) >= 4:
                project_name = parts[0]
                last_updated = parts[3] if len(parts) > 3 else ""
                if re.match(r"\d{4}-\d{2}-\d{2}", last_updated):
                    result["active_project_count"] += 1
                    days = _days_since(_parse_date(last_updated))
                    if days > 14:
                        result["stale_projects"].append({
                            "name": project_name,
                            "days_since_update": days,
                        })

        if in_wiki and stripped.startswith("|") and "Workspace" not in stripped:
            if set(stripped) <= set("| -"):
                continue
            parts = [p.strip() for p in stripped.split("|")]
            parts = [p for p in parts if p]
            if len(parts) >= 5:
                result["wiki_health_rows"].append({
                    "workspace": parts[0],
                    "pages": parts[1],
                    "status": parts[2],
                    "last_lint": parts[3],
                    "issues": parts[4],
                })

    # Check if Wiki Health section exists but is empty (no header_seen)
    if not header_seen:
        result["missing_memory_routes"] = True

    return result


# ---------------------------------------------------------------------------
# wiki scanner
# ---------------------------------------------------------------------------


def scan_wiki(workspace_root: Path | None = None) -> dict[str, Any]:
    """Scan wiki/ directory for pages, sources, and structural issues."""
    result = {
        "has_wiki": False,
        "page_count": 0,
        "source_count": 0,
        "index_exists": False,
        "orphan_count": 0,
        "phantom_count": 0,
        "broken_ref_count": 0,
        "last_ingest_date": None,
    }

    if workspace_root is None:
        workspace_root = _resolve_workspace_root()

    # Prefer project-level wiki, fallback to workspace-level
    wiki_dir = None
    if workspace_root:
        import os
        project_dir = os.environ.get("PROJECT_DIR")
        if project_dir and (Path(project_dir) / "wiki").is_dir():
            wiki_dir = Path(project_dir) / "wiki"
        elif (workspace_root / "wiki").is_dir():
            wiki_dir = workspace_root / "wiki"
    if wiki_dir is None or not wiki_dir.exists():
        return result

    result["has_wiki"] = True
    pages_dir = wiki_dir / "pages"
    sources_dir = wiki_dir / "sources"
    index_path = wiki_dir / "index.md"
    log_path = wiki_dir / "log.md"

    result["index_exists"] = index_path.exists()
    if pages_dir.exists():
        result["page_count"] = len(list(pages_dir.glob("*.md")))
    if sources_dir.exists():
        result["source_count"] = len(list(sources_dir.glob("*")))

    # Try to find last ingest from log.md
    if log_path.exists():
        log_text = log_path.read_text(encoding="utf-8")
        m = re.search(r"## \[INGEST\]\s+—\s+(\d{4}-\d{2}-\d{2})", log_text)
        if m:
            result["last_ingest_date"] = m.group(1)

    # Use wiki-lint.sh --json for structural checks (orphans, phantoms, broken refs)
    ralph_dir = workspace_root / ".ralph" if workspace_root else None
    lint_script = ralph_dir / "wiki-lint.sh" if ralph_dir else None
    if lint_script and lint_script.exists():
        try:
            out = subprocess.run(
                ["bash", str(lint_script), str(workspace_root)],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
            if out.returncode == 0 or out.returncode == 1:
                for line in out.stdout.splitlines():
                    if line.startswith("WIKI_ORPHANS="):
                        result["orphan_count"] = int(line.split("=", 1)[1])
                    elif line.startswith("WIKI_PHANTOMS="):
                        result["phantom_count"] = int(line.split("=", 1)[1])
                    elif line.startswith("WIKI_BROKEN_REFS="):
                        result["broken_ref_count"] = int(line.split("=", 1)[1])
        except Exception:
            pass

    return result


# ---------------------------------------------------------------------------
# Ralph scanner
# ---------------------------------------------------------------------------


def scan_ralph() -> dict[str, Any]:
    """Scan ralph-state.json files for session health metrics."""
    result = {
        "active_session_count": 0,
        "completed_sessions_7d": 0,
        "crashed_sessions_7d": 0,
        "avg_story_completion_rate": 0.0,
        "failure_types": {},
        "total_sessions": 0,
    }

    cutoff = now_dt() - timedelta(days=7)

    # Scan ralph-state/ for health/ready state
    if RALPH_STATE_DIR.exists():
        for state_file in RALPH_STATE_DIR.glob("*.json"):
            try:
                data = json.loads(state_file.read_text(encoding="utf-8"))
                ts_str = data.get("timestamp", "")
                ts = _parse_date(ts_str)
                if ts and ts < cutoff:
                    continue
                result["total_sessions"] += 1
            except Exception:
                continue

    # Scan project session-state.json files for deeper metrics
    # Look under ~/.claude/projects/ for session-state.json
    projects_base = Path.home() / ".claude" / "projects"
    if not projects_base.exists():
        return result

    failure_counter: Counter[str] = Counter()
    total_stories = 0
    completed_stories = 0

    for project_dir in projects_base.iterdir():
        session_file = project_dir / "memory" / "session-state.json"
        if not session_file.exists():
            # Check in workspace/.ralph/projects/<name>/
            from harness.discovery import find_templates_dir
            templates = find_templates_dir()
            if templates:
                session_file = templates / "projects" / project_dir.name / "session-state.json"
        if not session_file.exists():
            continue

        try:
            data = json.loads(session_file.read_text(encoding="utf-8"))
            session = data.get("session", {})
            status = session.get("status", "")
            if status == "running":
                result["active_session_count"] += 1

            session_ts = session.get("startTime", "")
            if session_ts:
                try:
                    dt = datetime.fromisoformat(session_ts.replace("Z", "+00:00"))
                    if dt.tzinfo is None:
                        dt = dt.replace(tzinfo=timezone.utc)
                    if dt.astimezone(CST8) >= cutoff:
                        if status == "complete":
                            result["completed_sessions_7d"] += 1
                        elif status in ("crashed", "timed_out", "unrecoverable"):
                            result["crashed_sessions_7d"] += 1
                except Exception:
                    pass

            completed = data.get("completedStories", [])
            pending = data.get("pendingStories", [])
            skipped = data.get("skippedStories", [])
            failures = data.get("failureHistory", [])

            total_stories += len(completed) + len(pending) + len(skipped)
            completed_stories += len(completed)

            for f in failures:
                ft = f.get("failureType", f.get("failure_type", "unknown"))
                if ft:
                    failure_counter[ft] += 1

        except Exception:
            continue

    if total_stories > 0:
        result["avg_story_completion_rate"] = round(completed_stories / total_stories * 100, 1)

    result["failure_types"] = dict(failure_counter)

    return result


# ---------------------------------------------------------------------------
# Composite scoring
# ---------------------------------------------------------------------------


def compute_health(
    today: dict[str, Any],
    projects: dict[str, Any],
    wiki: dict[str, Any],
    ralph: dict[str, Any],
) -> dict[str, Any]:
    """Compute composite health score and status from all metrics."""
    score = 100
    warnings: list[str] = []

    # today.md staleness
    if today.get("days_stale", 0) > 3:
        score -= 20
        warnings.append(f"today.md stale {today['days_stale']}d")
    elif today.get("days_stale", 0) > 1:
        score -= 5
        warnings.append(f"today.md stale {today['days_stale']}d")

    # today.md WK entries
    if today.get("wk_count", 0) == 0 and today.get("entry_count", 0) > 0:
        score -= 15
        warnings.append("today.md has no WK (wiki) entries — fusion may be broken")

    # wiki orphans/phantoms
    if wiki.get("orphan_count", 0) > 0:
        score -= 10
        warnings.append(f"wiki has {wiki['orphan_count']} orphan page(s)")
    if wiki.get("phantom_count", 0) > 0:
        score -= 10
        warnings.append(f"wiki has {wiki['phantom_count']} phantom entry(s)")
    if wiki.get("broken_ref_count", 0) > 0:
        score -= 5
        warnings.append(f"wiki has {wiki['broken_ref_count']} broken cross-ref(s)")

    # projects.md staleness
    for sp in projects.get("stale_projects", []):
        score -= 10
        warnings.append(f"project '{sp['name']}' stale {sp['days_since_update']}d")

    # wiki health
    for wh in projects.get("wiki_health_rows", []):
        if wh.get("status", "").lower() not in ("healthy", "ok", "pass"):
            score -= 15
            warnings.append(f"wiki health: {wh['workspace']} is {wh['status']}")

    # Ralph failures
    if ralph.get("crashed_sessions_7d", 0) > 2:
        score -= 15
        warnings.append(f"{ralph['crashed_sessions_7d']} Ralph crashes in 7d")
    elif ralph.get("crashed_sessions_7d", 0) > 0:
        score -= 5
        warnings.append(f"{ralph['crashed_sessions_7d']} Ralph crash(es) in 7d")

    if ralph.get("avg_story_completion_rate", 0) < 50 and ralph.get("total_sessions", 0) > 0:
        score -= 10
        warnings.append(f"story completion rate {ralph['avg_story_completion_rate']}%")

    score = max(0, min(100, score))

    if score >= 80:
        status = "healthy"
    elif score >= 50:
        status = "degraded"
    else:
        status = "critical"

    return {
        "score": score,
        "status": status,
        "warnings": warnings,
    }


# ---------------------------------------------------------------------------
# Main scan entry point
# ---------------------------------------------------------------------------


def scan_all(workspace_root: Path | None = None) -> dict[str, Any]:
    """Run all scanners and return combined result."""
    today = scan_today()
    projects = scan_projects()
    wiki = scan_wiki(workspace_root)
    ralph = scan_ralph()
    health = compute_health(today, projects, wiki, ralph)

    result = {
        "scanned_at": now_dt().isoformat(),
        "score": health["score"],
        "status": health["status"],
        "warnings": health["warnings"],
        "today": today,
        "projects": projects,
        "wiki": wiki,
        "ralph": ralph,
    }

    # Log to structured logger
    logger = get_logger()
    logger.info(
        "context",
        "scan",
        {
            "score": health["score"],
            "status": health["status"],
            "today_entries": today.get("entry_count", 0),
            "today_wk": today.get("wk_count", 0),
            "wiki_pages": wiki.get("page_count", 0),
            "wiki_orphans": wiki.get("orphan_count", 0),
            "ralph_completed_7d": ralph.get("completed_sessions_7d", 0),
            "ralph_crashed_7d": ralph.get("crashed_sessions_7d", 0),
            "warning_count": len(health["warnings"]),
        },
    )

    return result


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _resolve_workspace_root() -> Path | None:
    """Try to find workspace root from cwd or env."""
    cwd = Path.cwd()
    # Walk up looking for workspace root (.ralph/ + IDENTITY.md)
    for _ in range(5):
        if (cwd / ".ralph").is_dir() and (cwd / "IDENTITY.md").is_file():
            return cwd
        parent = cwd.parent
        if parent == cwd:
            break
        cwd = parent
    env = os.environ.get("WORKSPACE_ROOT")
    if env:
        p = Path(env)
        if p.exists():
            return p
    return None


def write_alert_to_today(health: dict[str, Any]) -> None:
    """Write an alert entry to today.md if health is degraded/critical."""
    if health["status"] not in ("degraded", "critical"):
        return
    if not TODAY_PATH.exists():
        return

    now = now_dt()
    lines = [
        "",
        f"### ALERT (~{now.strftime('%H:%M')}) [context-monitor] Score dropped to {health['score']}",
        f"- **Status**: {health['status']}",
        f"- **Warnings**: {', '.join(health['warnings']) if health['warnings'] else 'none'}",
        "- **Action**: run `harness context` for details",
    ]

    with TODAY_PATH.open("a", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
