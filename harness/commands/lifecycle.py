"""harness lifecycle — control Ralph execution lifecycle.

Pause, resume, stop, continue, retry, rollback, and reset Ralph sessions.
Writes .lifecycle signal files consumed by the Ralph main loop.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from harness.colors import error, info, ok, warn
from harness.commands.common import resolve_project
from harness.discovery import find_templates_dir


def register_lifecycle(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    parser = subparsers.add_parser(
        "lifecycle",
        help="Control Ralph execution lifecycle (pause/resume/stop/retry/rollback/reset)",
    )
    sub = parser.add_subparsers(dest="action", required=True)

    # Pause
    p = sub.add_parser("pause", help="Pause Ralph execution at next iteration boundary")
    p.add_argument("project", nargs="?", help="Project name")
    p.add_argument("--reason", default="user_requested", help="Reason for pause")
    p.set_defaults(func=handle_lifecycle)

    # Resume
    p = sub.add_parser("resume", help="Resume a paused Ralph session")
    p.add_argument("project", nargs="?", help="Project name")
    p.set_defaults(func=handle_lifecycle)

    # Stop
    p = sub.add_parser("stop", help="Gracefully stop Ralph execution")
    p.add_argument("project", nargs="?", help="Project name")
    p.add_argument("--reason", default="user_requested", help="Reason for stopping")
    p.set_defaults(func=handle_lifecycle)

    # Continue
    p = sub.add_parser("continue", help="Continue a stopped_graceful Ralph session")
    p.add_argument("project", nargs="?", help="Project name")
    p.set_defaults(func=handle_lifecycle)

    # Retry
    p = sub.add_parser("retry", help="Rollback story to pre-story state and re-execute")
    p.add_argument("project", nargs="?", help="Project name")
    p.add_argument("story_id", help="Story ID to retry (e.g., US-001)")
    p.set_defaults(func=handle_lifecycle)

    # Rollback
    p = sub.add_parser("rollback", help="Rollback story to pre-story state and skip")
    p.add_argument("project", nargs="?", help="Project name")
    p.add_argument("story_id", help="Story ID to rollback")
    p.set_defaults(func=handle_lifecycle)

    # Reset
    p = sub.add_parser("reset", help="Reset Ralph state and restore project")
    p.add_argument("project", nargs="?", help="Project name")
    p.add_argument("--keep-prd", action="store_true", default=False, help="Preserve prd.json")
    p.set_defaults(func=handle_lifecycle)


def handle_lifecycle(args: argparse.Namespace) -> int:
    project, workspace = resolve_project(args.project)
    templates = find_templates_dir()
    if templates is None:
        print(error("Could not find .ralph/ templates directory."), file=sys.stderr)
        return 1

    runtime = _get_runtime_dir(templates, project)

    cli_py = templates / "lib" / "cli.py"
    if not cli_py.exists():
        print(error(f"CLI not found: {cli_py}"), file=sys.stderr)
        return 1

    import json
    import subprocess

    def _run_cli(command: str, data: dict) -> dict:
        result = subprocess.run(
            [
                "python3", str(cli_py), command, str(runtime),
                "--input", json.dumps(data),
            ],
            capture_output=True, text=True, timeout=10,
        )
        if result.returncode == 0:
            try:
                return json.loads(result.stdout)
            except json.JSONDecodeError:
                return {"ok": True, "raw": result.stdout}
        return {"ok": False, "error": result.stderr.strip() or result.stdout.strip()}

    action = args.action
    print(info(f"Project: {project}"))
    print()

    if action == "pause":
        print(info(f"Pausing Ralph with reason: {getattr(args, 'reason', 'user_requested')}"))
        result = _run_cli("lifecycle_pause_user", {
            "runtime_dir": str(runtime),
            "reason": getattr(args, "reason", "user_requested"),
        })
        print(ok("Pause signal sent. Ralph will pause at next iteration boundary."))
        return 0

    elif action == "resume":
        print(info("Resuming Ralph..."))
        result = _run_cli("lifecycle_resume", {"runtime_dir": str(runtime)})
        print(ok("Resume signal sent."))
        return 0

    elif action == "stop":
        print(info(f"Stopping Ralph gracefully (reason: {getattr(args, 'reason', 'user_requested')})"))
        result = _run_cli("lifecycle_stop_graceful", {
            "runtime_dir": str(runtime),
            "reason": getattr(args, "reason", "user_requested"),
        })
        print(ok("Stop signal sent. Ralph will exit cleanly at next iteration boundary."))
        return 0

    elif action == "continue":
        print(info("Continuing stopped session..."))
        # For continue, just remove the stopped_graceful status and signal resume
        result = _run_cli("lifecycle_resume", {"runtime_dir": str(runtime)})
        print(ok("Continue signal sent. Use 'harness ralph start' to relaunch if process is dead."))
        print(warn("If Ralph is not running, use the dashboard or 'harness ralph start' to resume the session."))
        return 0

    elif action == "retry":
        story_id = args.story_id
        print(info(f"Retrying story {story_id} from initial state..."))
        result = _run_cli("lifecycle_retry_story", {
            "runtime_dir": str(runtime),
            "story_id": story_id,
        })
        if result.get("ok") is False:
            print(error(f"Retry failed: {result.get('error', 'unknown')}"))
            return 1
        print(ok(f"Story {story_id} will rollback to pre-story state and re-execute."))
        return 0

    elif action == "rollback":
        story_id = args.story_id
        print(info(f"Rolling back story {story_id}..."))
        result = _run_cli("lifecycle_rollback_story", {
            "runtime_dir": str(runtime),
            "story_id": story_id,
        })
        if result.get("ok") is False:
            print(error(f"Rollback failed: {result.get('error', 'unknown')}"))
            return 1
        print(ok(f"Story {story_id} will rollback to pre-story state and be marked pending."))
        return 0

    elif action == "reset":
        keep_prd = getattr(args, "keep_prd", False)
        print(warn(f"Resetting Ralph state for {project} (keep_prd={keep_prd})..."))
        print(warn("This will wipe session state and restore project to pre-Ralph condition."))
        result = _run_cli("lifecycle_reset", {
            "runtime_dir": str(runtime),
            "project_dir": str(workspace / "projects" / project),
            "keep_prd": keep_prd,
        })
        print(ok("Reset signal sent. Ralph will wipe state and clean the project directory."))
        return 0

    return 0


def _get_runtime_dir(templates: Path, project: str) -> Path:
    """Resolve the Ralph runtime directory for a project."""
    # Check common locations
    candidates = [
        templates.parent / "projects" / project / ".ralph",
        templates.parent / ".ralph" / "projects" / project,
        templates,
    ]
    for c in candidates:
        state = c / "state" / "session-state.json"
        if state.exists():
            return c
    return candidates[0]
