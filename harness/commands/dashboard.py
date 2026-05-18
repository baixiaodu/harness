"""harness dashboard — Web UI for Ralph project monitoring.

Usage:
    harness dashboard [project] [--port PORT] [--host HOST] [--no-open]

Serves a FastAPI backend + static SPA frontend for real-time Ralph project
dashboard. Reads session-state.json, prd.json, overseer-status.json, progress.txt,
and diagnostic logs from the project's .ralph/ directory.
"""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import shlex
import signal
import subprocess
import sys
import time
import webbrowser
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Iterator

from harness.colors import error, info, ok, warn
from harness.discovery import find_templates_dir, find_workspace


def _get_project_dir(workspace: Path, project_name: str) -> Path | None:
    """Resolve project directory from workspace + project name.

    Supports namespaced names like ``subdir/project`` when scanning
    parent directories containing multiple workspaces.
    """
    # Namespaced: project_name = "demo768::short-drama-app"
    parts = project_name.split("::", 1)
    candidates: list[Path] = []
    if len(parts) == 2:
        subdir, name = parts
        base = workspace / subdir
        candidates = [
            base / "projects" / name,
            base / name,
        ]
    # Direct: project_name = "short-drama-app"
    candidates += [
        workspace / "projects" / project_name,
        workspace / project_name,
    ]
    for c in candidates:
        if c.is_dir():
            return c
    return None


def _get_ralph_runtime(project_dir: Path) -> Path:
    """Return the .ralph runtime directory for a project."""
    # Check project-local .ralph first
    local = project_dir / ".ralph"
    if local.is_dir():
        return local
    # Check .ralph/projects/<name> under the project's parent workspace
    # (two levels up: project_dir = .../workspace/projects/<name>)
    wp = project_dir.parent.parent
    wp_proj = wp / ".ralph" / "projects" / project_dir.name
    if wp_proj.is_dir():
        return wp_proj
    # Also try one level up (project_dir directly in workspace)
    wp2 = project_dir.parent
    wp_proj2 = wp2 / ".ralph" / "projects" / project_dir.name
    if wp_proj2.is_dir():
        return wp_proj2
    # Fallback to find_workspace
    workspace = find_workspace(project_dir)
    if workspace:
        wp = workspace / ".ralph" / "projects" / project_dir.name
        if wp.is_dir():
            return wp
    raise RuntimeError(f"No .ralph runtime found for {project_dir}")


@dataclass
class StorySummary:
    id: str
    title: str
    passes: bool
    skipped: bool = False
    duration_seconds: int = 0
    attempts: int = 0
    phase: int = 0


@dataclass
class ProjectState:
    project: str
    status: str
    current_story: dict[str, Any] = field(default_factory=dict)
    pending_stories: list[str] = field(default_factory=list)
    completed_stories: list[dict[str, Any]] = field(default_factory=list)
    failure_history: list[dict[str, Any]] = field(default_factory=list)
    stories: list[StorySummary] = field(default_factory=list)
    phase: dict[str, Any] = field(default_factory=dict)
    overseer: dict[str, Any] = field(default_factory=dict)
    progress: str = ""
    diagnostics: list[dict[str, str]] = field(default_factory=list)
    logs: list[dict[str, str]] = field(default_factory=list)
    run_mode: str = "single"
    paused: bool = False
    approval_pending: dict[str, Any] = field(default_factory=dict)


def _read_json(path: Path, default: Any = None) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return default


def _read_text(path: Path, default: str = "") -> str:
    if not path.exists():
        return default
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return default


def _locked_write_json(path: Path, updater: Callable[[dict[str, Any]], None]) -> dict[str, Any]:
    """Read JSON, apply updater under flock, and write back atomically.

    Compatible with bash flock used by ralph.sh / overseer.
    """
    lock_file = path.with_suffix(path.suffix + ".lock")
    data: dict[str, Any] = {}
    fd = os.open(str(lock_file), os.O_CREAT | os.O_RDWR)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        if path.exists():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                data = {}
        updater(data)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
        tmp.rename(path)
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)
    return data


def _check_resume_backoff(runtime_dir: Path) -> dict[str, Any]:
    """Check if resume backoff is active. Returns {"blocked": bool, "reason": str, "retry_after": int}."""
    recovery_file = runtime_dir / "diagnostics" / "recovery-config.json"
    if not recovery_file.exists():
        return {"blocked": False, "reason": "", "retry_after": 0}

    try:
        data = json.loads(recovery_file.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {"blocked": False, "reason": "", "retry_after": 0}

    backoff = data.get("resumeBackoff", {})
    consecutive = backoff.get("consecutiveResumes", 0)
    max_resumes = backoff.get("maxConsecutiveResumes", 5)
    next_allowed = backoff.get("nextAllowedAt", "")

    if consecutive >= max_resumes:
        return {
            "blocked": True,
            "reason": f"{consecutive} consecutive resumes exceeded max {max_resumes} — manual intervention required",
            "retry_after": -1,
        }

    if next_allowed:
        try:
            # Parse ISO 8601 with +08:00 offset
            from datetime import timezone, timedelta

            # Python 3.11+ supports fromisoformat with timezone
            na = datetime.fromisoformat(next_allowed)
            now = datetime.now(na.tzinfo or timezone(timedelta(hours=8)))
            if now < na:
                wait = int((na - now).total_seconds())
                return {
                    "blocked": True,
                    "reason": f"Resume backoff active: {wait}s remaining ({consecutive}/{max_resumes} consecutive resumes)",
                    "retry_after": wait,
                }
        except (ValueError, TypeError):
            pass

    return {"blocked": False, "reason": "", "retry_after": 0}


def _get_lifecycle_module(templates_dir: Path | None):
    """Lazy-load the lifecycle Python module. Returns None if unavailable."""
    if templates_dir is None:
        return None
    try:
        import sys
        lifecycle_dir = str(templates_dir / "lib")
        if lifecycle_dir not in sys.path:
            sys.path.insert(0, lifecycle_dir)
        import lifecycle  # type: ignore[import-untyped]
        return lifecycle
    except ImportError:
        return None


def _read_context_history(runtime_dir: Path, limit: int = 50) -> list[dict[str, Any]]:
    """Read context-history.jsonl and return parsed entries."""
    history_path = runtime_dir / "diagnostics" / "context-history.jsonl"
    if not history_path.exists():
        return []

    entries: list[dict[str, Any]] = []
    try:
        with history_path.open("r", encoding="utf-8") as f:
            lines = f.readlines()
    except OSError:
        return []

    for line in lines[-limit:]:
        line = line.strip()
        if not line:
            continue
        try:
            entry = json.loads(line)
            entries.append(entry)
        except json.JSONDecodeError:
            continue

    return entries


def _read_phases(runtime_dir: Path) -> list[dict[str, Any]]:
    """Read manifest.json and archives to build phase status list."""
    manifest_path = runtime_dir / "phases" / "manifest.json"
    if not manifest_path.exists():
        # Fallback: check project root for manifest.json
        proj_dir = runtime_dir.parent
        manifest_path = proj_dir / "manifest.json"
        if not manifest_path.exists():
            return []

    manifest = _read_json(manifest_path, {})
    phases = manifest.get("phases", [])
    if not phases:
        return []

    last_completed = manifest.get("lastCompletedPhase", 0)
    current_phase = manifest.get("currentPhase", last_completed + 1)
    total_phases = manifest.get("totalPhases", manifest.get("total_phases", len(phases)))

    result: list[dict[str, Any]] = []
    for p in phases:
        phase_num = p.get("number", p.get("phase", 0))
        phase_id = p.get("id", f"phase-{phase_num}")
        title = p.get("title", p.get("name", "Untitled"))
        branch = p.get("branchName", p.get("branch_name", "agent/untitled"))
        description = p.get("description", p.get("goal", ""))

        # Determine status
        if phase_num <= last_completed:
            status = "done"
        elif phase_num == current_phase:
            status = "in_progress"
        else:
            status = "pending"

        # Check for failure record
        failure_file = runtime_dir / "phases" / f"phase-failure-{phase_num}.json"
        if failure_file.exists():
            failure_data = _read_json(failure_file, {})
            if failure_data.get("failed"):
                status = "failed"

        # Check archives for story count
        story_count = 0
        archive_dir = runtime_dir / "archives"
        if archive_dir.is_dir():
            for date_dir in sorted(archive_dir.iterdir()):
                if not date_dir.is_dir():
                    continue
                for entry in date_dir.iterdir():
                    if entry.is_dir() and entry.name.startswith(f"phase-{phase_num}-"):
                        prd_file = entry / "prd.json"
                        if prd_file.exists():
                            prd = _read_json(prd_file, {})
                            story_count = len(prd.get("userStories", []))
                        break

        # Check current phase PRD for story count if no archive
        if story_count == 0:
            phase_prd = runtime_dir / "phases" / f"phase-{phase_num}-prd.json"
            if phase_prd.exists():
                prd = _read_json(phase_prd, {})
                story_count = len(prd.get("userStories", []))

        result.append({
            "number": phase_num,
            "id": phase_id,
            "title": title,
            "branch": branch,
            "description": description,
            "status": status,
            "story_count": story_count,
        })

    return result


def _write_audit_log(runtime_dir: Path, action: str, detail: dict[str, Any]) -> None:
    """Write a structured audit event to logs/harness-audit.jsonl."""
    log_dir = runtime_dir / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / "harness-audit.jsonl"
    event = {
        "ts": datetime.now().isoformat(),
        "source": "dashboard",
        "action": action,
        "detail": detail,
    }
    try:
        with log_file.open("a", encoding="utf-8") as f:
            f.write(json.dumps(event, ensure_ascii=False) + "\n")
    except OSError:
        pass


def _list_files(dir_path: Path, pattern: str = "*") -> list[dict[str, str]]:
    if not dir_path.is_dir():
        return []
    files = []
    for f in sorted(dir_path.glob(pattern), key=lambda p: p.stat().st_mtime, reverse=True):
        if f.is_file():
            files.append({
                "name": f.name,
                "path": str(f),
                "size": f.stat().st_size,
                "mtime": f.stat().st_mtime,
            })
    return files


def _enrich_worktree(raw: dict[str, str], project_dir: Path, active_path: str | None) -> dict[str, Any]:
    """Enrich git worktree entry with filesystem metadata."""
    wt = dict(raw)
    wt["active"] = raw.get("path") == active_path
    wt["from_git"] = True
    p = Path(raw["path"])
    if p.exists():
        stat = p.stat()
        wt["size"] = stat.st_size
        wt["mtime"] = stat.st_mtime
    # Check if path is under project dir
    try:
        p.relative_to(project_dir)
        wt["project_relative"] = True
    except ValueError:
        wt["project_relative"] = False
    return wt


def _aggregate_state(runtime_dir: Path, project_name: str) -> ProjectState:
    """Aggregate all Ralph state files into a ProjectState."""
    state_file = runtime_dir / "state" / "session-state.json"
    state = _read_json(state_file, {})

    prd_file = runtime_dir / "state" / "prd.json"
    if not prd_file.exists():
        prd_file = runtime_dir / "prd.json"
    prd = _read_json(prd_file, {})

    overseer_file = runtime_dir / "diagnostics" / "overseer-status.json"
    overseer = _read_json(overseer_file, {})

    progress_file = runtime_dir / "progress.txt"
    progress = _read_text(progress_file)

    # Build stories list from PRD + state (ensure all are shown)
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

    # Add pending stories from state not in PRD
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

    # Add completed stories from state not in PRD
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

    # Add skipped stories from state not in PRD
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

    # Sort stories by ID for consistent ordering
    stories.sort(key=lambda s: s.id)

    # Diagnostics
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

    # Logs
    logs_dir = runtime_dir / "logs"
    logs = _list_files(logs_dir, "*.log")
    logs += _list_files(logs_dir, "*.jsonl")

    # Pause state
    paused = (runtime_dir / "state" / ".pause").exists()

    # Approval state
    approval_pending: dict[str, Any] = {}
    for marker_name in [".story-approval", ".commit-approval"]:
        marker = runtime_dir / "state" / marker_name
        if marker.exists():
            data = _read_json(marker, {})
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


def _scan_projects(workspace: Path) -> list[dict[str, Any]]:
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
        state = _read_json(state_file, {})
        prd = _read_json(prd_file, {})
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

    # 1. Workspace-level .ralph/projects/
    wp_dir = workspace / ".ralph" / "projects"
    if wp_dir.is_dir():
        for d in sorted(wp_dir.iterdir()):
            if d.is_dir():
                state_file = d / "state" / "session-state.json"
                prd_file = d / "state" / "prd.json"
                if not prd_file.exists():
                    prd_file = d / "prd.json"
                _add_project(d.name, state_file, prd_file)

    # 2. Workspace projects/ subdirectories with local .ralph/
    p_dir = workspace / "projects"
    if p_dir.is_dir():
        for d in sorted(p_dir.iterdir()):
            if d.is_dir() and (d / ".ralph").is_dir():
                state_file = d / ".ralph" / "state" / "session-state.json"
                prd_file = d / ".ralph" / "state" / "prd.json"
                if not prd_file.exists():
                    prd_file = d / ".ralph" / "prd.json"
                _add_project(d.name, state_file, prd_file)

    # 3. Sub-workspace scan: workspace/*/.ralph/projects/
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
            # Namespace: "demo768::short-drama-app"
            _add_project(f"{sub.name}::{d.name}", state_file, prd_file)

    return projects


# ---------------------------------------------------------------------------
# FastAPI app factory
# ---------------------------------------------------------------------------

def create_app(workspace: Path) -> Any:
    """Create and return a FastAPI application."""
    try:
        from fastapi import Body, FastAPI, HTTPException, Query
        from fastapi.middleware.cors import CORSMiddleware
        from fastapi.responses import FileResponse, PlainTextResponse, StreamingResponse
    except ImportError as e:
        raise RuntimeError(
            "Dashboard dependencies not installed. Run: pip install harness[dashboard]"
        ) from e

    app = FastAPI(title="Ralph Dashboard", version="0.1.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # In-memory cache for last known states (refreshed on each request)
    _state_cache: dict[str, dict[str, Any]] = {}

    @app.get("/api/projects")
    def list_projects() -> list[dict[str, Any]]:
        return _scan_projects(workspace)

    @app.post("/api/projects")
    def create_project(payload: dict[str, str] = Body(...)) -> dict[str, Any]:
        """Create a new project in the workspace (harness new equivalent)."""
        import re
        import shutil

        name = payload.get("name", "").strip()
        if not name:
            raise HTTPException(status_code=400, detail="Project name is required")
        if not re.match(r'^[a-zA-Z0-9_-]+$', name):
            raise HTTPException(status_code=400, detail="Invalid project name. Use letters, numbers, hyphens, underscores.")
        if len(name) > 64:
            raise HTTPException(status_code=400, detail="Project name too long (max 64 characters)")

        projects_dir = workspace / "projects"
        projects_dir.mkdir(parents=True, exist_ok=True)
        project_path = projects_dir / name
        if project_path.exists():
            raise HTTPException(status_code=409, detail=f"Project '{name}' already exists")

        _GITIGNORE = """\
node_modules/
**/node_modules/
dist/
.env
.env.local
*.log
npm-debug.log*
yarn-debug.log*
yarn-error.log*
.idea/
.vscode/
coverage/
.DS_Store
"""

        project_path.mkdir(parents=True, exist_ok=True)
        (project_path / ".gitignore").write_text(_GITIGNORE, encoding="utf-8")
        (project_path / "README.md").write_text(
            f"# {name}\n\nProject scaffold created by Harness.\n",
            encoding="utf-8",
        )
        (project_path / "IDENTITY.md").write_text(
            f"# {name} — Identity\n\n## Tech Stack\n- Backend: (detect from package.json)\n- Frontend: (detect from package.json)\n",
            encoding="utf-8",
        )
        (project_path / "MEMORY.md").write_text(
            f"# {name} — Memory\n\nLearned decisions, lessons, and triage history for this project.\n\n",
            encoding="utf-8",
        )

        # Wiki directories
        wiki_dir = project_path / "wiki"
        for subdir in ("sources", "pages"):
            d = wiki_dir / subdir
            d.mkdir(parents=True, exist_ok=True)
            if not (d / ".gitkeep").exists():
                (d / ".gitkeep").touch()

        # Runtime state directory
        runtime_dir = workspace / ".ralph" / "projects" / name
        runtime_dir.mkdir(parents=True, exist_ok=True)

        # git init
        branch_name = f"agent/{name}"
        for cmd in [
            ["git", "init", "-b", branch_name],
            ["git", "config", "user.email", "harness@local"],
            ["git", "config", "user.name", "Harness"],
            ["git", "add", "."],
            ["git", "commit", "-m", "feat: initial project scaffold"],
        ]:
            subprocess.run(cmd, cwd=project_path, capture_output=True)

        return {"name": name, "path": str(project_path)}

    @app.get("/api/projects/{name}/state")
    def get_state(name: str) -> dict[str, Any]:
        proj_dir = _get_project_dir(workspace, name)
        if not proj_dir:
            raise HTTPException(status_code=404, detail="Project not found")
        runtime = _get_ralph_runtime(proj_dir)
        state = _aggregate_state(runtime, name)
        return asdict(state)

    @app.get("/api/projects/{name}/progress")
    def get_progress(name: str) -> str:
        proj_dir = _get_project_dir(workspace, name)
        if not proj_dir:
            raise HTTPException(status_code=404, detail="Project not found")
        runtime = _get_ralph_runtime(proj_dir)
        return _read_text(runtime / "progress.txt")

    @app.get("/api/projects/{name}/logs/{log_name}")
    def get_log(name: str, log_name: str) -> PlainTextResponse:
        proj_dir = _get_project_dir(workspace, name)
        if not proj_dir:
            raise HTTPException(status_code=404, detail="Project not found")
        runtime = _get_ralph_runtime(proj_dir)
        log_dir = runtime / "logs"
        # Security: prevent path traversal
        log_path = (log_dir / log_name).resolve()
        if not str(log_path).startswith(str(log_dir.resolve())):
            raise HTTPException(status_code=400, detail="Invalid log path")
        if not log_path.exists():
            raise HTTPException(status_code=404, detail="Log not found")
        return PlainTextResponse(log_path.read_text(encoding="utf-8"))

    @app.get("/api/projects/{name}/diagnostics/{diag_path:path}")
    def get_diagnostic(name: str, diag_path: str) -> PlainTextResponse:
        proj_dir = _get_project_dir(workspace, name)
        if not proj_dir:
            raise HTTPException(status_code=404, detail="Project not found")
        runtime = _get_ralph_runtime(proj_dir)
        diag_dir = runtime / "diagnostics"
        target = (diag_dir / diag_path).resolve()
        if not str(target).startswith(str(diag_dir.resolve())):
            raise HTTPException(status_code=400, detail="Invalid diagnostic path")
        if not target.exists():
            raise HTTPException(status_code=404, detail="Diagnostic file not found")
        return PlainTextResponse(target.read_text(encoding="utf-8"))

    @app.post("/api/projects/{name}/stories/{story_id}/skip")
    def skip_story(name: str, story_id: str) -> dict[str, str]:
        proj_dir = _get_project_dir(workspace, name)
        if not proj_dir:
            raise HTTPException(status_code=404, detail="Project not found")
        runtime = _get_ralph_runtime(proj_dir)

        state_file = runtime / "state" / "session-state.json"
        if not state_file.exists():
            raise HTTPException(status_code=404, detail="State file not found")

        # Delegate to Python lib so both session-state and PRD are updated
        # atomically with the same flock used by ralph.sh.
        templates_dir = find_templates_dir(workspace)
        prd_file = runtime / "state" / "prd.json"
        if not prd_file.exists():
            prd_file = runtime / "prd.json"
        try:
            subprocess.run(
                [
                    "python3", str(templates_dir / "lib" / "cli.py"),
                    "signal_skip_story", str(state_file),
                    "--input", json.dumps({
                        "story_id": story_id,
                        "reason": "dashboard",
                        "prd_path": str(prd_file) if prd_file.exists() else "",
                    }),
                ],
                check=True,
                capture_output=True,
                timeout=15,
            )
        except subprocess.CalledProcessError as exc:
            raise HTTPException(
                status_code=500,
                detail=f"Failed to skip story: {exc.stderr.decode() if exc.stderr else exc}",
            )

        _write_audit_log(
            runtime, "skip_story",
            {"project": name, "story_id": story_id},
        )
        return {"status": "skipped", "story_id": story_id}

    @app.post("/api/projects/{name}/stories/{story_id}/retry")
    def retry_story(name: str, story_id: str) -> dict[str, str]:
        proj_dir = _get_project_dir(workspace, name)
        if not proj_dir:
            raise HTTPException(status_code=404, detail="Project not found")
        runtime = _get_ralph_runtime(proj_dir)

        state_file = runtime / "state" / "session-state.json"
        if not state_file.exists():
            raise HTTPException(status_code=404, detail="State file not found")

        def _updater(st: dict[str, Any]) -> None:
            completed = st.get("completedStories", [])
            st["completedStories"] = [c for c in completed if c.get("id") != story_id]
            skipped = st.get("skippedStories", [])
            if story_id in skipped:
                skipped.remove(story_id)
                st["skippedStories"] = skipped
            pending = st.get("pendingStories", [])
            if story_id not in pending:
                pending.append(story_id)
                st["pendingStories"] = pending

        _locked_write_json(state_file, _updater)

        # Update PRD if present (locked separately)
        prd_file = runtime / "state" / "prd.json"
        if not prd_file.exists():
            prd_file = runtime / "prd.json"
        if prd_file.exists():
            def _prd_updater(prd: dict[str, Any]) -> None:
                for us in prd.get("userStories", []):
                    if us.get("id") == story_id:
                        us["skipped"] = False
                        us["passes"] = False
                        break

            _locked_write_json(prd_file, _prd_updater)

        _write_audit_log(
            runtime, "retry_story",
            {"project": name, "story_id": story_id},
        )
        return {"status": "retried", "story_id": story_id}

    @app.get("/api/projects/{name}/sandbox")
    def get_sandbox(name: str) -> dict[str, Any]:
        """Return sandbox configuration and container status."""
        proj_dir = _get_project_dir(workspace, name)
        if not proj_dir:
            raise HTTPException(status_code=404, detail="Project not found")

        import os
        sandbox_name = os.environ.get("RALPH_SANDBOX_NAME", "").strip()
        if not sandbox_name:
            return {"enabled": False, "message": "RALPH_SANDBOX_NAME not set"}

        result: dict[str, Any] = {
            "enabled": True,
            "name": sandbox_name,
            "user": os.environ.get("RALPH_SANDBOX_USER", "sandbox").strip(),
            "workdir": os.environ.get("RALPH_SANDBOX_WORKDIR", "/home/sandbox/workspace").strip(),
        }

        # Check docker container status
        try:
            import subprocess
            proc = subprocess.run(
                ["docker", "ps", "--filter", f"name={sandbox_name}", "--format", "{{.Status}}"],
                capture_output=True, text=True, timeout=5
            )
            status = proc.stdout.strip()
            if status:
                result["container_status"] = status
            else:
                result["container_status"] = "not running"
        except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
            result["container_status"] = "unknown (docker not available)"

        return result

    @app.get("/api/projects/{name}/worktrees")
    def get_worktrees(name: str) -> dict[str, Any]:
        """Return worktree list and active marker."""
        proj_dir = _get_project_dir(workspace, name)
        if not proj_dir:
            raise HTTPException(status_code=404, detail="Project not found")

        wt_root = proj_dir / ".ralph-worktrees"
        active_marker = wt_root / ".active"
        active_path = active_marker.read_text(encoding="utf-8").strip() if active_marker.exists() else None

        worktrees: list[dict[str, Any]] = []

        # Parse git worktree list --porcelain
        try:
            import subprocess
            proc = subprocess.run(
                ["git", "worktree", "list", "--porcelain"],
                cwd=str(proj_dir), capture_output=True, text=True, check=True, timeout=10
            )
            current: dict[str, str] = {}
            for line in proc.stdout.splitlines():
                if line.startswith("worktree "):
                    if current:
                        worktrees.append(_enrich_worktree(current, proj_dir, active_path))
                    current = {"path": line[len("worktree "):].strip()}
                elif line.startswith("HEAD "):
                    current["head"] = line[len("HEAD "):].strip()
                elif line.startswith("branch "):
                    current["branch"] = line[len("branch "):].strip()
                elif line.startswith("detached"):
                    current["detached"] = "true"
                elif line.startswith("locked "):
                    current["locked"] = line[len("locked "):].strip()
                elif line == "":
                    if current:
                        worktrees.append(_enrich_worktree(current, proj_dir, active_path))
                        current = {}
            if current:
                worktrees.append(_enrich_worktree(current, proj_dir, active_path))
        except (FileNotFoundError, subprocess.TimeoutExpired, subprocess.CalledProcessError, OSError):
            # Fall back to listing directory
            if wt_root.is_dir():
                for entry in sorted(wt_root.iterdir()):
                    if entry.is_dir():
                        worktrees.append({
                            "path": str(entry),
                            "active": str(entry) == active_path,
                            "from_git": False,
                        })

        return {
            "enabled": wt_root.is_dir(),
            "active": active_path,
            "worktrees": worktrees,
        }

    @app.delete("/api/projects/{name}/worktrees/{wt_path:path}")
    def remove_worktree(name: str, wt_path: str) -> dict[str, str]:
        """Remove a worktree by path."""
        proj_dir = _get_project_dir(workspace, name)
        if not proj_dir:
            raise HTTPException(status_code=404, detail="Project not found")

        import subprocess
        try:
            subprocess.run(
                ["git", "worktree", "remove", wt_path, "--force"],
                cwd=str(proj_dir), capture_output=True, text=True, check=True, timeout=15
            )
            return {"status": "removed", "path": wt_path}
        except subprocess.CalledProcessError as exc:
            raise HTTPException(status_code=500, detail=f"Failed to remove worktree: {exc.stderr.strip()}")
        except (FileNotFoundError, OSError) as exc:
            raise HTTPException(status_code=500, detail=f"Git not available: {exc}")

    @app.get("/api/projects/{name}/run-mode")
    def get_run_mode(name: str) -> dict[str, str]:
        """Return the project's run mode (single or multi-agent)."""
        proj_dir = _get_project_dir(workspace, name)
        if not proj_dir:
            raise HTTPException(status_code=404, detail="Project not found")
        runtime = _get_ralph_runtime(proj_dir)
        state_file = runtime / "state" / "session-state.json"
        state = _read_json(state_file, {})
        mode = state.get("session", {}).get("runMode", "single")
        return {"run_mode": mode}

    @app.post("/api/projects/{name}/run-mode")
    def set_run_mode(name: str, payload: dict[str, str] = Body(...)) -> dict[str, str]:
        """Set the project's run mode."""
        proj_dir = _get_project_dir(workspace, name)
        if not proj_dir:
            raise HTTPException(status_code=404, detail="Project not found")
        runtime = _get_ralph_runtime(proj_dir)
        state_file = runtime / "state" / "session-state.json"
        mode = payload.get("run_mode", "single")
        if mode not in ("single", "multi"):
            raise HTTPException(status_code=400, detail="run_mode must be 'single' or 'multi'")

        def _updater(st: dict[str, Any]) -> None:
            if "session" not in st:
                st["session"] = {}
            st["session"]["runMode"] = mode

        _locked_write_json(state_file, _updater)
        return {"run_mode": mode}

    @app.get("/api/projects/{name}/recovery")
    def get_recovery(name: str) -> dict[str, Any]:
        """Return recovery backoff status for a project."""
        proj_dir = _get_project_dir(workspace, name)
        if not proj_dir:
            raise HTTPException(status_code=404, detail="Project not found")
        runtime = _get_ralph_runtime(proj_dir)
        return _check_resume_backoff(runtime)

    @app.get("/api/projects/{name}/phases")
    def get_phases(name: str) -> dict[str, Any]:
        """Return phase roadmap with status for a project."""
        proj_dir = _get_project_dir(workspace, name)
        if not proj_dir:
            raise HTTPException(status_code=404, detail="Project not found")
        runtime = _get_ralph_runtime(proj_dir)
        phases = _read_phases(runtime)
        return {
            "phases": phases,
            "total": len(phases),
            "plan_title": _read_json(runtime / "phases" / "manifest.json", {}).get("planTitle", "Untitled"),
        }

    @app.get("/api/projects/{name}/context-history")
    def get_context_history(name: str, limit: int = 50) -> list[dict[str, Any]]:
        """Return recent context history entries for a project."""
        proj_dir = _get_project_dir(workspace, name)
        if not proj_dir:
            raise HTTPException(status_code=404, detail="Project not found")
        runtime = _get_ralph_runtime(proj_dir)
        return _read_context_history(runtime, limit=limit)

    # --- Ralph execution control endpoints ---

    def _get_ralph_pid(runtime_dir: Path) -> int | None:
        """Read and validate the Ralph PID file."""
        pid_file = runtime_dir / "state" / ".ralph-shell.pid"
        if not pid_file.exists():
            return None
        try:
            pid = int(pid_file.read_text(encoding="utf-8").strip())
            os.kill(pid, 0)
            return pid
        except (ValueError, OSError, ProcessLookupError):
            # Stale PID file
            try:
                pid_file.unlink()
            except OSError:
                pass
            return None

    @app.post("/api/projects/{name}/start")
    def start_project(name: str, payload: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
        """Start Ralph execution for a project in a detached tmux session."""
        proj_dir = _get_project_dir(workspace, name)
        if not proj_dir:
            raise HTTPException(status_code=404, detail="Project not found")

        runtime_dir = _get_ralph_runtime(proj_dir)

        # Check if already running
        existing_pid = _get_ralph_pid(runtime_dir)
        if existing_pid is not None:
            raise HTTPException(status_code=409, detail="Ralph is already running")

        # Validate current state
        state_file = runtime_dir / "state" / "session-state.json"
        current_state = _read_json(state_file, {})
        current_status = current_state.get("session", {}).get("status", "")
        force = payload.get("force", False)

        _TERMINAL_STATUSES = frozenset({
            "complete", "stopped", "stopped_max_iterations",
            "stopped_all_skipped", "stopped_empty_run",
            "stopped_memory_starvation", "stopped_death_loop",
            "timed_out", "crashed", "needs_review",
        })
        _RESUMABLE_STATUSES = frozenset({"stopped_graceful", "paused_by_user"})
        _BLOCKED_STATUSES = frozenset({"running", "recovering"})
        _ALLOWED_STATUSES = frozenset({"ready", ""}) | _RESUMABLE_STATUSES | _TERMINAL_STATUSES

        if current_status == "unrecoverable":
            raise HTTPException(
                status_code=423,
                detail="Session is unrecoverable. Manual intervention required before restart.",
            )
        if current_status in _BLOCKED_STATUSES:
            raise HTTPException(
                status_code=409,
                detail=f"Session is already {current_status}. Use Stop first.",
            )
        if current_status not in _ALLOWED_STATUSES:
            raise HTTPException(
                status_code=409,
                detail=f"Unknown session status '{current_status}'. "
                       f"Check state file or reset before starting.",
            )
        if current_status in _TERMINAL_STATUSES and not force:
            raise HTTPException(
                status_code=409,
                detail=f"Session is in terminal state '{current_status}'. "
                       f"Use ?force=true to start a fresh session (this will overwrite state).",
            )
        if current_status in _RESUMABLE_STATUSES:
            # Clear lifecycle signals left from previous session
            lifecycle_file = runtime_dir / "state" / ".lifecycle"
            try:
                lifecycle_file.unlink()
            except OSError:
                pass

        # Check resume backoff (prevents bypassing ralph-resume.sh protection)
        backoff = _check_resume_backoff(runtime_dir)
        if backoff["blocked"]:
            if backoff["retry_after"] < 0:
                raise HTTPException(status_code=423, detail=backoff["reason"])
            raise HTTPException(
                status_code=429,
                detail=backoff["reason"],
                headers={"Retry-After": str(backoff["retry_after"])},
            )

        # Check for tmux session name collision
        try:
            tmux_check = subprocess.run(
                ["tmux", "has-session", "-t", f"ralph-{name}"],
                capture_output=True, timeout=5,
            )
            if tmux_check.returncode == 0:
                raise HTTPException(
                    status_code=409,
                    detail=f"A tmux session 'ralph-{name}' already exists. "
                           f"Stop that session first.",
                )
        except (FileNotFoundError, subprocess.TimeoutExpired):
            pass

        # Verify PRD exists
        prd_file = runtime_dir / "state" / "prd.json"
        if not prd_file.exists():
            prd_file = runtime_dir / "prd.json"
        if not prd_file.exists():
            raise HTTPException(status_code=400, detail="No PRD found. Run harness init first.")

        # Find templates dir (workspace .ralph/)
        templates_dir = find_templates_dir(workspace)
        if not templates_dir:
            raise HTTPException(status_code=500, detail="Ralph templates not found")

        ralph_sh = templates_dir / "ralph.sh"
        if not ralph_sh.exists():
            raise HTTPException(status_code=500, detail="ralph.sh not found in templates")

        tool = payload.get("tool", "claude")
        max_iter = payload.get("max_iterations", 10)

        # Build environment for the wrapper script
        env = os.environ.copy()
        env["RALPH_TEMPLATES_DIR"] = str(templates_dir)
        env["RALPH_RUNTIME_DIR"] = str(runtime_dir)
        env["PROJECT_DIR"] = str(proj_dir)
        env["WORKSPACE_ROOT"] = str(workspace)
        env["TOOL"] = tool

        # Create a wrapper script so tmux can launch with full env
        log_dir = runtime_dir / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        wrapper = log_dir / ".dashboard-start-wrapper.sh"
        env_lines = "\n".join(
            f'export {k}={shlex.quote(v)}'
            for k, v in env.items()
            if k.startswith(("RALPH_", "PROJECT_", "WORKSPACE_", "TOOL"))
        )
        wrapper.write_text(
            f"#!/bin/bash\n{env_lines}\ncd {shlex.quote(str(proj_dir))}\n"
            f"exec bash {shlex.quote(str(ralph_sh))} --tool {shlex.quote(tool)} {shlex.quote(str(max_iter))}\n",
            encoding="utf-8",
        )
        wrapper.chmod(0o755)

        session_name = f"ralph-{name}"
        try:
            subprocess.run(
                [
                    "tmux", "new-session", "-d", "-s", session_name,
                    "-c", str(proj_dir),
                    f"bash {shlex.quote(str(wrapper))}",
                ],
                check=True,
                capture_output=True,
                timeout=10,
            )
        except subprocess.CalledProcessError as exc:
            raise HTTPException(
                status_code=500,
                detail=f"Failed to create tmux session: {exc.stderr.decode() if exc.stderr else exc}",
            )
        except FileNotFoundError:
            raise HTTPException(status_code=500, detail="tmux not found. Install tmux first.")

        # Give tmux a moment to spawn the shell, then capture pane PID
        time.sleep(0.5)
        pane_pid: int | None = None
        try:
            result = subprocess.run(
                ["tmux", "list-panes", "-t", session_name, "-F", "#{pane_pid}"],
                capture_output=True,
                text=True,
                timeout=5,
            )
            if result.returncode == 0:
                pane_pid = int(result.stdout.strip().splitlines()[0])
                pid_file = runtime_dir / "state" / ".ralph-shell.pid"
                pid_file.parent.mkdir(parents=True, exist_ok=True)
                pid_file.write_text(str(pane_pid), encoding="utf-8")
        except (ValueError, OSError, subprocess.TimeoutExpired):
            pane_pid = None

        # Update session state to running (locked)
        state_file = runtime_dir / "state" / "session-state.json"

        def _updater(st: dict[str, Any]) -> None:
            if "session" not in st:
                st["session"] = {}
            st["session"]["status"] = "running"
            st["session"]["startedAt"] = datetime.now().isoformat()

        _locked_write_json(state_file, _updater)

        _write_audit_log(
            runtime_dir, "start",
            {"project": name, "tool": tool, "max_iterations": max_iter, "tmux_session": session_name, "pid": pane_pid},
        )

        return {"status": "running", "pid": pane_pid}

    @app.post("/api/projects/{name}/stop")
    def stop_project(name: str, force: bool = Query(False, description="Force kill (SIGTERM). Default: graceful stop via lifecycle signal.")) -> dict[str, str]:
        """Stop Ralph execution. Default: graceful stop via .lifecycle signal. force=true: SIGTERM kill."""
        proj_dir = _get_project_dir(workspace, name)
        if not proj_dir:
            raise HTTPException(status_code=404, detail="Project not found")

        runtime_dir = _get_ralph_runtime(proj_dir)
        templates_dir = find_templates_dir(workspace)
        pid = _get_ralph_pid(runtime_dir)

        if pid is None:
            raise HTTPException(status_code=400, detail="Ralph is not running")

        # Default: graceful stop via lifecycle signal
        if not force:
            lifecycle_module = _get_lifecycle_module(templates_dir)
            if lifecycle_module:
                lifecycle_module.stop_graceful(runtime_dir, "user_requested")
            _write_audit_log(runtime_dir, "stop_graceful", {"project": name, "pid": pid})
            return {"status": "stopping_graceful"}

        # Force: old SIGTERM/SIGKILL behavior
        # --- Plugin teardown before killing the process ---
        if templates_dir:
            _plugin_log = runtime_dir / "logs" / "plugin-errors.log"
            _plugin_log.parent.mkdir(parents=True, exist_ok=True)
            try:
                subprocess.run(
                    [
                        "python3", str(templates_dir / "lib" / "cli.py"),
                        "sandbox_teardown", "",
                        "--input", json.dumps({
                            "project_dir": str(proj_dir),
                            "runtime_dir": str(runtime_dir),
                        }),
                    ],
                    capture_output=True,
                    timeout=15,
                )
            except (OSError, subprocess.TimeoutExpired):
                pass
            try:
                subprocess.run(
                    [
                        "python3", str(templates_dir / "lib" / "cli.py"),
                        "plugins_event", "",
                        "--input", json.dumps({
                            "event": "session_end",
                            "ctx": {
                                "project_dir": str(proj_dir),
                                "runtime_dir": str(runtime_dir),
                                "story_id": "",
                                "story_title": "",
                                "iteration": 0,
                            },
                        }),
                    ],
                    capture_output=True,
                    timeout=15,
                )
            except (OSError, subprocess.TimeoutExpired):
                pass

        stopped = False
        if pid is not None:
            try:
                os.kill(pid, signal.SIGTERM)
                for _ in range(50):
                    time.sleep(0.1)
                    try:
                        os.kill(pid, 0)
                    except OSError:
                        stopped = True
                        break
                if not stopped:
                    os.kill(pid, signal.SIGKILL)
                    stopped = True
            except (OSError, ProcessLookupError):
                pass

        try:
            subprocess.run(
                ["tmux", "kill-session", "-t", f"ralph-{name}"],
                capture_output=True,
                timeout=5,
            )
            stopped = True
        except (FileNotFoundError, subprocess.TimeoutExpired):
            pass

        state_file = runtime_dir / "state" / "session-state.json"

        def _updater(st: dict[str, Any]) -> None:
            if "session" not in st:
                st["session"] = {}
            st["session"]["status"] = "stopped"
            st["session"]["stoppedAt"] = datetime.now().isoformat()

        _locked_write_json(state_file, _updater)

        _write_audit_log(
            runtime_dir, "stop",
            {"project": name, "pid": pid, "stopped": stopped},
        )

        return {"status": "stopped"}

    @app.post("/api/projects/{name}/pause")
    def pause_project(name: str) -> dict[str, str]:
        """Pause Ralph execution by writing a .lifecycle PAUSE_USER signal."""
        proj_dir = _get_project_dir(workspace, name)
        if not proj_dir:
            raise HTTPException(status_code=404, detail="Project not found")

        runtime_dir = _get_ralph_runtime(proj_dir)

        # Verify Ralph is actually running
        pid = _get_ralph_pid(runtime_dir)
        if pid is None:
            raise HTTPException(status_code=400, detail="Ralph is not running")

        # Write lifecycle signal (primary path)
        lifecycle_module = _get_lifecycle_module(templates_dir)
        if lifecycle_module:
            lifecycle_module.pause_user(runtime_dir, "user_requested")

        # Also write .pause as fallback for older ralph.sh versions
        pause_file = runtime_dir / "state" / ".pause"
        pause_file.parent.mkdir(parents=True, exist_ok=True)
        pause_file.write_text(
            json.dumps({"reason": "user", "pausedAt": datetime.now().isoformat()}, indent=2),
            encoding="utf-8",
        )

        _write_audit_log(
            runtime_dir, "pause",
            {"project": name, "pid": pid},
        )

        return {"status": "paused_by_user"}

    @app.post("/api/projects/{name}/resume")
    def resume_project(name: str) -> dict[str, Any]:
        """Resume Ralph execution by writing a .lifecycle RESUME signal."""
        proj_dir = _get_project_dir(workspace, name)
        if not proj_dir:
            raise HTTPException(status_code=404, detail="Project not found")

        runtime_dir = _get_ralph_runtime(proj_dir)
        pause_file = runtime_dir / "state" / ".pause"

        was_paused = pause_file.exists()
        if was_paused:
            pause_file.unlink()

        # Write lifecycle RESUME signal
        lifecycle_module = _get_lifecycle_module(templates_dir)
        if lifecycle_module:
            lifecycle_module.resume(runtime_dir)

        pid = _get_ralph_pid(runtime_dir)

        _write_audit_log(
            runtime_dir, "resume",
            {"project": name, "pid": pid, "was_paused": was_paused},
        )

        if pid is None:
            return {
                "status": "idle",
                "message": "Ralph process is no longer running. Use Start to relaunch.",
            }

        return {"status": "running", "pid": pid}

    @app.get("/api/projects/{name}/pending-approval")
    def get_pending_approval(name: str) -> dict[str, Any]:
        """Return the current pending approval request, if any."""
        proj_dir = _get_project_dir(workspace, name)
        if not proj_dir:
            raise HTTPException(status_code=404, detail="Project not found")
        runtime = _get_ralph_runtime(proj_dir)

        for marker_name in [".story-approval", ".commit-approval"]:
            marker = runtime / "state" / marker_name
            if marker.exists():
                data = _read_json(marker, {})
                if data.get("status") == "pending":
                    return data
        return {"pending": False}

    @app.post("/api/projects/{name}/retry/{story_id}")
    def lifecycle_retry_story(name: str, story_id: str) -> dict[str, str]:
        """Rollback story to pre-story state and re-execute from clean state."""
        proj_dir = _get_project_dir(workspace, name)
        if not proj_dir:
            raise HTTPException(status_code=404, detail="Project not found")
        runtime_dir = _get_ralph_runtime(proj_dir)

        lifecycle_module = _get_lifecycle_module(templates_dir)
        if lifecycle_module:
            lifecycle_module.retry_story(runtime_dir, story_id)
        else:
            # Fallback: write signal directly
            lifecycle_file = runtime_dir / "state" / ".lifecycle"
            lifecycle_file.parent.mkdir(parents=True, exist_ok=True)
            lifecycle_file.write_text(f"RETRY_STORY|{story_id}", encoding="utf-8")

        _write_audit_log(runtime_dir, "retry_story", {"project": name, "story_id": story_id})
        return {"status": "retrying", "story_id": story_id}

    @app.post("/api/projects/{name}/rollback/{story_id}")
    def lifecycle_rollback_story(name: str, story_id: str) -> dict[str, str]:
        """Rollback story to pre-story state and mark pending."""
        proj_dir = _get_project_dir(workspace, name)
        if not proj_dir:
            raise HTTPException(status_code=404, detail="Project not found")
        runtime_dir = _get_ralph_runtime(proj_dir)

        lifecycle_module = _get_lifecycle_module(templates_dir)
        if lifecycle_module:
            lifecycle_module.rollback_story(runtime_dir, story_id)
        else:
            lifecycle_file = runtime_dir / "state" / ".lifecycle"
            lifecycle_file.parent.mkdir(parents=True, exist_ok=True)
            lifecycle_file.write_text(f"ROLLBACK_STORY|{story_id}", encoding="utf-8")

        _write_audit_log(runtime_dir, "rollback_story", {"project": name, "story_id": story_id})
        return {"status": "rolled_back", "story_id": story_id}

    @app.post("/api/projects/{name}/reset")
    def reset_project(name: str, keep_prd: bool = Query(False, description="Preserve prd.json")) -> dict[str, str]:
        """Reset Ralph state and restore project to pre-Ralph condition."""
        proj_dir = _get_project_dir(workspace, name)
        if not proj_dir:
            raise HTTPException(status_code=404, detail="Project not found")
        runtime_dir = _get_ralph_runtime(proj_dir)

        lifecycle_module = _get_lifecycle_module(templates_dir)
        if lifecycle_module:
            lifecycle_module.reset_session(runtime_dir, proj_dir, keep_prd)
        else:
            lifecycle_file = runtime_dir / "state" / ".lifecycle"
            lifecycle_file.parent.mkdir(parents=True, exist_ok=True)
            lifecycle_file.write_text(f"RESET|{str(keep_prd).lower()}", encoding="utf-8")

        _write_audit_log(runtime_dir, "reset", {"project": name, "keep_prd": keep_prd})
        return {"status": "resetting", "keep_prd": keep_prd}

    @app.post("/api/projects/{name}/approve")
    def approve_request(name: str, payload: dict[str, str] = Body(...)) -> dict[str, str]:
        """Approve a pending request."""
        proj_dir = _get_project_dir(workspace, name)
        if not proj_dir:
            raise HTTPException(status_code=404, detail="Project not found")
        runtime = _get_ralph_runtime(proj_dir)

        for marker_name in [".story-approval", ".commit-approval"]:
            marker = runtime / "state" / marker_name
            if marker.exists():
                data = _read_json(marker, {})
                if data.get("status") == "pending":
                    data["status"] = "approved"
                    data["approved_at"] = datetime.now().isoformat()
                    marker.write_text(json.dumps(data, indent=2), encoding="utf-8")
                    _write_audit_log(
                        runtime, "approval_approved",
                        {"project": name, "type": data.get("type", "")},
                    )
                    return {"status": "approved"}

        raise HTTPException(status_code=404, detail="No pending approval found")

    @app.post("/api/projects/{name}/reject")
    def reject_request(name: str, payload: dict[str, str] = Body(...)) -> dict[str, str]:
        """Reject a pending request."""
        proj_dir = _get_project_dir(workspace, name)
        if not proj_dir:
            raise HTTPException(status_code=404, detail="Project not found")
        runtime = _get_ralph_runtime(proj_dir)

        reason = payload.get("reason", "")

        for marker_name in [".story-approval", ".commit-approval"]:
            marker = runtime / "state" / marker_name
            if marker.exists():
                data = _read_json(marker, {})
                if data.get("status") == "pending":
                    data["status"] = "rejected"
                    data["rejected_at"] = datetime.now().isoformat()
                    data["reason"] = reason or "Human rejected"
                    marker.write_text(json.dumps(data, indent=2), encoding="utf-8")
                    _write_audit_log(
                        runtime, "approval_rejected",
                        {"project": name, "type": data.get("type", ""), "reason": reason},
                    )
                    return {"status": "rejected"}

        raise HTTPException(status_code=404, detail="No pending approval found")

    @app.get("/api/projects/{name}/events")
    def events(name: str) -> StreamingResponse:
        """SSE endpoint for real-time log updates."""
        proj_dir = _get_project_dir(workspace, name)
        if not proj_dir:
            raise HTTPException(status_code=404, detail="Project not found")
        runtime = _get_ralph_runtime(proj_dir)
        log_file = runtime / "logs" / "ralph-*.log"
        # Find the most recent ralph log
        logs = sorted(runtime.glob("logs/ralph-*.log"), key=lambda p: p.stat().st_mtime)
        latest = logs[-1] if logs else None

        def event_generator() -> Iterator[str]:
            import hashlib
            import time

            last_size = latest.stat().st_size if latest else 0
            last_state_hash: str | None = None
            while True:
                time.sleep(2)
                if not latest or not latest.exists():
                    continue
                current_size = latest.stat().st_size
                if current_size > last_size:
                    new_text = latest.read_text(encoding="utf-8")[last_size:]
                    last_size = current_size
                    yield f"data: {json.dumps({'type': 'log', 'content': new_text})}\n\n"
                # Check state file changes (content hash, not mtime)
                state_file = runtime / "state" / "session-state.json"
                if state_file.exists():
                    try:
                        content = state_file.read_text(encoding="utf-8")
                        state_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()[:16]
                    except OSError:
                        state_hash = None
                    if state_hash and state_hash != last_state_hash:
                        last_state_hash = state_hash
                        state = _read_json(state_file, {})
                        session = state.get("session", {})
                        current_story = state.get("currentStory") or {}
                        # Send lightweight state_changed event instead of full state
                        yield f"data: {json.dumps({'type': 'state_changed', 'status': session.get('status', 'unknown'), 'iteration': session.get('currentIteration', 0), 'current_story_id': current_story.get('id', ''), 'current_story_title': current_story.get('title', ''), 'timestamp': datetime.now().isoformat()})}\n\n"

                # Check for pending approval markers
                for marker_name in [".story-approval", ".commit-approval"]:
                    marker = runtime / "state" / marker_name
                    if marker.exists():
                        approval = _read_json(marker, {})
                        if approval.get("status") == "pending":
                            yield f"data: {json.dumps({'type': 'approval_required', **approval})}\n\n"
                            break

        return StreamingResponse(
            event_generator(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "Connection": "keep-alive"},
        )

    @app.get("/api/workspace")
    def workspace_info() -> dict[str, Any]:
        """Return workspace-level info."""
        proj_dir = workspace / "projects"
        count = 0
        if proj_dir.is_dir():
            count = sum(1 for p in proj_dir.iterdir() if p.is_dir() and not p.name.startswith("."))
        return {"path": str(workspace), "project_count": count}

    @app.post("/api/workspace/reinit")
    def reinit_workspace() -> dict[str, Any]:
        """Re-initialize the workspace template (harness init --force equivalent)."""
        import shutil
        template = Path(__file__).parent.parent / "data" / "workspace"
        if not template.is_dir():
            raise HTTPException(status_code=500, detail="Built-in workspace template not found")

        for item in template.iterdir():
            dest = workspace / item.name
            try:
                if item.is_dir():
                    if dest.exists():
                        shutil.rmtree(dest)
                    shutil.copytree(item, dest, ignore=shutil.ignore_patterns('__pycache__', '*.pyc', '*.pyo'))
                else:
                    shutil.copy2(item, dest)
            except Exception as e:
                raise HTTPException(status_code=500, detail=f"Failed to copy {item.name}: {e}")

        # Re-deploy dashboard SPA
        dash_src = Path(__file__).parent.parent / "data" / "dashboard" / "dist"
        dash_dst = workspace / "dashboard"
        if dash_src.is_dir():
            if dash_dst.exists():
                shutil.rmtree(dash_dst)
            shutil.copytree(dash_src, dash_dst)

        return {"status": "reinitialized", "path": str(workspace)}

    # Static SPA — prefer workspace copy, fallback to package built-in
    static_dir = workspace / "dashboard"
    if not (static_dir / "index.html").is_file():
        static_dir = Path(__file__).parent.parent / "data" / "dashboard" / "dist"
    if (static_dir / "index.html").is_file():
        @app.get("/")
        def index() -> FileResponse:
            return FileResponse(static_dir / "index.html")

        @app.get("/{path:path}")
        def spa_fallback(path: str) -> FileResponse:
            f = static_dir / path
            if f.is_file():
                return FileResponse(f)
            return FileResponse(static_dir / "index.html")

    return app


# ---------------------------------------------------------------------------
# CLI registration
# ---------------------------------------------------------------------------

def _find_dashboard_workspace(explicit: str | None) -> Path | None:
    """Resolve a workspace for the dashboard.

    1. Explicit --workspace path (must be a directory)
    2. Auto-detect via find_workspace from cwd
    3. Walk up from cwd looking for a directory containing sub-workspaces
       (any child dir with .ralph/projects/)
    """
    if explicit:
        p = Path(explicit).resolve()
        return p if p.is_dir() else None

    cwd = Path.cwd().resolve()
    ws = find_workspace(cwd)
    if ws:
        return ws

    # Walk up looking for a parent directory that has sub-workspaces
    candidate = cwd
    while True:
        for child in candidate.iterdir():
            if child.is_dir() and not child.name.startswith("."):
                if (child / ".ralph" / "projects").is_dir():
                    return candidate
        parent = candidate.parent
        if parent == candidate:
            break
        candidate = parent
    return None


def register_dashboard(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    parser = subparsers.add_parser("dashboard", help="Launch Ralph web dashboard")
    parser.add_argument("project", nargs="?", default="", help="Project name (optional)")
    parser.add_argument("--port", type=int, default=8080, help="Server port (default: 8080)")
    parser.add_argument("--host", type=str, default="127.0.0.1", help="Bind address (default: 127.0.0.1)")
    parser.add_argument("--no-open", action="store_true", help="Do not auto-open browser")
    parser.add_argument("--workspace", type=str, default="", help="Workspace path (auto-detected if omitted)")
    parser.set_defaults(func=handle_dashboard)


def handle_dashboard(args: argparse.Namespace) -> int:
    try:
        from uvicorn import Config, Server
        import fastapi  # noqa: F401 — verify fastapi is available before create_app()
    except ImportError:
        print(error("Dashboard dependencies not installed."), file=sys.stderr)
        print(info("  pip install harness[dashboard]"), file=sys.stderr)
        print(info("  # or if using uv:"), file=sys.stderr)
        print(info("  uv pip install harness[dashboard]"), file=sys.stderr)
        return 1

    workspace = _find_dashboard_workspace(args.workspace or None)
    if not workspace:
        print(error("No harness workspace found. Run 'harness init' first."), file=sys.stderr)
        print(info("  Or specify a parent directory: harness dashboard --workspace <path>"), file=sys.stderr)
        return 1

    app = create_app(workspace)
    url = f"http://{args.host}:{args.port}"
    print(info(f"Starting Ralph Dashboard at {url}"))
    print(info(f"  Workspace: {workspace}"))
    if args.project:
        print(info(f"  Default project: {args.project}"))

    if not args.no_open:
        webbrowser.open(url)

    config = Config(app=app, host=args.host, port=args.port, log_level="warning")
    server = Server(config)
    try:
        server.run()
    except KeyboardInterrupt:
        print(warn("\nDashboard stopped."))
    return 0
