"""Mutation and process-control project API routes."""

from __future__ import annotations

import json
import os
import re
import shlex
import signal
import subprocess
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from harness.dashboard.audit import write_audit_log
from harness.dashboard.deps import ProjectContext, Workspace, get_workspace, require_project
from harness.dashboard.io import locked_write_json, read_json
from harness.dashboard.lifecycle import (
    check_resume_backoff,
    get_lifecycle_module,
    get_ralph_pid,
)
from harness.discovery import find_templates_dir

router = APIRouter(tags=["projects-write"])


@router.post("/api/projects")
def create_project(ws: Workspace = Depends(get_workspace), payload: dict[str, str] = Body(...)) -> dict[str, Any]:
    """Create a new project in the workspace (harness new equivalent)."""
    import shutil

    name = payload.get("name", "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="Project name is required")
    if not re.match(r'^[a-zA-Z0-9_-]+$', name):
        raise HTTPException(status_code=400, detail="Invalid project name. Use letters, numbers, hyphens, underscores.")
    if len(name) > 64:
        raise HTTPException(status_code=400, detail="Project name too long (max 64 characters)")

    projects_dir = ws.path / "projects"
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

    wiki_dir = project_path / "wiki"
    for subdir in ("sources", "pages"):
        d = wiki_dir / subdir
        d.mkdir(parents=True, exist_ok=True)
        if not (d / ".gitkeep").exists():
            (d / ".gitkeep").touch()

    runtime_dir = ws.path / ".ralph" / "projects" / name
    runtime_dir.mkdir(parents=True, exist_ok=True)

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


@router.post("/api/projects/{name}/stories/{story_id}/skip")
def skip_story(ctx: ProjectContext = Depends(require_project), story_id: str = "") -> dict[str, str]:
    state_file = ctx.runtime_dir / "state" / "session-state.json"
    if not state_file.exists():
        raise HTTPException(status_code=404, detail="State file not found")

    templates_dir = ctx.workspace.templates_dir
    prd_file = ctx.runtime_dir / "state" / "prd.json"
    if not prd_file.exists():
        prd_file = ctx.runtime_dir / "prd.json"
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

    write_audit_log(
        ctx.runtime_dir, "skip_story",
        {"project": ctx.name, "story_id": story_id},
    )
    return {"status": "skipped", "story_id": story_id}


@router.post("/api/projects/{name}/stories/{story_id}/retry")
def retry_story(ctx: ProjectContext = Depends(require_project), story_id: str = "") -> dict[str, str]:
    state_file = ctx.runtime_dir / "state" / "session-state.json"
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

    locked_write_json(state_file, _updater)

    prd_file = ctx.runtime_dir / "state" / "prd.json"
    if not prd_file.exists():
        prd_file = ctx.runtime_dir / "prd.json"
    if prd_file.exists():
        def _prd_updater(prd: dict[str, Any]) -> None:
            for us in prd.get("userStories", []):
                if us.get("id") == story_id:
                    us["skipped"] = False
                    us["passes"] = False
                    break

        locked_write_json(prd_file, _prd_updater)

    write_audit_log(
        ctx.runtime_dir, "retry_story",
        {"project": ctx.name, "story_id": story_id},
    )
    return {"status": "retried", "story_id": story_id}


@router.delete("/api/projects/{name}/worktrees/{wt_path:path}")
def remove_worktree(ctx: ProjectContext = Depends(require_project), wt_path: str = "") -> dict[str, str]:
    """Remove a worktree by path."""
    try:
        subprocess.run(
            ["git", "worktree", "remove", wt_path, "--force"],
            cwd=str(ctx.project_dir), capture_output=True, text=True, check=True, timeout=15,
        )
        return {"status": "removed", "path": wt_path}
    except subprocess.CalledProcessError as exc:
        raise HTTPException(status_code=500, detail=f"Failed to remove worktree: {exc.stderr.strip()}")
    except (FileNotFoundError, OSError) as exc:
        raise HTTPException(status_code=500, detail=f"Git not available: {exc}")


@router.get("/api/projects/{name}/run-mode")
def get_run_mode(ctx: ProjectContext = Depends(require_project)) -> dict[str, str]:
    """Return the project's run mode (single or multi-agent)."""
    state_file = ctx.runtime_dir / "state" / "session-state.json"
    state = read_json(state_file, {})
    mode = state.get("session", {}).get("runMode", "single")
    return {"run_mode": mode}


@router.post("/api/projects/{name}/run-mode")
def set_run_mode(ctx: ProjectContext = Depends(require_project), payload: dict[str, str] = Body(...)) -> dict[str, str]:
    """Set the project's run mode."""
    state_file = ctx.runtime_dir / "state" / "session-state.json"
    mode = payload.get("run_mode", "single")
    if mode not in ("single", "multi"):
        raise HTTPException(status_code=400, detail="run_mode must be 'single' or 'multi'")

    def _updater(st: dict[str, Any]) -> None:
        if "session" not in st:
            st["session"] = {}
        st["session"]["runMode"] = mode

    locked_write_json(state_file, _updater)
    return {"run_mode": mode}


@router.post("/api/projects/{name}/start")
def start_project(ctx: ProjectContext = Depends(require_project), payload: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    """Start Ralph execution for a project in a detached tmux session."""
    existing_pid = get_ralph_pid(ctx.runtime_dir)
    if existing_pid is not None:
        raise HTTPException(status_code=409, detail="Ralph is already running")

    state_file = ctx.runtime_dir / "state" / "session-state.json"
    current_state = read_json(state_file, {})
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
        lifecycle_file = ctx.runtime_dir / "state" / ".lifecycle"
        try:
            lifecycle_file.unlink()
        except OSError:
            pass

    backoff = check_resume_backoff(ctx.runtime_dir)
    if backoff["blocked"]:
        if backoff["retry_after"] < 0:
            raise HTTPException(status_code=423, detail=backoff["reason"])
        raise HTTPException(
            status_code=429,
            detail=backoff["reason"],
            headers={"Retry-After": str(backoff["retry_after"])},
        )

    try:
        tmux_check = subprocess.run(
            ["tmux", "has-session", "-t", f"ralph-{ctx.name}"],
            capture_output=True, timeout=5,
        )
        if tmux_check.returncode == 0:
            raise HTTPException(
                status_code=409,
                detail=f"A tmux session 'ralph-{ctx.name}' already exists. "
                       f"Stop that session first.",
            )
    except (FileNotFoundError, subprocess.TimeoutExpired):
        pass

    prd_file = ctx.runtime_dir / "state" / "prd.json"
    if not prd_file.exists():
        prd_file = ctx.runtime_dir / "prd.json"
    if not prd_file.exists():
        raise HTTPException(status_code=400, detail="No PRD found. Run harness init first.")

    templates_dir = ctx.workspace.templates_dir
    if not templates_dir:
        raise HTTPException(status_code=500, detail="Ralph templates not found")

    ralph_sh = templates_dir / "ralph.sh"
    if not ralph_sh.exists():
        raise HTTPException(status_code=500, detail="ralph.sh not found in templates")

    tool = payload.get("tool", "claude")
    max_iter = payload.get("max_iterations", 10)

    env = os.environ.copy()
    env["RALPH_TEMPLATES_DIR"] = str(templates_dir)
    env["RALPH_RUNTIME_DIR"] = str(ctx.runtime_dir)
    env["PROJECT_DIR"] = str(ctx.project_dir)
    env["WORKSPACE_ROOT"] = str(ctx.workspace.path)
    env["TOOL"] = tool

    log_dir = ctx.runtime_dir / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    wrapper = log_dir / ".dashboard-start-wrapper.sh"
    env_lines = "\n".join(
        f'export {k}={shlex.quote(v)}'
        for k, v in env.items()
        if k.startswith(("RALPH_", "PROJECT_", "WORKSPACE_", "TOOL"))
    )
    wrapper.write_text(
        f"#!/bin/bash\n{env_lines}\ncd {shlex.quote(str(ctx.project_dir))}\n"
        f"exec bash {shlex.quote(str(ralph_sh))} --tool {shlex.quote(tool)} {shlex.quote(str(max_iter))}\n",
        encoding="utf-8",
    )
    wrapper.chmod(0o755)

    session_name = f"ralph-{ctx.name}"
    try:
        subprocess.run(
            [
                "tmux", "new-session", "-d", "-s", session_name,
                "-c", str(ctx.project_dir),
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
            pid_file = ctx.runtime_dir / "state" / ".ralph-shell.pid"
            pid_file.parent.mkdir(parents=True, exist_ok=True)
            pid_file.write_text(str(pane_pid), encoding="utf-8")
    except (ValueError, OSError, subprocess.TimeoutExpired):
        pane_pid = None

    state_file = ctx.runtime_dir / "state" / "session-state.json"

    def _updater(st: dict[str, Any]) -> None:
        if "session" not in st:
            st["session"] = {}
        st["session"]["status"] = "running"
        st["session"]["startedAt"] = datetime.now().isoformat()

    locked_write_json(state_file, _updater)

    write_audit_log(
        ctx.runtime_dir, "start",
        {"project": ctx.name, "tool": tool, "max_iterations": max_iter, "tmux_session": session_name, "pid": pane_pid},
    )

    return {"status": "running", "pid": pane_pid}


@router.post("/api/projects/{name}/stop")
def stop_project(ctx: ProjectContext = Depends(require_project), force: bool = Query(False, description="Force kill (SIGTERM). Default: graceful stop via lifecycle signal.")) -> dict[str, str]:
    """Stop Ralph execution. Default: graceful stop via .lifecycle signal. force=true: SIGTERM kill."""
    templates_dir = ctx.workspace.templates_dir
    pid = get_ralph_pid(ctx.runtime_dir)

    if pid is None:
        raise HTTPException(status_code=400, detail="Ralph is not running")

    if not force:
        lifecycle_module = get_lifecycle_module(templates_dir)
        if lifecycle_module:
            lifecycle_module.stop_graceful(ctx.runtime_dir, "user_requested")
        write_audit_log(ctx.runtime_dir, "stop_graceful", {"project": ctx.name, "pid": pid})
        return {"status": "stopping_graceful"}

    if templates_dir:
        _plugin_log = ctx.runtime_dir / "logs" / "plugin-errors.log"
        _plugin_log.parent.mkdir(parents=True, exist_ok=True)
        try:
            subprocess.run(
                [
                    "python3", str(templates_dir / "lib" / "cli.py"),
                    "sandbox_teardown", "",
                    "--input", json.dumps({
                        "project_dir": str(ctx.project_dir),
                        "runtime_dir": str(ctx.runtime_dir),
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
                            "project_dir": str(ctx.project_dir),
                            "runtime_dir": str(ctx.runtime_dir),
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
            ["tmux", "kill-session", "-t", f"ralph-{ctx.name}"],
            capture_output=True,
            timeout=5,
        )
        stopped = True
    except (FileNotFoundError, subprocess.TimeoutExpired):
        pass

    state_file = ctx.runtime_dir / "state" / "session-state.json"

    def _updater(st: dict[str, Any]) -> None:
        if "session" not in st:
            st["session"] = {}
        st["session"]["status"] = "stopped"
        st["session"]["stoppedAt"] = datetime.now().isoformat()

    locked_write_json(state_file, _updater)

    write_audit_log(
        ctx.runtime_dir, "stop",
        {"project": ctx.name, "pid": pid, "stopped": stopped},
    )

    return {"status": "stopped"}


@router.post("/api/projects/{name}/pause")
def pause_project(ctx: ProjectContext = Depends(require_project)) -> dict[str, str]:
    """Pause Ralph execution by writing a .lifecycle PAUSE_USER signal."""
    pid = get_ralph_pid(ctx.runtime_dir)
    if pid is None:
        raise HTTPException(status_code=400, detail="Ralph is not running")

    lifecycle_module = get_lifecycle_module(ctx.workspace.templates_dir)
    if lifecycle_module:
        lifecycle_module.pause_user(ctx.runtime_dir, "user_requested")

    pause_file = ctx.runtime_dir / "state" / ".pause"
    pause_file.parent.mkdir(parents=True, exist_ok=True)
    pause_file.write_text(
        json.dumps({"reason": "user", "pausedAt": datetime.now().isoformat()}, indent=2),
        encoding="utf-8",
    )

    write_audit_log(
        ctx.runtime_dir, "pause",
        {"project": ctx.name, "pid": pid},
    )

    return {"status": "paused_by_user"}


@router.post("/api/projects/{name}/resume")
def resume_project(ctx: ProjectContext = Depends(require_project)) -> dict[str, Any]:
    """Resume Ralph execution by writing a .lifecycle RESUME signal."""
    pause_file = ctx.runtime_dir / "state" / ".pause"

    was_paused = pause_file.exists()
    if was_paused:
        pause_file.unlink()

    lifecycle_module = get_lifecycle_module(ctx.workspace.templates_dir)
    if lifecycle_module:
        lifecycle_module.resume(ctx.runtime_dir)

    pid = get_ralph_pid(ctx.runtime_dir)

    write_audit_log(
        ctx.runtime_dir, "resume",
        {"project": ctx.name, "pid": pid, "was_paused": was_paused},
    )

    if pid is None:
        return {
            "status": "idle",
            "message": "Ralph process is no longer running. Use Start to relaunch.",
        }

    return {"status": "running", "pid": pid}


@router.post("/api/projects/{name}/retry/{story_id}")
def lifecycle_retry_story(ctx: ProjectContext = Depends(require_project), story_id: str = "") -> dict[str, str]:
    """Rollback story to pre-story state and re-execute from clean state."""
    lifecycle_module = get_lifecycle_module(ctx.workspace.templates_dir)
    if lifecycle_module:
        lifecycle_module.retry_story(ctx.runtime_dir, story_id)
    else:
        lifecycle_file = ctx.runtime_dir / "state" / ".lifecycle"
        lifecycle_file.parent.mkdir(parents=True, exist_ok=True)
        lifecycle_file.write_text(f"RETRY_STORY|{story_id}", encoding="utf-8")

    write_audit_log(ctx.runtime_dir, "retry_story", {"project": ctx.name, "story_id": story_id})
    return {"status": "retrying", "story_id": story_id}


@router.post("/api/projects/{name}/rollback/{story_id}")
def lifecycle_rollback_story(ctx: ProjectContext = Depends(require_project), story_id: str = "") -> dict[str, str]:
    """Rollback story to pre-story state and mark pending."""
    lifecycle_module = get_lifecycle_module(ctx.workspace.templates_dir)
    if lifecycle_module:
        lifecycle_module.rollback_story(ctx.runtime_dir, story_id)
    else:
        lifecycle_file = ctx.runtime_dir / "state" / ".lifecycle"
        lifecycle_file.parent.mkdir(parents=True, exist_ok=True)
        lifecycle_file.write_text(f"ROLLBACK_STORY|{story_id}", encoding="utf-8")

    write_audit_log(ctx.runtime_dir, "rollback_story", {"project": ctx.name, "story_id": story_id})
    return {"status": "rolled_back", "story_id": story_id}


@router.post("/api/projects/{name}/reset")
def reset_project(ctx: ProjectContext = Depends(require_project), keep_prd: bool = Query(False, description="Preserve prd.json")) -> dict[str, str]:
    """Reset Ralph state and restore project to pre-Ralph condition."""
    lifecycle_module = get_lifecycle_module(ctx.workspace.templates_dir)
    if lifecycle_module:
        lifecycle_module.reset_session(ctx.runtime_dir, ctx.project_dir, keep_prd)
    else:
        lifecycle_file = ctx.runtime_dir / "state" / ".lifecycle"
        lifecycle_file.parent.mkdir(parents=True, exist_ok=True)
        lifecycle_file.write_text(f"RESET|{str(keep_prd).lower()}", encoding="utf-8")

    write_audit_log(ctx.runtime_dir, "reset", {"project": ctx.name, "keep_prd": keep_prd})
    return {"status": "resetting", "keep_prd": keep_prd}
