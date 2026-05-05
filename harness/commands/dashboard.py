"""harness dashboard — Web UI for Ralph project monitoring.

Usage:
    harness dashboard [project] [--port PORT] [--host HOST] [--no-open]

Serves a FastAPI backend + static SPA frontend for real-time Ralph project
dashboard. Reads session-state.json, prd.json, overseer-status.json, progress.txt,
and diagnostic logs from the project's .ralph/ directory.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import webbrowser
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Iterator

from harness.colors import error, info, ok, warn
from harness.discovery import find_workspace


def _get_project_dir(workspace: Path, project_name: str) -> Path | None:
    """Resolve project directory from workspace + project name."""
    candidates = [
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
    # Fallback to workspace-level .ralph/projects/{name}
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
    completed_map: dict[str, dict[str, Any]] = {
        s.get("id", ""): s
        for s in state.get("completedStories", [])
    }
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

    return ProjectState(
        project=project_name,
        status=state.get("session", {}).get("status", "unknown"),
        current_story=state.get("currentStory", {}),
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
    )


def _scan_projects(workspace: Path) -> list[dict[str, Any]]:
    """Scan workspace for all Ralph projects."""
    projects = []
    # Look in workspace .ralph/projects/
    wp_dir = workspace / ".ralph" / "projects"
    if wp_dir.is_dir():
        for d in sorted(wp_dir.iterdir()):
            if d.is_dir():
                state_file = d / "state" / "session-state.json"
                state = _read_json(state_file, {})
                prd_file = d / "state" / "prd.json"
                if not prd_file.exists():
                    prd_file = d / "prd.json"
                prd = _read_json(prd_file, {})
                total = len(prd.get("userStories", []))
                completed = len([s for s in prd.get("userStories", []) if s.get("passes")])
                projects.append({
                    "name": d.name,
                    "status": state.get("session", {}).get("status", "unknown"),
                    "phase": state.get("phase", {}).get("current", 0),
                    "total_phases": state.get("phase", {}).get("total", 0),
                    "total_stories": total,
                    "completed_stories": completed,
                    "pending_stories": total - completed,
                    "last_updated": state.get("session", {}).get("lastIterationEnd", ""),
                    "run_mode": state.get("session", {}).get("runMode", "single"),
                })
    # Also check direct projects/ subdirs that have .ralph/
    p_dir = workspace / "projects"
    if p_dir.is_dir():
        for d in sorted(p_dir.iterdir()):
            if d.is_dir() and (d / ".ralph").is_dir():
                # Skip if already found via workspace .ralph/projects
                if any(p["name"] == d.name for p in projects):
                    continue
                state_file = d / ".ralph" / "state" / "session-state.json"
                state = _read_json(state_file, {})
                prd_file = d / ".ralph" / "state" / "prd.json"
                if not prd_file.exists():
                    prd_file = d / ".ralph" / "prd.json"
                prd = _read_json(prd_file, {})
                total = len(prd.get("userStories", []))
                completed = len([s for s in prd.get("userStories", []) if s.get("passes")])
                projects.append({
                    "name": d.name,
                    "status": state.get("session", {}).get("status", "unknown"),
                    "phase": state.get("phase", {}).get("current", 0),
                    "total_phases": state.get("phase", {}).get("total", 0),
                    "total_stories": total,
                    "completed_stories": completed,
                    "pending_stories": total - completed,
                    "last_updated": state.get("session", {}).get("lastIterationEnd", ""),
                    "run_mode": state.get("session", {}).get("runMode", "single"),
                })
    return projects


# ---------------------------------------------------------------------------
# FastAPI app factory
# ---------------------------------------------------------------------------

def create_app(workspace: Path) -> Any:
    """Create and return a FastAPI application."""
    try:
        from fastapi import Body, FastAPI, HTTPException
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
        state = _read_json(state_file, {})
        if not state:
            raise HTTPException(status_code=404, detail="State file not found")

        # Remove from pending/completed, add to skipped
        pending = state.get("pendingStories", [])
        if story_id in pending:
            pending.remove(story_id)
            state["pendingStories"] = pending

        completed = state.get("completedStories", [])
        state["completedStories"] = [c for c in completed if c.get("id") != story_id]

        skipped = state.get("skippedStories", [])
        if story_id not in skipped:
            skipped.append(story_id)
            state["skippedStories"] = skipped

        state_file.write_text(json.dumps(state, indent=2), encoding="utf-8")

        # Update PRD if present
        prd_file = runtime / "state" / "prd.json"
        if not prd_file.exists():
            prd_file = runtime / "prd.json"
        if prd_file.exists():
            prd = _read_json(prd_file, {})
            for us in prd.get("userStories", []):
                if us.get("id") == story_id:
                    us["skipped"] = True
                    us["passes"] = False
                    break
            prd_file.write_text(json.dumps(prd, indent=2), encoding="utf-8")

        return {"status": "skipped", "story_id": story_id}

    @app.post("/api/projects/{name}/stories/{story_id}/retry")
    def retry_story(name: str, story_id: str) -> dict[str, str]:
        proj_dir = _get_project_dir(workspace, name)
        if not proj_dir:
            raise HTTPException(status_code=404, detail="Project not found")
        runtime = _get_ralph_runtime(proj_dir)

        state_file = runtime / "state" / "session-state.json"
        state = _read_json(state_file, {})
        if not state:
            raise HTTPException(status_code=404, detail="State file not found")

        # Remove from completed/skipped, add to pending
        completed = state.get("completedStories", [])
        state["completedStories"] = [c for c in completed if c.get("id") != story_id]

        skipped = state.get("skippedStories", [])
        if story_id in skipped:
            skipped.remove(story_id)
            state["skippedStories"] = skipped

        pending = state.get("pendingStories", [])
        if story_id not in pending:
            pending.append(story_id)
            state["pendingStories"] = pending

        state_file.write_text(json.dumps(state, indent=2), encoding="utf-8")

        # Update PRD if present
        prd_file = runtime / "state" / "prd.json"
        if not prd_file.exists():
            prd_file = runtime / "prd.json"
        if prd_file.exists():
            prd = _read_json(prd_file, {})
            for us in prd.get("userStories", []):
                if us.get("id") == story_id:
                    us["skipped"] = False
                    us["passes"] = False
                    break
            prd_file.write_text(json.dumps(prd, indent=2), encoding="utf-8")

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
        state = _read_json(state_file, {})
        if "session" not in state:
            state["session"] = {}
        mode = payload.get("run_mode", "single")
        if mode not in ("single", "multi"):
            raise HTTPException(status_code=400, detail="run_mode must be 'single' or 'multi'")
        state["session"]["runMode"] = mode
        state_file.write_text(json.dumps(state, indent=2), encoding="utf-8")
        return {"run_mode": mode}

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
            last_size = latest.stat().st_size if latest else 0
            while True:
                import time
                time.sleep(2)
                if not latest or not latest.exists():
                    continue
                current_size = latest.stat().st_size
                if current_size > last_size:
                    new_text = latest.read_text(encoding="utf-8")[last_size:]
                    last_size = current_size
                    yield f"data: {json.dumps({'type': 'log', 'content': new_text})}\n\n"
                # Also check state file changes
                state_file = runtime / "state" / "session-state.json"
                if state_file.exists():
                    mtime = state_file.stat().st_mtime
                    cache_key = f"{name}_mtime"
                    if _state_cache.get(cache_key) != mtime:
                        _state_cache[cache_key] = mtime
                        state = _aggregate_state(runtime, name)
                        yield f"data: {json.dumps({'type': 'state', 'data': asdict(state)})}\n\n"

        return StreamingResponse(
            event_generator(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "Connection": "keep-alive"},
        )

    # Static SPA fallback
    static_dir = Path(__file__).parent.parent / "data" / "dashboard" / "dist"
    if static_dir.is_dir():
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
    except ImportError as e:
        print(error("Dashboard dependencies not installed."), file=sys.stderr)
        print(info("  pip install harness[dashboard]"), file=sys.stderr)
        return 1

    workspace = Path(args.workspace).resolve() if args.workspace else find_workspace(Path.cwd())
    if not workspace:
        print(error("No harness workspace found. Run 'harness init' first."), file=sys.stderr)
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
