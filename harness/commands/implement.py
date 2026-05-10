"""harness implement — full implementation workflow.

Runs guards and launches Ralph loop.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

import webbrowser

from harness.colors import bold, error, info, ok, warn
from harness.commands.common import resolve_project
from harness.discovery import find_templates_dir
from harness.executor import _load_env_harness, run_ralph


def _tmux_session_exists(name: str) -> bool:
    result = subprocess.run(
        ["tmux", "has-session", "-t", name],
        capture_output=True,
    )
    return result.returncode == 0


def _list_unmerged_branches(project: Path) -> list[str]:
    result = subprocess.run(
        ["git", "branch", "--no-merged", "main"],
        cwd=project,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        return []
    branches = []
    for line in result.stdout.strip().splitlines():
        branch = line.strip().strip("* ")
        if branch.startswith("feat/") or branch.startswith("fix/"):
            branches.append(branch)
    return branches


def _dashboard_running(host: str = "127.0.0.1", port: int = 8080) -> bool:
    """Check if the dashboard server is already responding."""
    try:
        import socket
        with socket.create_connection((host, port), timeout=1):
            return True
    except OSError:
        return False


def _launch_dashboard(project_name: str, workspace: Path, host: str = "127.0.0.1", port: int = 8080) -> None:
    """Start the dashboard server in a detached background process and open browser."""
    if _dashboard_running(host, port):
        print(info(f"Dashboard already running at http://{host}:{port}"))
        webbrowser.open(f"http://{host}:{port}")
        return

    # Check uvicorn is available
    uvicorn_check = subprocess.run([sys.executable, "-m", "uvicorn", "--version"], capture_output=True)
    if uvicorn_check.returncode != 0:
        print(warn("Dashboard dependencies not installed (uvicorn missing). Skipping auto-open."))
        print(info("  Install with: pip install harness[dashboard]"))
        return

    # Start harness dashboard in background, detached from parent
    cmd = [sys.executable, "-m", "harness", "dashboard", project_name, "--host", host, "--port", str(port), "--no-open", "--workspace", str(workspace)]
    try:
        # Use start_new_session to detach from parent's process group
        subprocess.Popen(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        print(info(f"Dashboard starting at http://{host}:{port} ..."))
        # Wait briefly for server to come up
        import time
        for _ in range(10):
            time.sleep(0.3)
            if _dashboard_running(host, port):
                break
        webbrowser.open(f"http://{host}:{port}")
    except Exception as exc:
        print(warn(f"Failed to start dashboard: {exc}"))


def register_implement(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    parser = subparsers.add_parser("implement", help="Full implementation workflow: guards + Ralph loop")
    parser.add_argument("project", nargs="?", help="Project name (default: from .env.harness or cwd)")
    parser.add_argument("--tool", choices=["amp", "claude"], default="claude", help="AI tool (default: claude)")
    parser.add_argument("--max-iter", type=int, default=10, help="Max iterations (default: 10)")
    parser.add_argument("--skip-guards", action="store_true", help="Skip guard checks")
    parser.add_argument("--no-dashboard", action="store_true", help="Do not auto-open dashboard")
    parser.set_defaults(func=handle_implement)


def handle_implement(args: argparse.Namespace) -> int:
    project, workspace = resolve_project(args.project)

    # Load .env.harness so RALPH_* / HARNESS_* / DOCKER_* vars are available
    # before any guard or run-mode check that reads os.environ.
    _load_env_harness(workspace, os.environ)

    templates = find_templates_dir()
    if templates is None:
        print(error("Could not find .ralph/ templates directory."), file=sys.stderr)
        return 1

    runtime = templates / "projects" / project.name
    runtime.mkdir(parents=True, exist_ok=True)
    project_name = project.name

    # Ensure project-level wiki skeleton
    wiki_dir = project / "wiki"
    for subdir in ("sources", "pages"):
        d = wiki_dir / subdir
        d.mkdir(parents=True, exist_ok=True)

    print(bold(f"\nImplement: {project_name}\n"))

    # --- Guard 1: tmux session ---
    tmux_session = f"ralph-{project_name}"
    if not args.skip_guards and _tmux_session_exists(tmux_session):
        print(warn(f"tmux session '{tmux_session}' is already running."))
        print(info("  Ralph may be in progress. Attach with:"))
        print(f"    tmux attach -t {tmux_session}")
        return 0

    # --- Guard 2: unmerged branches ---
    if not args.skip_guards:
        unmerged = _list_unmerged_branches(project)
        if unmerged:
            print(warn(f"Unmerged branches detected in {project_name}:"))
            for b in unmerged:
                print(f"  - {b}")
            print()
            print(info("Merge or delete these branches before starting a new implementation."))
            return 1

    # --- Guard 3: manifest or ROADMAP ---
    manifest_path = None
    if not args.skip_guards:
        manifest_shared = workspace / "projects" / ".ralph" / "phases" / "manifest.json"
        manifest_local = project / ".ralph" / "phases" / "manifest.json"
        if manifest_shared.is_file():
            manifest_path = manifest_shared
        elif manifest_local.is_file():
            manifest_path = manifest_local
        has_roadmap = (project / "ROADMAP.md").is_file()
        if manifest_path is None and not has_roadmap:
            print(warn("No manifest.json or ROADMAP.md found."))
            print(info("  Create a plan with: harness plan <feature>"))
            print(info("  Or add a ROADMAP.md to the project directory"))
            return 1

    # --- Shared path resolution (needed by Guard 3 + Run mode selection) ---
    state_file = runtime / "state" / "session-state.json"

    # --- Guard 3: Execution Consistency Check ---
    # Detect "plan ready but ralph never started" — the silent stall pattern.
    # This closes the gap between universal-plan completion and implement invocation.
    if not args.skip_guards:
        prd_file = runtime / "state" / "prd.json"
        if prd_file.exists() and not state_file.exists():
            print(info("Detected prd.json without session state — plan completed but Ralph never started."))
            print(info("Auto-resuming execution..."))
        elif state_file.exists():
            try:
                import json as _json
                state = _json.loads(state_file.read_text(encoding="utf-8"))
                session_status = state.get("session", {}).get("status", "")
                if session_status == "planned":
                    print(info("Previous session stalled at 'planned' — auto-resuming execution..."))
            except Exception:
                pass

    # --- Run mode selection ---
    run_mode = "single"
    if state_file.exists():
        try:
            import json as _json
            state = _json.loads(state_file.read_text(encoding="utf-8"))
            run_mode = state.get("session", {}).get("runMode", "single")
        except Exception:
            pass

    # Interactive confirmation when running in a TTY
    if sys.stdin.isatty():
        print()
        print(bold("Select run mode:"))
        print(f"  [1] Single Agent — sequential execution{' (current)' if run_mode == 'single' else ''}")
        print(f"  [2] Multi-Agent  — sandbox mode{' (current)' if run_mode == 'multi' else ''}")
        choice = input("Enter choice [1/2] (default: 1): ").strip()
        if choice == "2":
            run_mode = "multi"
        elif choice == "1" or choice == "":
            run_mode = "single"
        else:
            print(warn(f"Invalid choice '{choice}', defaulting to Single Agent."))
            run_mode = "single"

        # Persist selection to session state
        try:
            import json as _json
            if state_file.exists():
                state = _json.loads(state_file.read_text(encoding="utf-8"))
            else:
                state = {}
            if "session" not in state:
                state["session"] = {}
            state["session"]["runMode"] = run_mode
            state_file.parent.mkdir(parents=True, exist_ok=True)
            state_file.write_text(_json.dumps(state, indent=2), encoding="utf-8")
        except Exception:
            pass

    if run_mode == "multi":
        sandbox_name = os.environ.get("RALPH_SANDBOX_NAME", "").strip()
        worktree_flag = os.environ.get("RALPH_WORKTREE", "").strip()
        if not sandbox_name:
            print(warn("Run mode is 'multi' but RALPH_SANDBOX_NAME is not set."))
            print(info("  Set it with: export RALPH_SANDBOX_NAME=<container-name>"))
            print(info("  Or switch to single-agent mode in the dashboard."))
            return 1
        if not worktree_flag or worktree_flag in ("0", "false", "no"):
            print(warn("Run mode is 'multi' but RALPH_WORKTREE is not enabled."))
            print(info("  Set it with: export RALPH_WORKTREE=1"))
            print(info("  Or switch to single-agent mode in the dashboard."))
            return 1
        print(info(f"Multi-agent mode: sandbox={sandbox_name}, worktree enabled"))
    else:
        print(info("Single-agent mode: sequential execution"))

    # --- Launch Dashboard (auto-open) ---
    if not args.no_dashboard:
        _launch_dashboard(project_name, workspace)
        print()

    # --- Launch Ralph ---
    print(ok("Guards passed. Launching Ralph loop..."))
    print()

    return run_ralph(
        templates_dir=templates,
        runtime_dir=runtime,
        project_dir=project,
        tool=args.tool,
        max_iter=args.max_iter,
        manifest=manifest_path,
    )
