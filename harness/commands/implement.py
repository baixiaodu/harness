"""harness implement — full implementation workflow.

Runs guards, picks the top backlog item, and launches Ralph loop.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

from harness.colors import bold, error, info, ok, warn
from harness.commands.common import resolve_project
from harness.discovery import find_templates_dir
from harness.executor import run_ralph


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


def _list_backlog_items(project: Path) -> list[Path]:
    backlog = project / "tasks" / "_backlog"
    if not backlog.is_dir():
        return []
    return sorted(
        [p for p in backlog.iterdir() if p.is_file() and p.suffix == ".md"],
        key=lambda p: p.stat().st_mtime,
    )


def register_implement(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    parser = subparsers.add_parser("implement", help="Full implementation workflow: guards + Ralph loop")
    parser.add_argument("project", nargs="?", help="Project name (default: from .env.harness or cwd)")
    parser.add_argument("--tool", choices=["amp", "claude"], default="claude", help="AI tool (default: claude)")
    parser.add_argument("--max-iter", type=int, default=10, help="Max iterations (default: 10)")
    parser.add_argument("--skip-guards", action="store_true", help="Skip guard checks")
    parser.set_defaults(func=handle_implement)


def handle_implement(args: argparse.Namespace) -> int:
    project, workspace = resolve_project(args.project)
    templates = find_templates_dir()
    if templates is None:
        print(error("Could not find .ralph/ templates directory."), file=sys.stderr)
        return 1

    runtime = templates / "projects" / project.name
    runtime.mkdir(parents=True, exist_ok=True)
    project_name = project.name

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

    # --- Guard 3: backlog items ---
    backlog = _list_backlog_items(project)
    if not backlog and not args.skip_guards:
        print(warn("No backlog items found."))
        print(info(f"  Add items to {project / 'tasks' / '_backlog'}/"))
        print(info("  Or create a PRD with: harness plan <feature>"))
        return 1

    if backlog:
        top = backlog[0]
        print(info(f"Top backlog item: {top.name}"))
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
    )
