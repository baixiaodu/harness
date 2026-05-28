"""Project state aggregation and scanning."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from harness.dashboard.io import list_files, read_json, read_text
from harness.dashboard.models import ProjectState, StorySummary
from harness.discovery import find_workspace


def get_project_dir(workspace: Path, project_name: str) -> Path | None:
    """Resolve project directory from workspace + project name.

    Supports namespaced names like ``subdir/project`` when scanning
    parent directories containing multiple workspaces.
    """
    parts = project_name.split("::", 1)
    candidates: list[Path] = []
    if len(parts) == 2:
        subdir, name = parts
        base = workspace / subdir
        candidates = [
            base / "projects" / name,
            base / name,
        ]
    candidates += [
        workspace / "projects" / project_name,
        workspace / project_name,
    ]
    for c in candidates:
        if c.is_dir():
            return c
    return None


def get_ralph_runtime(project_dir: Path) -> Path:
    """Return the .ralph runtime directory for a project."""
    local = project_dir / ".ralph"
    if local.is_dir():
        return local
    wp = project_dir.parent.parent
    wp_proj = wp / ".ralph" / "projects" / project_dir.name
    if wp_proj.is_dir():
        return wp_proj
    wp2 = project_dir.parent
    wp_proj2 = wp2 / ".ralph" / "projects" / project_dir.name
    if wp_proj2.is_dir():
        return wp_proj2
    workspace = find_workspace(project_dir)
    if workspace:
        wp = workspace / ".ralph" / "projects" / project_dir.name
        if wp.is_dir():
            return wp
    raise RuntimeError(f"No .ralph runtime found for {project_dir}")


def enrich_worktree(raw: dict[str, str], project_dir: Path, active_path: str | None) -> dict[str, Any]:
    """Enrich git worktree entry with filesystem metadata."""
    wt = dict(raw)
    wt["active"] = raw.get("path") == active_path
    wt["from_git"] = True
    p = Path(raw["path"])
    if p.exists():
        stat = p.stat()
        wt["size"] = stat.st_size
        wt["mtime"] = stat.st_mtime
    try:
        p.relative_to(project_dir)
        wt["project_relative"] = True
    except ValueError:
        wt["project_relative"] = False
    return wt


def aggregate_state(runtime_dir: Path, project_name: str) -> ProjectState:
    """Aggregate all Ralph state files into a ProjectState."""
    state_file = runtime_dir / "state" / "session-state.json"
    state = read_json(state_file, {})

    prd_file = runtime_dir / "state" / "prd.json"
    if not prd_file.exists():
        prd_file = runtime_dir / "prd.json"
    prd = read_json(prd_file, {})

    overseer_file = runtime_dir / "diagnostics" / "overseer-status.json"
    overseer = read_json(overseer_file, {})

    progress_file = runtime_dir / "progress.txt"
    progress = read_text(progress_file)

    stories: list[StorySummary] = []
    completed_map: dict[str, dict[str, Any]] = {}
    for s in state.get("completedStories", []):
        if isinstance(s, str):
            completed_map[s] = {}
        elif isinstance(s, dict):
            completed_map[s.get("id", "")] = s
    failure_map: dict[str, int] = {}
    for fh in state.get("failureHistory", []):
        sid = fh.get("storyId", "")
        failure_map[sid] = failure_map.get(sid, 0) + 1

    seen_ids: set[str] = set()

    for us in prd.get("userStories", []):
        sid = us.get("id", "")
        if not sid or sid in seen_ids:
            continue
        seen_ids.add(sid)
        completed = completed_map.get(sid)
        stories.append(StorySummary(
            id=sid,
            title=us.get("title", ""),
            passes=us.get("passes", False),
            skipped=us.get("skipped", False),
            duration_seconds=completed.get("durationSeconds", 0) if completed else 0,
            attempts=failure_map.get(sid, 0) + (1 if completed else 0),
            phase=us.get("phase", 0),
        ))

    for sid in state.get("pendingStories", []):
        if sid and sid not in seen_ids:
            seen_ids.add(sid)
            stories.append(StorySummary(
                id=sid,
                title="",
                passes=False,
                skipped=False,
                duration_seconds=0,
                attempts=failure_map.get(sid, 0),
                phase=0,
            ))

    for sid, cs in completed_map.items():
        if sid and sid not in seen_ids:
            seen_ids.add(sid)
            stories.append(StorySummary(
                id=sid,
                title=cs.get("title", ""),
                passes=True,
                skipped=False,
                duration_seconds=cs.get("durationSeconds", 0),
                attempts=failure_map.get(sid, 0) + 1,
                phase=cs.get("phase", 0),
            ))

    for sid in state.get("skippedStories", []):
        if sid and sid not in seen_ids:
            seen_ids.add(sid)
            stories.append(StorySummary(
                id=sid,
                title="",
                passes=False,
                skipped=True,
                duration_seconds=0,
                attempts=failure_map.get(sid, 0),
                phase=0,
            ))

    stories.sort(key=lambda s: s.id)

    diag_dir = runtime_dir / "diagnostics"
    diagnostics = []
    for subdir in ["crash-dumps", "timeout-dumps"]:
        d = diag_dir / subdir
        if d.is_dir():
            for f in sorted(d.glob("*.log"), key=lambda p: p.stat().st_mtime, reverse=True):
                diagnostics.append({
                    "name": f.name,
                    "type": subdir.replace("-dumps", ""),
                    "path": str(f.relative_to(runtime_dir)),
                    "size": f.stat().st_size,
                    "mtime": f.stat().st_mtime,
                })

    logs_dir = runtime_dir / "logs"
    logs = list_files(logs_dir, "*.log")
    logs += list_files(logs_dir, "*.jsonl")

    paused = (runtime_dir / "state" / ".pause").exists()

    approval_pending: dict[str, Any] = {}
    for marker_name in [".story-approval", ".commit-approval"]:
        marker = runtime_dir / "state" / marker_name
        if marker.exists():
            data = read_json(marker, {})
            if data.get("status") == "pending":
                approval_pending = data
                break

    return ProjectState(
        project=project_name,
        status=state.get("session", {}).get("status", "unknown"),
        current_story=state.get("currentStory") or {},
        pending_stories=state.get("pendingStories", []),
        completed_stories=state.get("completedStories", []),
        failure_history=state.get("failureHistory", []),
        stories=stories,
        phase=state.get("phase", {}),
        overseer=overseer,
        progress=progress,
        diagnostics=diagnostics,
        logs=logs,
        run_mode=state.get("session", {}).get("runMode", "single"),
        paused=paused,
        approval_pending=approval_pending,
    )


def scan_projects(workspace: Path) -> list[dict[str, Any]]:
    """Scan workspace for all Ralph projects.

    Checks three locations in order:
    1. ``$WORKSPACE/.ralph/projects/`` — workspace-level project state
    2. ``$WORKSPACE/projects/`` — project directories with local .ralph/
    3. ``$WORKSPACE/*/.ralph/projects/`` — sub-workspace projects (namespaced)
    """
    projects: list[dict[str, Any]] = []
    seen: set[str] = set()

    def _add_project(name: str, state_file: Path, prd_file: Path) -> None:
        if name in seen:
            return
        seen.add(name)
        state = read_json(state_file, {})
        prd = read_json(prd_file, {})
        total = len(prd.get("userStories", []))
        completed = len([s for s in prd.get("userStories", []) if s.get("passes")])
        projects.append({
            "name": name,
            "status": (state.get("session") or {}).get("status", "unknown"),
            "phase": (state.get("phase") or {}).get("current", 0),
            "total_phases": (state.get("phase") or {}).get("total", 0),
            "total_stories": total,
            "completed_stories": completed,
            "pending_stories": total - completed,
            "last_updated": (state.get("session") or {}).get("lastIterationEnd", ""),
            "run_mode": (state.get("session") or {}).get("runMode", "single"),
        })

    wp_dir = workspace / ".ralph" / "projects"
    if wp_dir.is_dir():
        for d in sorted(wp_dir.iterdir()):
            if d.is_dir():
                state_file = d / "state" / "session-state.json"
                prd_file = d / "state" / "prd.json"
                if not prd_file.exists():
                    prd_file = d / "prd.json"
                _add_project(d.name, state_file, prd_file)

    p_dir = workspace / "projects"
    if p_dir.is_dir():
        for d in sorted(p_dir.iterdir()):
            if d.is_dir() and (d / ".ralph").is_dir():
                state_file = d / ".ralph" / "state" / "session-state.json"
                prd_file = d / ".ralph" / "state" / "prd.json"
                if not prd_file.exists():
                    prd_file = d / ".ralph" / "prd.json"
                _add_project(d.name, state_file, prd_file)

    for sub in sorted(workspace.iterdir()):
        if not sub.is_dir() or sub.name.startswith("."):
            continue
        sw_dir = sub / ".ralph" / "projects"
        if not sw_dir.is_dir():
            continue
        for d in sorted(sw_dir.iterdir()):
            if not d.is_dir():
                continue
            state_file = d / "state" / "session-state.json"
            prd_file = d / "state" / "prd.json"
            if not prd_file.exists():
                prd_file = d / "prd.json"
            _add_project(f"{sub.name}::{d.name}", state_file, prd_file)

    return projects
