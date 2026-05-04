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


def _aggregate_state(runtime_dir: Path, project_name: str) -> ProjectState:
    """Aggregate all Ralph state files into a ProjectState."""
    state_file = runtime_dir / "state" / "session-state.json"
    state = _read_json(state_file, {})

    prd_file = runtime_dir / "prd.json"
    prd = _read_json(prd_file, {})

    overseer_file = runtime_dir / "diagnostics" / "overseer-status.json"
    overseer = _read_json(overseer_file, {})

    progress_file = runtime_dir / "progress.txt"
    progress = _read_text(progress_file)

    # Build stories list from PRD
    stories: list[StorySummary] = []
    completed_map: dict[str, dict[str, Any]] = {
        s.get("id", ""): s
        for s in state.get("completedStories", [])
    }
    failure_map: dict[str, int] = {}
    for fh in state.get("failureHistory", []):
        sid = fh.get("storyId", "")
        failure_map[sid] = failure_map.get(sid, 0) + 1

    for us in prd.get("userStories", []):
        sid = us.get("id", "")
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
                })
    return projects


# ---------------------------------------------------------------------------
# FastAPI app factory
# ---------------------------------------------------------------------------

def create_app(workspace: Path) -> Any:
    """Create and return a FastAPI application."""
    try:
        from fastapi import FastAPI, HTTPException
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
